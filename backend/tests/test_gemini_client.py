"""Gemini wrapper logic (no network): validation retries, 429 backoff, mock mode, config errors."""
import json
from dataclasses import replace
from types import SimpleNamespace

import pytest
from google.genai import errors
from pydantic import BaseModel

from config import Settings
from gemini_client import GeminiClient, GeminiError, parse_retry_delay


class Out(BaseModel):
    answer: str
    score: float


def _cfg(**kw):
    base = Settings()
    opts = dict(mock_gemini=False, gemini_api_key="test-key", gemini_model="test-model", gemini_model_heavy_raw="",
                gemini_max_retries=3, gemini_validation_retries=3, gemini_cache=False)
    opts.update(kw)
    return replace(base, **opts)


class FakeModels:
    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def generate_content(self, *, model, contents, config):
        self.calls.append(contents)
        self.models_used = getattr(self, "models_used", []) + [model]
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return SimpleNamespace(text=item, candidates=[])


def _client(script, usage=None, **cfg):
    models = FakeModels(script)
    sleeps = []
    usage = usage if usage is not None else []
    c = GeminiClient(_cfg(**cfg), sdk_client=SimpleNamespace(models=models), sleep=sleeps.append,
                     usage_recorder=lambda m, o: usage.append((m, o)))
    return c, models, sleeps


def _rate_limit_error(delay="7s"):
    return errors.ClientError(429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "Quota",
                                              "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo",
                                                           "retryDelay": delay}]}})


def test_valid_output_first_try():
    c, models, _ = _client([json.dumps({"answer": "x", "score": 0.5})])
    r = c.generate_structured(agent="t", schema=Out, prompt="p")
    assert r.answer == "x" and len(models.calls) == 1


def test_invalid_then_valid_retries_with_feedback():
    c, models, _ = _client(["not json", json.dumps({"answer": "x"}), "```json\n{\"answer\": \"y\", \"score\": 1}\n```"])
    r = c.generate_structured(agent="t", schema=Out, prompt="p")
    assert r.answer == "y"
    assert len(models.calls) == 3
    assert "did not match the required JSON schema" in models.calls[1][-1]


def test_always_invalid_raises_clear_error():
    c, _, _ = _client(["{}", "{}", "{}"])
    with pytest.raises(GeminiError) as ei:
        c.generate_structured(agent="doc", schema=Out, prompt="p")
    assert ei.value.kind == "invalid_output" and "doc" in ei.value.message


def test_rate_limit_respects_server_delay_and_reports_status():
    statuses = []
    c, models, sleeps = _client([_rate_limit_error("7s"), json.dumps({"answer": "ok", "score": 1})])
    r = c.generate_structured(agent="t", schema=Out, prompt="p", on_status=lambda s, m: statuses.append((s, m)))
    assert r.answer == "ok"
    assert len(sleeps) == 1 and 7 <= sleeps[0] < 8.01
    assert statuses[0][0] == "rate_limited" and "rate limited, retrying" in statuses[0][1]


def test_rate_limit_exponential_without_server_delay():
    err = errors.ClientError(429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "q"}})
    c, _, sleeps = _client([err, err, json.dumps({"answer": "ok", "score": 1})])
    c.generate_structured(agent="t", schema=Out, prompt="p")
    assert 2 <= sleeps[0] < 3.01 and 4 <= sleeps[1] < 5.01


def test_rate_limit_gives_up_after_max_retries():
    c, _, sleeps = _client([_rate_limit_error("1s")] * 4)
    with pytest.raises(GeminiError) as ei:
        c.generate_structured(agent="t", schema=Out, prompt="p")
    assert ei.value.kind == "rate_limit" and len(sleeps) == 3


def test_server_error_retried_then_succeeds():
    err = errors.ServerError(503, {"error": {"code": 503, "status": "UNAVAILABLE", "message": "overloaded"}})
    c, _, sleeps = _client([err, json.dumps({"answer": "ok", "score": 1})])
    assert c.generate_structured(agent="t", schema=Out, prompt="p").answer == "ok"
    assert len(sleeps) == 1


def test_client_error_not_retried():
    err = errors.ClientError(403, {"error": {"code": 403, "status": "PERMISSION_DENIED", "message": "bad key"}})
    c, models, sleeps = _client([err])
    with pytest.raises(GeminiError) as ei:
        c.generate_structured(agent="t", schema=Out, prompt="p")
    assert "403" in ei.value.message and "GEMINI_API_KEY" in ei.value.message
    assert sleeps == [] and len(models.calls) == 1


def test_parse_retry_delay_variants():
    assert parse_retry_delay(_rate_limit_error("17s")) == 17
    assert parse_retry_delay(_rate_limit_error("2.5s")) == 2.5
    assert parse_retry_delay(errors.ClientError(429, {"error": {"code": 429}})) is None
    hdr = SimpleNamespace(details={}, response=SimpleNamespace(headers={"retry-after": "4"}))
    assert parse_retry_delay(hdr) == 4


def test_missing_key_is_config_error():
    c = GeminiClient(replace(_cfg(), gemini_api_key=""))
    with pytest.raises(GeminiError) as ei:
        c.generate_structured(agent="t", schema=Out, prompt="p")
    assert ei.value.kind == "config" and "MOCK_GEMINI" in ei.value.message


def test_mock_mode_loads_and_validates(tmp_path):
    (tmp_path / "doc").mkdir()
    (tmp_path / "doc" / "fir.json").write_text(json.dumps({"answer": "fir", "score": 1}), encoding="utf-8")
    (tmp_path / "doc" / "_default.json").write_text(json.dumps({"answer": "default", "score": 0}), encoding="utf-8")
    c = GeminiClient(replace(_cfg(), mock_gemini=True), mock_dir=tmp_path)
    assert c.generate_structured(agent="doc", schema=Out, prompt="p", mock_key="fir").answer == "fir"
    assert c.generate_structured(agent="doc", schema=Out, prompt="p", mock_key="other").answer == "default"


def test_mock_mode_missing_or_invalid_is_loud(tmp_path):
    c = GeminiClient(replace(_cfg(), mock_gemini=True), mock_dir=tmp_path)
    with pytest.raises(GeminiError) as ei:
        c.generate_structured(agent="nope", schema=Out, prompt="p")
    assert ei.value.kind == "mock"
    (tmp_path / "bad").mkdir()
    (tmp_path / "bad" / "_default.json").write_text('{"answer": 1}', encoding="utf-8")
    with pytest.raises(GeminiError):
        c.generate_structured(agent="bad", schema=Out, prompt="p")


# ---------------- model tiers ----------------
def test_model_tiers_and_fallback():
    c, _, _ = _client([], gemini_model="lite", gemini_model_heavy_raw="flash")
    assert c.model_for("document") == "lite" and c.model_for("entity") == "lite"
    assert c.model_for("verification") == "lite" and c.model_for("ask") == "lite"
    for heavy in ("audio", "video", "correlation", "report"):
        assert c.model_for(heavy) == "flash"
    assert c.model_for("document", tier="heavy") == "flash"
    assert c.model_for("video", tier="standard") == "lite"
    c2, _, _ = _client([], gemini_model="lite", gemini_model_heavy_raw="")
    assert c2.model_for("video") == "lite"


def test_heavy_agent_call_uses_heavy_model():
    c, models, _ = _client([json.dumps({"answer": "x", "score": 1})], gemini_model="lite",
                           gemini_model_heavy_raw="flash")
    c.generate_structured(agent="video", schema=Out, prompt="p")
    assert models.models_used == ["flash"]


# ---------------- usage counting ----------------
def test_usage_recorded_per_attempt():
    usage = []
    c, _, _ = _client([_rate_limit_error("1s"), json.dumps({"answer": "ok", "score": 1})], usage=usage)
    c.generate_structured(agent="document", schema=Out, prompt="p")
    assert usage == [("test-model", "rate_limited"), ("test-model", "ok")]


def test_usage_not_recorded_in_mock_mode(tmp_path):
    (tmp_path / "doc").mkdir()
    (tmp_path / "doc" / "_default.json").write_text(json.dumps({"answer": "m", "score": 0}), encoding="utf-8")
    usage = []
    c = GeminiClient(replace(_cfg(), mock_gemini=True), mock_dir=tmp_path,
                     usage_recorder=lambda m, o: usage.append((m, o)))
    c.generate_structured(agent="doc", schema=Out, prompt="p")
    assert usage == []


# ---------------- disk cache ----------------
def _cached_client(tmp_path, script, usage=None, **kw):
    return _client(script, usage=usage, gemini_cache=True, storage_dir=tmp_path, **kw)


def _file(tmp_path, name, data):
    from gemini_client import FileInput

    p = tmp_path / name
    p.write_bytes(data)
    import hashlib

    return FileInput(path=p, mime_type="text/plain", sha256=hashlib.sha256(data).hexdigest())


def test_cache_hit_makes_no_api_call_and_logs(tmp_path, caplog):
    import logging

    f = _file(tmp_path, "fir.txt", b"FIR text")
    usage = []
    c, models, _ = _cached_client(tmp_path, [json.dumps({"answer": "first", "score": 1})], usage=usage)
    r1 = c.generate_structured(agent="document", schema=Out, prompt="p", files=[f], prompt_version="v1")
    with caplog.at_level(logging.INFO, logger="casemind.gemini"):
        r2 = c.generate_structured(agent="document", schema=Out, prompt="p", files=[f], prompt_version="v1")
    assert r1 == r2 and len(models.calls) == 1 and len(usage) == 1
    assert any("cache HIT" in rec.message for rec in caplog.records)


def test_force_bypasses_cache_and_refreshes_it(tmp_path):
    f = _file(tmp_path, "fir.txt", b"FIR text")
    c, models, _ = _cached_client(tmp_path, [json.dumps({"answer": "old", "score": 1}),
                                             json.dumps({"answer": "new", "score": 1})])
    c.generate_structured(agent="document", schema=Out, prompt="p", files=[f])
    r = c.generate_structured(agent="document", schema=Out, prompt="p", files=[f], force=True)
    assert r.answer == "new" and len(models.calls) == 2
    # The forced result replaced the cached one.
    assert c.generate_structured(agent="document", schema=Out, prompt="p", files=[f]).answer == "new"
    assert len(models.calls) == 2


def test_cache_key_changes_with_file_model_and_prompt_version(tmp_path):
    f1 = _file(tmp_path, "a.txt", b"one")
    f2 = _file(tmp_path, "b.txt", b"two")
    c, _, _ = _cached_client(tmp_path, [])
    base = dict(agent="document", model="m1", prompt_version="v1", files=[f1], prompt="p", system_instruction=None,
                schema=Out)
    k = c.cache_key(**base)
    assert k == c.cache_key(**base)
    assert k != c.cache_key(**{**base, "files": [f2]})
    assert k != c.cache_key(**{**base, "model": "m2"})
    assert k != c.cache_key(**{**base, "prompt_version": "v2"})
    assert k != c.cache_key(**{**base, "agent": "image"})
    assert k != c.cache_key(**{**base, "prompt": "different derived input"})


def test_cache_key_includes_video_sampling_only_when_set(tmp_path):
    from dataclasses import replace as dc_replace

    f = _file(tmp_path, "clip.mp4", b"video")
    c, _, _ = _cached_client(tmp_path, [])
    base = dict(agent="video", model="m1", prompt_version="v1", files=[f], prompt="p", system_instruction=None,
                schema=Out)
    plain = c.cache_key(**base)
    unset = dc_replace(f, fps=None, media_resolution=None)
    assert c.cache_key(**{**base, "files": [unset]}) == plain  # unchanged keys for files without settings
    k5 = c.cache_key(**{**base, "files": [dc_replace(f, fps=5.0)]})
    assert k5 != plain
    assert k5 != c.cache_key(**{**base, "files": [dc_replace(f, fps=2.0)]})
    assert c.cache_key(**{**base, "files": [dc_replace(f, fps=5.0, media_resolution="high")]}) != k5


def test_media_part_carries_fps_and_resolution(tmp_path):
    from dataclasses import replace as dc_replace

    from google.genai import types

    f = _file(tmp_path, "clip.mp4", b"video")
    uploaded = SimpleNamespace(uri="https://files/abc", mime_type="video/mp4")
    assert GeminiClient._media_part(uploaded, f) is uploaded  # no settings: the File object as before
    part = GeminiClient._media_part(uploaded, dc_replace(f, fps=5.0, media_resolution="high"))
    assert isinstance(part, types.Part)
    assert part.file_data.file_uri == "https://files/abc" and part.file_data.mime_type == "video/mp4"
    assert part.video_metadata.fps == 5.0
    assert part.media_resolution.level == types.PartMediaResolutionLevel.MEDIA_RESOLUTION_HIGH
    only_res = GeminiClient._media_part(uploaded, dc_replace(f, media_resolution="medium"))
    assert only_res.video_metadata is None
    assert only_res.media_resolution.level == types.PartMediaResolutionLevel.MEDIA_RESOLUTION_MEDIUM


def test_failed_calls_are_not_cached(tmp_path):
    c, models, _ = _cached_client(tmp_path, ["{}", "{}", "{}", json.dumps({"answer": "ok", "score": 1})])
    with pytest.raises(GeminiError):
        c.generate_structured(agent="document", schema=Out, prompt="p")
    assert c.generate_structured(agent="document", schema=Out, prompt="p").answer == "ok"
    assert len(models.calls) == 4


def test_transient_error_cause_is_logged_and_reported(caplog):
    import logging

    statuses = []
    err = errors.ServerError(503, {"error": {"code": 503, "status": "UNAVAILABLE", "message": "model overloaded"}})
    c, _, _ = _client([err, json.dumps({"answer": "ok", "score": 1})])
    with caplog.at_level(logging.WARNING, logger="casemind.gemini"):
        c.generate_structured(agent="t", schema=Out, prompt="p", on_status=lambda s, m: statuses.append(m))
    assert "HTTP 503 UNAVAILABLE" in statuses[0]
    assert any("model overloaded" in r.getMessage() for r in caplog.records)
