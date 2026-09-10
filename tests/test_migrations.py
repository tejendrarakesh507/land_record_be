"""Migration smoke tests.

SQLite path always runs (offline, no server needed). The Postgres path only
runs when TEST_DATABASE_URL is set, so CI/local runs don't need a live server.
"""
import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, inspect

BACKEND_DIR = Path(__file__).resolve().parents[1]
EXPECTED_TABLES = {"users", "records", "audit_log", "refresh_tokens", "alembic_version"}


def _alembic(*args: str, env: dict) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        capture_output=True,
        text=True,
        env=env,
        cwd=BACKEND_DIR,
    )


def _table_names(url: str) -> set[str]:
    engine = create_engine(url)
    try:
        return set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_alembic_upgrade_on_sqlite():
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        url = f"sqlite:///{Path(td) / 'mig.db'}"
        env = {**os.environ, "DATABASE_URL": url}
        r = _alembic("upgrade", "head", env=env)
        assert r.returncode == 0, r.stdout + r.stderr
        assert EXPECTED_TABLES <= _table_names(url), _table_names(url)


def test_alembic_upgrade_on_postgres():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        import pytest

        pytest.skip("TEST_DATABASE_URL not set")
    env = {**os.environ, "DATABASE_URL": url}
    down = _alembic("downgrade", "base", env=env)
    assert down.returncode == 0, down.stdout + down.stderr
    r = _alembic("upgrade", "head", env=env)
    assert r.returncode == 0, r.stdout + r.stderr
