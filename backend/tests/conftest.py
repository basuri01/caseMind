"""Test setup: isolated temp DB + storage, mock Gemini. Env is set before app modules are imported."""
import os
import shutil
import stat
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="casemind_test_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP / 'test.db').as_posix()}"
os.environ["STORAGE_DIR"] = str(_TMP / "storage")
os.environ["MOCK_GEMINI"] = "true"
os.environ["SNAPSHOTS_DIR"] = str(_TMP / "snapshots")

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _tables():
    from db import init_db

    init_db()


@pytest.fixture(scope="session")
def client():
    from main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture()
def db():
    from db import SessionLocal

    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


def _force_remove(func, path, _exc):
    os.chmod(path, stat.S_IWRITE)
    func(path)


def pytest_sessionfinish(session, exitstatus):
    try:
        from db import engine

        engine.dispose()
    except Exception:
        pass
    if sys.version_info >= (3, 12):
        shutil.rmtree(_TMP, onexc=_force_remove)
    else:  # pragma: no cover
        shutil.rmtree(_TMP, onerror=_force_remove)
