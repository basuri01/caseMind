"""Evidence storage: SHA-256 hashing, write-once originals, separate processed outputs."""
from __future__ import annotations

import hashlib
import mimetypes
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

CHUNK = 1024 * 1024

EXTENSION_TYPES: dict[str, str] = {
    # documents
    ".pdf": "document", ".txt": "document", ".md": "document",
    # images
    ".jpg": "image", ".jpeg": "image", ".png": "image", ".webp": "image", ".heic": "image", ".heif": "image",
    # audio
    ".mp3": "audio", ".wav": "audio", ".m4a": "audio", ".aac": "audio", ".ogg": "audio", ".flac": "audio",
    ".aiff": "audio",
    # video
    ".mp4": "video", ".mov": "video", ".avi": "video", ".mkv": "video", ".webm": "video", ".mpeg": "video",
    ".mpg": "video", ".3gp": "video", ".wmv": "video", ".flv": "video",
}

EXTRA_MIME = {
    ".md": "text/markdown", ".m4a": "audio/mp4", ".aac": "audio/aac", ".flac": "audio/flac",
    ".ogg": "audio/ogg", ".heic": "image/heic", ".heif": "image/heif", ".webp": "image/webp",
    ".mkv": "video/x-matroska", ".webm": "video/webm", ".3gp": "video/3gpp", ".aiff": "audio/aiff",
    ".wav": "audio/wav", ".mp3": "audio/mpeg",
}


class UnsupportedFileType(ValueError):
    pass


def classify(filename: str) -> tuple[str, str]:
    """Return (evidence_type, mime_type) from the file extension."""
    ext = Path(filename).suffix.lower()
    etype = EXTENSION_TYPES.get(ext)
    if etype is None:
        supported = ", ".join(sorted(EXTENSION_TYPES))
        raise UnsupportedFileType(f"Unsupported file type '{ext or '(none)'}'. Supported: {supported}")
    mime = EXTRA_MIME.get(ext) or mimetypes.guess_type(filename)[0] or "application/octet-stream"
    return etype, mime


def sha256_stream(stream: BinaryIO) -> str:
    h = hashlib.sha256()
    for chunk in iter(lambda: stream.read(CHUNK), b""):
        h.update(chunk)
    return h.hexdigest()


def sha256_file(path: Path | str) -> str:
    with open(path, "rb") as f:
        return sha256_stream(f)


def safe_filename(name: str) -> str:
    name = Path(name).name  # drop any directory components
    name = re.sub(r"[^\w.\-]+", "_", name, flags=re.UNICODE).strip("._")
    return name[:180] or "file"


@dataclass
class StoredFile:
    path: Path
    sha256: str
    size: int


def store_original(src: BinaryIO, dest_dir: Path, file_id: str, filename: str, max_bytes: int) -> StoredFile:
    """Stream an upload to disk while hashing; mark the result read-only. Never overwrites."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{file_id}_{safe_filename(filename)}"
    if dest.exists():
        raise FileExistsError(f"Refusing to overwrite existing evidence file {dest}")
    h = hashlib.sha256()
    size = 0
    try:
        with open(dest, "xb") as out:
            for chunk in iter(lambda: src.read(CHUNK), b""):
                size += len(chunk)
                if size > max_bytes:
                    raise ValueError(f"File exceeds the upload limit of {max_bytes // (1024 * 1024)} MB")
                h.update(chunk)
                out.write(chunk)
    except Exception:
        if dest.exists():
            dest.unlink()
        raise
    make_read_only(dest)
    return StoredFile(path=dest, sha256=h.hexdigest(), size=size)


def make_read_only(path: Path) -> None:
    os.chmod(path, stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)


def make_writable(path: Path) -> None:
    """Only used for test cleanup / case deletion — never during normal processing."""
    os.chmod(path, stat.S_IREAD | stat.S_IWRITE)


@dataclass
class IntegrityResult:
    file_id: str
    filename: str
    expected: str
    actual: str | None
    status: str  # ok | modified | missing

    @property
    def ok(self) -> bool:
        return self.status == "ok"


def check_integrity(file_id: str, filename: str, path: Path | str, expected_sha256: str) -> IntegrityResult:
    p = Path(path)
    if not p.exists():
        return IntegrityResult(file_id, filename, expected_sha256, None, "missing")
    actual = sha256_file(p)
    return IntegrityResult(
        file_id, filename, expected_sha256, actual, "ok" if actual == expected_sha256 else "modified"
    )


def processed_path(processed_dir: Path, case_id: str, file_id: str, suffix: str) -> Path:
    """Where agent outputs for a file go. Separate tree from originals."""
    d = processed_dir / case_id
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{file_id}.{suffix}"
