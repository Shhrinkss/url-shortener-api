"""Shared test fixtures.

Each test gets its own temporary SQLite database (via pytest's
``tmp_path``), so tests never touch a real ``urls.db`` and can run
in any order.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# Make `src` importable when pytest is run from the project root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Importing src.main builds the default app, which initialises its
# database. Point that at a throwaway temp file so running the tests
# never creates a real urls.db in the project folder. (Each test's
# own app still gets its own tmp_path database below.)
os.environ.setdefault(
    "URL_SHORTENER_DB_PATH",
    str(Path(tempfile.mkdtemp(prefix="url-shortener-tests-")) / "default.db"),
)

from src.main import create_app  # noqa: E402
from src.rate_limit import RateLimiter  # noqa: E402


@pytest.fixture()
def db_path(tmp_path: Path) -> str:
    return str(tmp_path / "test_urls.db")


@pytest.fixture()
def make_client(db_path: str):
    """Factory so a test can customise the rate limiter if it wants."""

    def _make(rate_limiter: RateLimiter | None = None) -> TestClient:
        # Generous default limit so ordinary tests never hit 429;
        # the rate-limit test passes its own strict limiter.
        limiter = rate_limiter or RateLimiter(max_requests=1000, window_seconds=60)
        app = create_app(db_path=db_path, rate_limiter=limiter)
        # follow_redirects=False so tests can assert on the 307 itself.
        return TestClient(app, follow_redirects=False)

    return _make


@pytest.fixture()
def client(make_client) -> TestClient:
    return make_client()
