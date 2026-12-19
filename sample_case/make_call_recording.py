"""Generate sample_case/call_recording.mp3 from call_recording_script.md with Gemini TTS (two voices),
then apply a light phone-line effect with ffmpeg (band-pass 300-3400 Hz, mono, 16 kHz).

Run from the repo root:
    backend/.venv/Scripts/python sample_case/make_call_recording.py            # TTS (1 request) + effect
    backend/.venv/Scripts/python sample_case/make_call_recording.py --effect-only   # redo effect, no request

The raw TTS output is kept in sample_case/raw/call_recording_tts.wav so the effect can be re-applied without
another request. At most 2 TTS requests: the primary model, and the fallback only if the primary is refused.
API facts (google-genai 3.11.1 source + Gemini speech-generation docs): TTS models need api_version v1beta;
client.interactions.create(model, input=[text items with a speech_metadata annotation naming the speaker],
response_format={"type": "audio"}, generation_config={"speech_config": {"speakers": [{speaker, voice}]}});
unary output is WAV (24 kHz mono 16-bit) in interaction.output_audio.data (base64).
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "backend"))

SCRIPT = HERE / "call_recording_script.md"
RAW_DIR = HERE / "raw"
TTS_WAV = RAW_DIR / "call_recording_tts.wav"
OUT_MP3 = HERE / "call_recording.mp3"
META = RAW_DIR / "call_recording_tts.json"

MODELS = ["gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"]  # primary, fallback (only if refused)
SPEAKERS = {
    "O": {"speaker": "Operator", "voice": "Kore",
          "style": "calm, clear police emergency helpline operator, steady pace"},
    "R": {"speaker": "Rahul", "voice": "Fenrir",
          "style": "worried caller reporting his stolen motorcycle, slightly hurried"},
}
# Band-pass ~300-3400 Hz (telephone band), light compression, mono, 16 kHz.
PHONE_FILTER = "highpass=f=300,lowpass=f=3400,acompressor=threshold=-18dB:ratio=3:attack=5:release=50,volume=1.5"


def parse_turns(md: str) -> list[tuple[str, str]]:
    """Dialogue between the first two '---' lines: '**O:** text' / '**R:** text' (+ continuation lines)."""
    body = md.split("\n---\n")[1]
    turns: list[tuple[str, str]] = []
    for line in body.splitlines():
        line = line.strip()
        if not line:
            continue
        m = re.match(r"\*\*([OR]):\*\*\s*(.+)", line)
        if m:
            turns.append((m.group(1), m.group(2).strip()))
        elif turns:
            turns[-1] = (turns[-1][0], turns[-1][1] + " " + line)
    return turns


def synthesize(turns: list[tuple[str, str]]) -> tuple[bytes, str]:
    from config import settings
    from google import genai
    from google.genai import errors

    import usage

    client = genai.Client(api_key=settings.gemini_api_key, http_options={"api_version": "v1beta"})
    items = [{"type": "text", "text": text,
              "annotations": [{"type": "speech_metadata", "speaker": SPEAKERS[who]["speaker"],
                               "style": SPEAKERS[who]["style"]}]}
             for who, text in turns]
    speakers = [{"speaker": s["speaker"], "voice": s["voice"]} for s in SPEAKERS.values()]
    last: Exception | None = None
    for model in MODELS:
        print(f"TTS request -> {model} ({len(items)} turns)")
        try:
            it = client.interactions.create(
                model=model, input=items, response_format={"type": "audio"},
                generation_config={"speech_config": {"speakers": speakers}},
            )
        except Exception as e:  # refused (quota, access, not found) -> one fallback, then give up
            code = getattr(e, "status_code", None) or getattr(e, "code", None)
            usage.record_request(model, "rate_limited" if code == 429 else "error")
            print(f"  failed: {type(e).__name__} {code}: {str(e)[:300]}")
            last = e
            continue
        usage.record_request(model, "ok")
        audio = getattr(it, "output_audio", None)
        if audio is None or not audio.data:
            raise SystemExit(f"{model} returned no audio")
        data = audio.data if isinstance(audio.data, bytes) else base64.b64decode(audio.data)
        print(f"  ok: {len(data)} bytes, mime={audio.mime_type}, rate={audio.sample_rate}, channels={audio.channels}")
        return data, model
    raise SystemExit(f"All TTS models failed; last error: {last}")


def apply_phone_effect() -> None:
    import imageio_ffmpeg

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(TTS_WAV), "-af", PHONE_FILTER,
           "-ac", "1", "-ar", "16000", "-c:a", "libmp3lame", "-b:a", "48k", str(OUT_MP3)]
    subprocess.run(cmd, check=True)
    print(f"wrote {OUT_MP3} ({OUT_MP3.stat().st_size} bytes)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--effect-only", action="store_true", help="re-apply the phone effect, no TTS request")
    args = ap.parse_args()
    RAW_DIR.mkdir(exist_ok=True)
    if not args.effect_only:
        if TTS_WAV.exists():
            raise SystemExit(f"{TTS_WAV} already exists; use --effect-only (or delete it to spend a new request)")
        turns = parse_turns(SCRIPT.read_text(encoding="utf-8"))
        data, model = synthesize(turns)
        TTS_WAV.write_bytes(data)
        META.write_text(json.dumps({"model": model, "voices": SPEAKERS, "turns": len(turns),
                                    "created_at": datetime.now(timezone.utc).isoformat()}, ensure_ascii=False,
                                   indent=2), encoding="utf-8")
    apply_phone_effect()


if __name__ == "__main__":
    main()
