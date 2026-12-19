"""Single entry point for every Gemini call.

- Structured JSON output (JSON Schema from a Pydantic model), validated with Pydantic.
- Invalid output -> retry with the validation error fed back to the model.
- 429 / RESOURCE_EXHAUSTED and 5xx -> exponential backoff, honouring any retry delay the API returns.
- MOCK_GEMINI=true -> canned JSON from mock_responses/, still validated through the same Pydantic model.
- Every failure surfaces as GeminiError with a human-readable message. No silent failures.

SDK facts used here were checked against google-genai 3.11.1 source:
  errors.APIError(.code, .status, .message, .details, .response); ClientError/ServerError subclasses.
  client.files.upload(file=path, config=UploadFileConfig(mime_type=..., display_name=...)) -> File(.name, .uri, .state)
  File.state in FileState {PROCESSING, ACTIVE, FAILED}; client.files.get(name=...)
  types.Part.from_bytes(data=..., mime_type=...); GenerateContentConfig(system_instruction, response_mime_type,
  response_json_schema). The SDK does not retry unless http retry_options is set, so retries live here.
"""
from __future__ import annotations

import hashlib
import json
import logging
import random
import re
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from config import BACKEND_DIR, Settings, settings as default_settings

log = logging.getLogger("casemind.gemini")

T = TypeVar("T", bound=BaseModel)

MOCK_DIR = BACKEND_DIR / "mock_responses"

# Agents that use GEMINI_MODEL_HEAVY (falls back to GEMINI_MODEL). Everything else uses GEMINI_MODEL.
HEAVY_AGENTS = frozenset({"audio", "video", "correlation", "report"})

# status callback: (status, message) where status in {"rate_limited", "retrying", "uploading", "waiting_file"}
StatusCallback = Callable[[str, str], None]


class GeminiError(Exception):
    """A Gemini call failed in a way the caller should show to the officer."""

    def __init__(self, message: str, kind: str = "api", *, code: int | None = None):
        super().__init__(message)
        self.message = message
        self.kind = kind  # config | rate_limit | api | invalid_output | file | mock
        self.code = code


@dataclass
class FileInput:
    path: Path
    mime_type: str
    display_name: str | None = None
    sha256: str | None = None  # used to reuse uploads within this process
    # Video sampling (sent per part): frames per second (API default 1, max 24) and media resolution
    # ("low" | "medium" | "high"; for video low = medium = 70 tokens/frame, high = 280, docs: media-resolution).
    fps: float | None = None
    media_resolution: str | None = None


def parse_retry_delay(err: Any) -> float | None:
    """Extract the server-suggested retry delay (seconds) from a google-genai APIError, if any.

    Checks google.rpc.RetryInfo in the error details ({"retryDelay": "17s"}) and the Retry-After header.
    """
    details = getattr(err, "details", None)
    candidates: list[Any] = []
    if isinstance(details, dict):
        inner = details.get("error", details)
        if isinstance(inner, dict):
            candidates = inner.get("details") or []
    for d in candidates if isinstance(candidates, list) else []:
        if isinstance(d, dict) and "retryDelay" in d:
            m = re.fullmatch(r"\s*([\d.]+)\s*s?\s*", str(d["retryDelay"]))
            if m:
                return float(m.group(1))
    resp = getattr(err, "response", None)
    headers = getattr(resp, "headers", None)
    if headers is not None:
        try:
            ra = headers.get("retry-after") or headers.get("Retry-After")
        except Exception:  # pragma: no cover - exotic header containers
            ra = None
        if ra:
            try:
                return float(ra)
            except ValueError:
                return None
    return None


def is_rate_limit(err: Any) -> bool:
    code = getattr(err, "code", None)
    status = str(getattr(err, "status", "") or "")
    return code == 429 or status.upper() == "RESOURCE_EXHAUSTED"


def is_transient(err: Any) -> bool:
    code = getattr(err, "code", None)
    return isinstance(code, int) and code >= 500


def strip_json_fences(text: str) -> str:
    t = text.strip()
    if t.startswith("```"):
        t = re.sub(r"^```(?:json)?\s*", "", t)
        t = re.sub(r"\s*```$", "", t)
    return t


class GeminiClient:
    def __init__(
        self,
        cfg: Settings | None = None,
        *,
        sdk_client: Any | None = None,
        sleep: Callable[[float], None] = time.sleep,
        mock_dir: Path | None = None,
        usage_recorder: Callable[[str, str], None] | None = None,
    ):
        self.cfg = cfg or default_settings
        self._sdk = sdk_client
        self._sleep = sleep
        self._mock_dir = mock_dir or MOCK_DIR
        self._upload_cache: dict[str, Any] = {}
        if usage_recorder is None:
            from usage import record_request as usage_recorder
        self._record_usage = usage_recorder
        self._lock = threading.Lock()

    # ---------------- public API ----------------
    @property
    def mock(self) -> bool:
        return self.cfg.mock_gemini

    def model_for(self, agent: str, tier: str | None = None) -> str:
        """tier overrides the agent's default ('standard' or 'heavy')."""
        heavy = tier == "heavy" if tier else agent in HEAVY_AGENTS
        return self.cfg.gemini_model_heavy if heavy else self.cfg.gemini_model

    def cache_key(
        self, *, agent: str, model: str, prompt_version: str, files: Sequence[FileInput], prompt: str,
        system_instruction: str | None, schema: type[BaseModel],
    ) -> str:
        """File SHA-256s + agent + model + prompt version (+ prompt text and schema, so derived inputs count)."""
        payload = {
            "agent": agent,
            "model": model,
            "prompt_version": prompt_version,
            "files": [f.sha256 or _sha256_path(f.path) for f in files],
            "prompt": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
            "system": hashlib.sha256((system_instruction or "").encode("utf-8")).hexdigest(),
            "schema": hashlib.sha256(json.dumps(schema.model_json_schema(), sort_keys=True).encode()).hexdigest(),
        }
        media = [[f.fps, f.media_resolution] for f in files]
        if any(fps is not None or res for fps, res in media):  # only when set, so older keys stay valid
            payload["media"] = media
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()

    def generate_structured(
        self,
        *,
        agent: str,
        schema: type[T],
        prompt: str,
        system_instruction: str | None = None,
        files: Sequence[FileInput] = (),
        mock_key: str | None = None,
        on_status: StatusCallback | None = None,
        prompt_version: str = "v1",
        force: bool = False,
        tier: str | None = None,
    ) -> T:
        """force=True skips the cache read (the fresh result is still written to the cache)."""
        if self.mock:
            return self._mock_response(agent, schema, mock_key)
        self._require_config()
        model = self.model_for(agent, tier)

        cache_path: Path | None = None
        if self.cfg.gemini_cache:
            key = self.cache_key(agent=agent, model=model, prompt_version=prompt_version, files=files,
                                 prompt=prompt, system_instruction=system_instruction, schema=schema)
            cache_path = self.cfg.cache_dir / agent / f"{key}.json"
            if not force and cache_path.exists():
                try:
                    cached = json.loads(cache_path.read_text(encoding="utf-8"))
                    result = schema.model_validate(cached["response"])
                    log.info("Gemini cache HIT agent=%s model=%s prompt_version=%s key=%s",
                             agent, model, prompt_version, key[:12])
                    return result
                except (ValidationError, KeyError, json.JSONDecodeError) as e:
                    log.warning("Gemini cache entry %s unreadable (%s); calling the API", cache_path.name, e)
            log.info("Gemini cache %s agent=%s model=%s key=%s",
                     "BYPASS (force)" if force else "MISS", agent, model, key[:12])

        result = self._generate_uncached(
            agent=agent, model=model, schema=schema, prompt=prompt,
            system_instruction=system_instruction, files=files, on_status=on_status,
        )
        if cache_path is not None:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = cache_path.with_suffix(".tmp")
            tmp.write_text(json.dumps({
                "agent": agent, "model": model, "prompt_version": prompt_version,
                "files": [f.display_name or f.path.name for f in files],
                "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "response": result.model_dump(mode="json"),
            }, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(cache_path)
        return result

    def _generate_uncached(self, *, agent, model, schema, prompt, system_instruction, files, on_status):
        parts = self._build_file_parts(files, on_status)
        feedback = ""
        last_error: str = ""
        for attempt in range(1, self.cfg.gemini_validation_retries + 1):
            text = self._call_with_backoff(
                contents=[*parts, prompt + feedback],
                schema=schema,
                system_instruction=system_instruction,
                on_status=on_status,
                agent=agent,
                model=model,
            )
            try:
                return schema.model_validate_json(strip_json_fences(text))
            except ValidationError as e:
                last_error = _short_validation_error(e)
                log.warning("%s: invalid JSON on attempt %d: %s", agent, attempt, last_error)
                if on_status:
                    on_status("retrying", f"Model returned invalid output (attempt {attempt}); retrying")
                feedback = (
                    "\n\nYour previous response did not match the required JSON schema. "
                    f"Validation errors: {last_error}\nReturn ONLY valid JSON matching the schema."
                )
        raise GeminiError(
            f"{agent}: Gemini returned output that failed validation "
            f"{self.cfg.gemini_validation_retries} times. Last error: {last_error}",
            kind="invalid_output",
        )

    # ---------------- internals ----------------
    def _require_config(self) -> None:
        if not self.cfg.gemini_api_key:
            raise GeminiError(
                "GEMINI_API_KEY is not set. Add it to .env, or set MOCK_GEMINI=true to run with canned responses.",
                kind="config",
            )
        if not self.cfg.gemini_model:
            raise GeminiError("GEMINI_MODEL is not set in .env.", kind="config")
        # GEMINI_MODEL_HEAVY falls back to GEMINI_MODEL, so nothing more to check.

    def _client(self):
        if self._sdk is None:
            from google import genai

            self._sdk = genai.Client(api_key=self.cfg.gemini_api_key)
        return self._sdk

    def _call_with_backoff(self, *, contents, schema, system_instruction, on_status, agent, model) -> str:
        from google.genai import types

        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            response_mime_type="application/json",
            response_json_schema=inline_json_schema(schema),
        )
        retries = 0
        while True:
            try:
                try:
                    resp = self._client().models.generate_content(model=model, contents=contents, config=config)
                except Exception as e:
                    self._record_usage(model, "rate_limited" if is_rate_limit(e) else "error")
                    raise
                self._record_usage(model, "ok")
                text = getattr(resp, "text", None)
                if not text:
                    reason = _finish_reason(resp)
                    raise GeminiError(
                        f"{agent}: Gemini returned an empty response{f' (finish reason: {reason})' if reason else ''}.",
                        kind="invalid_output",
                    )
                return text
            except GeminiError:
                raise
            except Exception as e:  # SDK APIError or network error
                rate_limited = is_rate_limit(e)
                transient = is_transient(e) or _is_network_error(e)
                if not (rate_limited or transient):
                    raise GeminiError(_describe_api_error(agent, e), code=getattr(e, "code", None)) from e
                retries += 1
                if retries > self.cfg.gemini_max_retries:
                    kind = "rate_limit" if rate_limited else "api"
                    raise GeminiError(
                        f"{agent}: {'rate limit' if rate_limited else 'temporary API error'} persisted after "
                        f"{self.cfg.gemini_max_retries} retries. {_describe_api_error(agent, e)}",
                        kind=kind,
                        code=getattr(e, "code", None),
                    ) from e
                delay = self.backoff_delay(retries, parse_retry_delay(e))
                msg = (
                    f"rate limited, retrying in {delay:.0f}s (attempt {retries}/{self.cfg.gemini_max_retries})"
                    if rate_limited
                    else f"temporary API error ({_short_cause(e)}), retrying in {delay:.0f}s "
                    f"(attempt {retries}/{self.cfg.gemini_max_retries})"
                )
                log.warning("%s: %s | cause: %s", agent, msg, _describe_api_error(agent, e)[:500])
                if on_status:
                    on_status("rate_limited" if rate_limited else "retrying", msg)
                self._sleep(delay)

    def backoff_delay(self, retry_number: int, server_delay: float | None) -> float:
        exp = min(self.cfg.gemini_backoff_base ** retry_number, self.cfg.gemini_backoff_max)
        jitter = random.uniform(0, 1)
        if server_delay is not None:
            # Respect the server's hint; never go below it.
            return max(server_delay, 0) + jitter
        return exp + jitter

    def _build_file_parts(self, files: Sequence[FileInput], on_status: StatusCallback | None) -> list[Any]:
        from google.genai import types

        parts: list[Any] = []
        inline_max = self.cfg.gemini_inline_max_mb * 1024 * 1024
        for f in files:
            size = f.path.stat().st_size
            if size <= inline_max and not f.mime_type.startswith(("audio/", "video/")):
                parts.append(types.Part.from_bytes(data=f.path.read_bytes(), mime_type=f.mime_type))
            else:
                parts.append(self._media_part(self.upload_file(f, on_status), f))
        return parts

    @staticmethod
    def _media_part(uploaded: Any, f: FileInput) -> Any:
        """The uploaded file as-is, or wrapped in a Part carrying fps / media resolution when those are set."""
        if f.fps is None and not f.media_resolution:
            return uploaded
        from google.genai import types

        return types.Part(
            file_data=types.FileData(file_uri=uploaded.uri, mime_type=uploaded.mime_type or f.mime_type),
            video_metadata=types.VideoMetadata(fps=f.fps) if f.fps is not None else None,
            media_resolution=(types.PartMediaResolution(level=f"MEDIA_RESOLUTION_{f.media_resolution.upper()}")
                              if f.media_resolution else None),
        )

    def upload_file(self, f: FileInput, on_status: StatusCallback | None = None):
        """Upload via the Files API and wait until ACTIVE. Reuses uploads of the same content in-process."""
        from google.genai import types

        key = f.sha256 or str(f.path)
        with self._lock:
            cached = self._upload_cache.get(key)
        if cached is not None:
            return cached
        if on_status:
            on_status("uploading", f"Uploading {f.display_name or f.path.name} to Gemini")
        client = self._client()
        try:
            uploaded = client.files.upload(
                file=str(f.path),
                config=types.UploadFileConfig(mime_type=f.mime_type, display_name=f.display_name or f.path.name),
            )
        except Exception as e:
            raise GeminiError(f"Upload of {f.path.name} to Gemini failed: {_describe_api_error('upload', e)}",
                              kind="file") from e
        deadline = time.monotonic() + self.cfg.gemini_file_timeout
        while _state_name(uploaded) == "PROCESSING":
            if time.monotonic() > deadline:
                raise GeminiError(
                    f"Gemini took longer than {self.cfg.gemini_file_timeout}s to process {f.path.name}.", kind="file"
                )
            if on_status:
                on_status("waiting_file", f"Gemini is processing {f.path.name}")
            self._sleep(3)
            uploaded = client.files.get(name=uploaded.name)
        if _state_name(uploaded) != "ACTIVE":
            raise GeminiError(f"Gemini could not process {f.path.name} (state {_state_name(uploaded)}).", kind="file")
        with self._lock:
            self._upload_cache[key] = uploaded
        return uploaded

    def _mock_response(self, agent: str, schema: type[T], mock_key: str | None) -> T:
        agent_dir = self._mock_dir / agent
        candidates = []
        if mock_key:
            candidates.append(agent_dir / f"{mock_key}.json")
        candidates.append(agent_dir / "_default.json")
        for path in candidates:
            if path.exists():
                try:
                    return schema.model_validate_json(path.read_text(encoding="utf-8"))
                except ValidationError as e:
                    raise GeminiError(
                        f"Mock response {path.name} for {agent} does not match its schema: {_short_validation_error(e)}",
                        kind="mock",
                    ) from e
        raise GeminiError(
            f"MOCK_GEMINI is on but no mock response exists for agent '{agent}' (key '{mock_key}'). "
            f"Looked in {agent_dir}.",
            kind="mock",
        )


# ---------------- helpers ----------------
def inline_json_schema(schema: type[BaseModel]) -> dict:
    """Pydantic JSON Schema with every $ref expanded and $defs removed (portable across models)."""
    raw = schema.model_json_schema()
    defs = raw.pop("$defs", {})

    def expand(node: Any, depth: int = 0) -> Any:
        if depth > 50:
            raise ValueError(f"Schema for {schema.__name__} is too deeply nested or recursive")
        if isinstance(node, dict):
            if "$ref" in node:
                name = node["$ref"].split("/")[-1]
                merged = {**defs[name], **{k: v for k, v in node.items() if k != "$ref"}}
                return expand(merged, depth + 1)
            return {k: expand(v, depth + 1) for k, v in node.items()}
        if isinstance(node, list):
            return [expand(v, depth + 1) for v in node]
        return node

    return expand(raw)


def _sha256_path(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _state_name(file_obj: Any) -> str:
    state = getattr(file_obj, "state", None)
    if state is None:
        return "ACTIVE"
    return str(getattr(state, "name", state)).split(".")[-1].upper()


def _finish_reason(resp: Any) -> str | None:
    try:
        cand = resp.candidates[0]
        fr = cand.finish_reason
        return str(getattr(fr, "name", fr))
    except Exception:
        return None


def _short_cause(e: Exception) -> str:
    code, status = getattr(e, "code", None), getattr(e, "status", None)
    if code:
        return f"HTTP {code}{' ' + status if status else ''}"
    return type(e).__name__


def _is_network_error(e: Exception) -> bool:
    name = type(e).__name__.lower()
    return any(k in name for k in ("timeout", "connecterror", "connectionerror", "remoteprotocol", "readerror"))


def _describe_api_error(agent: str, e: Exception) -> str:
    code = getattr(e, "code", None)
    status = getattr(e, "status", None)
    message = getattr(e, "message", None) or str(e)
    hint = ""
    if code in (401, 403):
        hint = " Check that GEMINI_API_KEY is valid and has access to this model."
    elif code == 404:
        hint = " Check GEMINI_MODEL in .env."
    elif code == 400:
        hint = " The request was rejected; the file type or size may be unsupported."
    prefix = f"HTTP {code} {status or ''}".strip() if code else type(e).__name__
    return f"{agent}: {prefix}: {message}.{hint}"


def _short_validation_error(e: ValidationError) -> str:
    parts = []
    for err in e.errors()[:5]:
        loc = ".".join(str(x) for x in err.get("loc", ()))
        parts.append(f"{loc or '(root)'}: {err.get('msg')}")
    more = f" (+{e.error_count() - 5} more)" if e.error_count() > 5 else ""
    return "; ".join(parts) + more


_default_client: GeminiClient | None = None


def get_client() -> GeminiClient:
    global _default_client
    if _default_client is None:
        _default_client = GeminiClient()
    return _default_client


def dump_json(obj: BaseModel) -> str:
    return json.dumps(obj.model_dump(mode="json"), ensure_ascii=False, indent=2)
