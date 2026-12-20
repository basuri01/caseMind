"""Application settings, read from the environment, backend/.env, then the repo-root .env (older setups)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent
REPO_ROOT = BACKEND_DIR.parent

# backend/.env (see backend/.env.example); never committed. A repo-root .env is still read as a fallback for
# values not set in backend/.env. Real environment variables win over both.
load_dotenv(BACKEND_DIR / ".env")
load_dotenv(REPO_ROOT / ".env")


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    raw = os.getenv(name)
    return int(raw) if raw and raw.strip() else default


def _str(name: str, default: str) -> str:
    raw = os.getenv(name)
    return raw.strip() if raw and raw.strip() else default


def _float(name: str, default: float) -> float:
    raw = os.getenv(name)
    return float(raw) if raw and raw.strip() else default


@dataclass
class Settings:
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip())
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "").strip())
    # Heavier model for audio, video, correlation and report agents; empty -> falls back to GEMINI_MODEL.
    gemini_model_heavy_raw: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL_HEAVY", "").strip())
    # On-disk response cache (keyed by file hashes + agent + model + prompt version + prompt)
    gemini_cache: bool = field(default_factory=lambda: _bool("GEMINI_CACHE", True))
    mock_gemini: bool = field(default_factory=lambda: _bool("MOCK_GEMINI", False))
    database_url: str = field(
        default_factory=lambda: _str("DATABASE_URL", f"sqlite:///{(BACKEND_DIR / 'casemind.db').as_posix()}")
    )
    storage_dir: Path = field(
        default_factory=lambda: Path(_str("STORAGE_DIR", str(BACKEND_DIR / "storage"))).resolve()
    )
    # Rate-limit / retry behaviour
    gemini_concurrency: int = field(default_factory=lambda: _int("GEMINI_CONCURRENCY", 1))
    gemini_max_retries: int = field(default_factory=lambda: _int("GEMINI_MAX_RETRIES", 6))
    gemini_validation_retries: int = field(default_factory=lambda: _int("GEMINI_VALIDATION_RETRIES", 3))
    gemini_backoff_base: float = field(default_factory=lambda: _float("GEMINI_BACKOFF_BASE", 2.0))
    gemini_backoff_max: float = field(default_factory=lambda: _float("GEMINI_BACKOFF_MAX", 90.0))
    gemini_file_timeout: int = field(default_factory=lambda: _int("GEMINI_FILE_TIMEOUT", 300))
    gemini_inline_max_mb: int = field(default_factory=lambda: _int("GEMINI_INLINE_MAX_MB", 15))
    # Per-HTTP-request timeout (seconds). The SDK has none by default, so a stalled connection could hang a run.
    gemini_http_timeout: int = field(default_factory=lambda: _int("GEMINI_HTTP_TIMEOUT", 300))
    # Retries for calls made while an officer waits on an HTTP request (report, ask, verify): fail fast with 502.
    gemini_interactive_max_retries: int = field(
        default_factory=lambda: _int("GEMINI_INTERACTIVE_MAX_RETRIES", 2))
    # Video sampling for the video agent (API default is 1 fps at 70 tokens/frame; "high" = 280 tokens/frame).
    gemini_video_fps: float = field(default_factory=lambda: _float("GEMINI_VIDEO_FPS", 5.0))
    gemini_video_resolution: str = field(
        default_factory=lambda: os.getenv("GEMINI_VIDEO_RESOLUTION", "high").strip().lower())
    orchestrator: str = field(default_factory=lambda: _str("ORCHESTRATOR", "python").lower())
    max_upload_mb: int = field(default_factory=lambda: _int("MAX_UPLOAD_MB", 500))
    # Demo snapshots (exported cases); kept out of git by the repo .gitignore (snapshots/*).
    snapshots_dir: Path = field(
        default_factory=lambda: Path(_str("SNAPSHOTS_DIR", str(REPO_ROOT / "snapshots"))).resolve()
    )
    demo_snapshot: str = field(default_factory=lambda: _str("DEMO_SNAPSHOT", "market-road-demo"))
    cors_origins: list[str] = field(
        default_factory=lambda: [
            o.strip() for o in _str("CORS_ORIGINS", "http://localhost:3000").split(",") if o.strip()
        ]
    )

    @property
    def gemini_model_heavy(self) -> str:
        return self.gemini_model_heavy_raw or self.gemini_model

    @property
    def cache_dir(self) -> Path:
        return self.storage_dir / "gemini_cache"

    @property
    def originals_dir(self) -> Path:
        return self.storage_dir / "originals"

    @property
    def processed_dir(self) -> Path:
        return self.storage_dir / "processed"


settings = Settings()
