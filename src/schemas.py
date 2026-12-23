"""Request/response models (Pydantic).

Validation lives here so the route functions in ``main.py`` stay
focused on behaviour: bad URLs, bad aliases and silly expiry values
are rejected with 422 before any database work happens.
"""

from __future__ import annotations

from typing import Optional
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator

from .shortener import validate_alias


class ShortenRequest(BaseModel):
    """Body for POST /shorten."""

    url: str = Field(..., description="The long URL to shorten (http or https).")
    custom_alias: Optional[str] = Field(
        default=None,
        description="Optional alias, e.g. 'my-blog'. 3-32 chars: letters, numbers, '-' or '_'.",
    )
    expires_in_days: Optional[int] = Field(
        default=None,
        ge=1,
        le=3650,
        description="Optional lifetime in days (1 to 3650). Omit for no expiry.",
    )

    @field_validator("url")
    @classmethod
    def url_must_be_http(cls, value: str) -> str:
        value = value.strip()
        parsed = urlparse(value)
        if parsed.scheme not in ("http", "https"):
            raise ValueError("url must start with http:// or https://")
        if not parsed.netloc:
            raise ValueError("url must include a host, e.g. https://example.com")
        # Reject things like "https://example" (no dot) while still
        # allowing localhost for local development links.
        host = parsed.hostname or ""
        if "." not in host and host != "localhost":
            raise ValueError("url host does not look valid, e.g. https://example.com")
        return value

    @field_validator("custom_alias")
    @classmethod
    def alias_must_be_valid(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return validate_alias(value.strip())


class ShortenResponse(BaseModel):
    """Response for POST /shorten (201)."""

    code: str
    short_url: str
    original_url: str
    created_at: str
    expires_at: Optional[str] = None


class StatsResponse(BaseModel):
    """Response for GET /stats/{code}."""

    code: str
    original_url: str
    clicks: int
    created_at: str
    expires_at: Optional[str] = None
    is_expired: bool
    last_clicked_at: Optional[str] = None
