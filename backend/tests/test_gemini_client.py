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
    return replace(base, mock_gemini=False, gemini_api_key="test-key", gemini_model="test-model",
                   gemini_max_retries=3, gemini_validation_retries=3, **kw)


class FakeModels:
    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def generate_content(self, *, model, contents, config):
        self.calls.append(contents)
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return SimpleNamespace(text=item, candidates=[])


def _client(script, **cfg):
    models = FakeModels(script)
    sleeps = []
    c = GeminiClient(_cfg(**cfg), sdk_client=SimpleNamespace(models=models), sleep=sleeps.append)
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
