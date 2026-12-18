import hashlib
import io
import os

import pytest

from storage import (
    UnsupportedFileType,
    check_integrity,
    classify,
    make_writable,
    safe_filename,
    sha256_file,
    sha256_stream,
    store_original,
)


def test_sha256_known_vector():
    # SHA-256("abc") from FIPS 180-2
    assert sha256_stream(io.BytesIO(b"abc")) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_sha256_large_stream_matches_hashlib():
    data = os.urandom(3 * 1024 * 1024 + 17)  # spans several chunks
    assert sha256_stream(io.BytesIO(data)) == hashlib.sha256(data).hexdigest()


def test_store_original_hashes_and_is_read_only(tmp_path):
    data = "FIR text with हिंदी".encode("utf-8")
    stored = store_original(io.BytesIO(data), tmp_path, "abc123", "fir.txt", max_bytes=10_000)
    assert stored.sha256 == hashlib.sha256(data).hexdigest()
    assert stored.size == len(data)
    assert stored.path.read_bytes() == data
    assert sha256_file(stored.path) == stored.sha256
    with pytest.raises(PermissionError):
        open(stored.path, "ab").close()
    make_writable(stored.path)


def test_store_original_refuses_overwrite(tmp_path):
    s = store_original(io.BytesIO(b"x"), tmp_path, "id1", "a.txt", max_bytes=100)
    with pytest.raises(FileExistsError):
        store_original(io.BytesIO(b"y"), tmp_path, "id1", "a.txt", max_bytes=100)
    assert s.path.read_bytes() == b"x"
    make_writable(s.path)


def test_store_original_size_limit_leaves_no_file(tmp_path):
    with pytest.raises(ValueError):
        store_original(io.BytesIO(b"x" * 101), tmp_path, "id2", "big.txt", max_bytes=100)
    assert not any(tmp_path.iterdir())


def test_integrity_ok_modified_missing(tmp_path):
    s = store_original(io.BytesIO(b"original"), tmp_path, "id3", "e.txt", max_bytes=100)
    assert check_integrity("id3", "e.txt", s.path, s.sha256).status == "ok"
    make_writable(s.path)
    s.path.write_bytes(b"tampered")
    r = check_integrity("id3", "e.txt", s.path, s.sha256)
    assert r.status == "modified" and r.actual != r.expected
    s.path.unlink()
    assert check_integrity("id3", "e.txt", s.path, s.sha256).status == "missing"


@pytest.mark.parametrize(
    "name,etype",
    [("FIR.PDF", "document"), ("w.txt", "document"), ("p.jpg", "image"), ("call.mp3", "audio"),
     ("cctv.mp4", "video"), ("clip.MOV", "video")],
)
def test_classify(name, etype):
    assert classify(name)[0] == etype


def test_classify_rejects_unknown():
    with pytest.raises(UnsupportedFileType):
        classify("malware.exe")


def test_safe_filename_strips_paths():
    assert safe_filename("../../etc/passwd") == "passwd"
    assert "/" not in safe_filename("a/b\\c d.txt")
