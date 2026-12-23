"""API tests using FastAPI's TestClient against a temporary database."""

import sqlite3
from datetime import datetime, timedelta, timezone

from src.rate_limit import RateLimiter

EXAMPLE_URL = "https://example.com/some/long/page?with=query"


def shorten(client, **overrides):
    payload = {"url": EXAMPLE_URL}
    payload.update(overrides)
    return client.post("/shorten", json=payload)


def backdate_expiry(db_path: str, code: str) -> None:
    """Move a link's expiry into the past, as if time had passed."""
    past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            "UPDATE links SET expires_at = ? WHERE code = ?", (past, code)
        )


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_shorten_returns_a_code_and_short_url(client):
    response = shorten(client)
    assert response.status_code == 201

    body = response.json()
    assert len(body["code"]) == 6
    assert body["short_url"].endswith(f"/{body['code']}")
    assert body["original_url"] == EXAMPLE_URL
    assert body["created_at"]
    assert body["expires_at"] is None


def test_same_url_can_be_shortened_twice_with_different_codes(client):
    first = shorten(client).json()["code"]
    second = shorten(client).json()["code"]
    assert first != second


def test_custom_alias_is_used_as_the_code(client):
    response = shorten(client, custom_alias="my-blog")
    assert response.status_code == 201
    assert response.json()["code"] == "my-blog"


def test_duplicate_custom_alias_returns_409(client):
    assert shorten(client, custom_alias="my-blog").status_code == 201
    response = shorten(client, custom_alias="my-blog")
    assert response.status_code == 409


def test_invalid_alias_returns_422(client):
    assert shorten(client, custom_alias="no spaces!").status_code == 422
    assert shorten(client, custom_alias="ab").status_code == 422


def test_reserved_alias_returns_422(client):
    assert shorten(client, custom_alias="health").status_code == 422


def test_invalid_urls_return_422(client):
    for bad_url in ["not-a-url", "ftp://example.com/file", "https://", ""]:
        assert shorten(client, url=bad_url).status_code == 422, bad_url


def test_expires_in_days_sets_expiry(client):
    body = shorten(client, expires_in_days=7).json()
    created = datetime.fromisoformat(body["created_at"])
    expires = datetime.fromisoformat(body["expires_at"])
    assert expires - created == timedelta(days=7)


def test_invalid_expiry_returns_422(client):
    assert shorten(client, expires_in_days=0).status_code == 422
    assert shorten(client, expires_in_days=-3).status_code == 422


def test_redirect_is_307_to_original_url(client):
    code = shorten(client, custom_alias="go-here").json()["code"]
    response = client.get(f"/{code}")
    assert response.status_code == 307
    assert response.headers["location"] == EXAMPLE_URL


def test_redirect_increments_click_count(client):
    code = shorten(client).json()["code"]
    assert client.get(f"/stats/{code}").json()["clicks"] == 0

    client.get(f"/{code}")
    client.get(f"/{code}")

    stats = client.get(f"/stats/{code}").json()
    assert stats["clicks"] == 2
    assert stats["last_clicked_at"] is not None


def test_unknown_code_returns_404(client):
    assert client.get("/does-not-exist").status_code == 404
    assert client.get("/stats/does-not-exist").status_code == 404


def test_expired_link_returns_410(client, db_path):
    code = shorten(client, expires_in_days=1).json()["code"]
    backdate_expiry(db_path, code)

    assert client.get(f"/{code}").status_code == 410

    # Stats still work for an expired link, and say so.
    stats = client.get(f"/stats/{code}").json()
    assert stats["is_expired"] is True
    assert stats["clicks"] == 0  # the 410 visit was not counted


def test_stats_shape(client):
    code = shorten(client, custom_alias="tracked", expires_in_days=30).json()["code"]
    stats = client.get(f"/stats/{code}").json()
    assert stats["code"] == "tracked"
    assert stats["original_url"] == EXAMPLE_URL
    assert stats["clicks"] == 0
    assert stats["created_at"]
    assert stats["expires_at"]
    assert stats["is_expired"] is False
    assert stats["last_clicked_at"] is None


def test_rate_limit_returns_429(make_client):
    client = make_client(RateLimiter(max_requests=2, window_seconds=60))
    assert shorten(client).status_code == 201
    assert shorten(client).status_code == 201

    response = shorten(client)
    assert response.status_code == 429
    assert "Retry-After" in response.headers
