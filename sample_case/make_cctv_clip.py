"""Build the sample CCTV clip from a stock market video (fictional case, demo only).

raw/raw_cctv.mp4 (vertical 1080x1920, 60 fps, night market seen from above) ->
cctv_market_road.mp4: 4:3 crop that keeps the dark motorcycle's whole path, scaled to 1280x960,
mild CCTV look (desaturated, lower contrast, grain, 25 fps), burned-in running DVR clock and camera
label, no audio. The first TRIM_START seconds are cut (a two-rider motorcycle, one in a red shirt, leaves
the frame there). The clock is set so the motorcycle is mid-frame at CLOCK_AT_MID.

    python sample_case/make_cctv_clip.py                 # final file
    python sample_case/make_cctv_clip.py --preview DIR   # preview clip + frames into DIR only

Needs ffmpeg from imageio-ffmpeg (backend/requirements-dev.txt).
"""
from __future__ import annotations

import argparse
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import imageio_ffmpeg

HERE = Path(__file__).resolve().parent
SRC = HERE / "raw" / "raw_cctv.mp4"
OUT = HERE / "cctv_market_road.mp4"

CROP = (1080, 810, 0, 170)          # w, h, x, y in source pixels (4:3)
OUT_W, OUT_H, FPS = 1280, 960, 25
TRIM_START = 2.0                    # source seconds cut from the start
MID_SOURCE_SECONDS = 5.0            # source time when the motorcycle is closest to the crop centre (checked on frames)
CLOCK_AT_MID = datetime(2026, 12, 10, 21, 42, 5)   # incident date, DD-MM-YYYY on screen
LABEL = "CAM 02 GUPTA ELECTRONICS"
FONT = "C\\:/Windows/Fonts/consola.ttf"            # escaped for the filter graph
PREVIEW_TIMES = [0.0, 2.0, 3.0, 5.0, 7.0, 10.0]   # output seconds


def clock_epoch() -> int:
    """Epoch shown at output t=0 (source TRIM_START). Rendered with gmtime, so CLOCK_AT_MID is treated as UTC."""
    mid = CLOCK_AT_MID.replace(tzinfo=timezone.utc).timestamp()
    return int(round(mid - (MID_SOURCE_SECONDS - TRIM_START)))


def filter_graph() -> str:
    w, h, x, y = CROP
    epoch = clock_epoch()
    text_common = f"fontfile='{FONT}':fontcolor=white:borderw=2:bordercolor=black@0.8:fontsize=34"
    clock = (f"drawtext={text_common}:x=24:y=20:"
             f"text='%{{pts\\:gmtime\\:{epoch}\\:%d-%m-%Y %H\\\\\\:%M\\\\\\:%S}}'")
    label = f"drawtext={text_common}:x=w-tw-24:y=h-th-20:text='{LABEL}'"
    return ",".join([
        f"crop={w}:{h}:{x}:{y}",
        f"scale={OUT_W}:{OUT_H}:flags=lanczos",
        f"fps={FPS}",
        "eq=saturation=0.6:contrast=0.88:brightness=-0.02",
        "noise=alls=7:allf=t",
        clock,
        label,
    ])


def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True)


def encode(out: Path) -> None:
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    run([ff, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{TRIM_START}", "-i", str(SRC), "-vf", filter_graph(), "-an",
         "-c:v", "libx264", "-preset", "slow", "-crf", "23", "-pix_fmt", "yuv420p",
         "-movflags", "+faststart", str(out)])


def frames(clip: Path, out_dir: Path) -> None:
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    for t in PREVIEW_TIMES:
        run([ff, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{t}", "-i", str(clip),
             "-frames:v", "1", str(out_dir / f"frame_{t:04.1f}s.jpg")])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", type=Path, help="write preview clip and frames here instead of sample_case")
    args = ap.parse_args()
    if not SRC.exists():
        raise SystemExit(f"missing {SRC}")
    if args.preview:
        args.preview.mkdir(parents=True, exist_ok=True)
        clip = args.preview / "cctv_preview.mp4"
        encode(clip)
        frames(clip, args.preview)
        print(f"preview: {clip}")
    else:
        encode(OUT)
        print(f"wrote {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
