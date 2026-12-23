"""URL Shortener API -- FastAPI application.

Endpoints:
    GET  /health        -> {"status": "ok"}
    POST /shorten       -> create a short code (201)
    GET  /stats/{code}  -> click analytics for a code
    GET  /{code}        -> 307 redirect to the original URL

Run it with:
    uvicorn src.main:app --reload

Configuration via environment variables:
    URL_SHORTENER_DB_PATH       SQLite file path (default: urls.db)
    RATE_LIMIT_MAX              max POST /shorten per IP per window (default: 30, 0 disables)
    RATE_LIMIT_WINDOW_SECONDS   rate-limit window in seconds (default: 60)
"""

from __future__ import annotations

import math
import os
import sqlite3
from datetime import datetime, timedelta
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse

from . import database
from .rate_limit import RateLimiter
from .schemas import ShortenRequest, ShortenResponse, StatsResponse
from .shortener import DEFAULT_CODE_LENGTH, generate_code

# How many times to retry when a random code collides with an
# existing one before giving up. With 62**6 possible 6-char codes,
# even a handful of retries makes failure practically impossible
# at this project's scale; later attempts use longer codes.
MAX_CODE_ATTEMPTS = 10


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def _is_expired(link: dict, now: datetime) -> bool:
    if not link["expires_at"]:
        return False
    return datetime.fromisoformat(link["expires_at"]) <= now


def create_app(
    db_path: Optional[str] = None,
    rate_limiter: Optional[RateLimiter] = None,
) -> FastAPI:
    """Build the app. Tests pass a temp DB path and their own limiter."""
    resolved_db_path = database.get_db_path(db_path)
    database.init_db(resolved_db_path)

    limiter = rate_limiter or RateLimiter(
        max_requests=_env_int("RATE_LIMIT_MAX", 30),
        window_seconds=_env_float("RATE_LIMIT_WINDOW_SECONDS", 60.0),
    )

    app = FastAPI(
        title="URL Shortener API",
        description="Shorten URLs, redirect with short codes, and track clicks.",
        version="1.0.0",
    )
    # Kept on app.state so tests/tools can see which DB is in use.
    app.state.db_path = resolved_db_path
    app.state.rate_limiter = limiter

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/")
    def root() -> dict:
        return {
            "service": "URL Shortener API",
            "docs": "/docs",
            "endpoints": ["POST /shorten", "GET /{code}", "GET /stats/{code}", "GET /health"],
        }

    @app.post("/shorten", response_model=ShortenResponse, status_code=201)
    def shorten(payload: ShortenRequest, request: Request) -> ShortenResponse:
        client_ip = request.client.host if request.client else "unknown"
        allowed, retry_after = limiter.check(client_ip)
        if not allowed:
            raise HTTPException(
                status_code=429,
                detail="Too many requests. Please try again later.",
                headers={"Retry-After": str(math.ceil(retry_after))},
            )

        now = database.utc_now()
        expires_at = (
            now + timedelta(days=payload.expires_in_days)
            if payload.expires_in_days is not None
            else None
        )

        if payload.custom_alias:
            try:
                link = database.create_link(
                    resolved_db_path, payload.custom_alias, payload.url, now, expires_at
                )
            except sqlite3.IntegrityError:
                raise HTTPException(
                    status_code=409,
                    detail=f"Alias '{payload.custom_alias}' is already taken.",
                ) from None
        else:
            link = None
            for attempt in range(MAX_CODE_ATTEMPTS):
                # Start at 6 chars; if we keep colliding (very
                # unlikely), grow the code to widen the space.
                length = DEFAULT_CODE_LENGTH + (attempt // 5)
                code = generate_code(length)
                try:
                    link = database.create_link(
                        resolved_db_path, code, payload.url, now, expires_at
                    )
                    break
                except sqlite3.IntegrityError:
                    continue  # collision: just try another random code
            if link is None:
                raise HTTPException(
                    status_code=500,
                    detail="Could not generate a unique short code. Please retry.",
                )

        base_url = str(request.base_url).rstrip("/")
        return ShortenResponse(
            code=link["code"],
            short_url=f"{base_url}/{link['code']}",
            original_url=link["original_url"],
            created_at=link["created_at"],
            expires_at=link["expires_at"],
        )

    @app.get("/stats/{code}", response_model=StatsResponse)
    def stats(code: str) -> StatsResponse:
        link = database.get_link(resolved_db_path, code)
        if link is None:
            raise HTTPException(status_code=404, detail="Short code not found.")
        return StatsResponse(
            code=link["code"],
            original_url=link["original_url"],
            clicks=link["clicks"],
            created_at=link["created_at"],
            expires_at=link["expires_at"],
            is_expired=_is_expired(link, database.utc_now()),
            last_clicked_at=database.last_clicked_at(resolved_db_path, code),
        )

    # Registered last so it never shadows /health, /shorten or /stats.
    @app.get("/{code}")
    def redirect(code: str) -> RedirectResponse:
        link = database.get_link(resolved_db_path, code)
        if link is None:
            raise HTTPException(status_code=404, detail="Short code not found.")
        if _is_expired(link, database.utc_now()):
            raise HTTPException(status_code=410, detail="This short link has expired.")

        database.record_click(resolved_db_path, code)
        # 307 keeps the request method and tells browsers/caches this
        # is temporary, so every visit still reaches us and gets counted.
        return RedirectResponse(url=link["original_url"], status_code=307)

    return app


app = create_app()
