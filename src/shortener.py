"""Short-code generation and alias validation.

Two ideas live here:

1. Base62 encoding -- turning a number into a short string using
   0-9, a-z and A-Z (62 symbols). I use it in ``encode_base62`` so the
   maths behind short codes is explicit and testable.
2. Random code generation -- the API itself picks random codes with
   ``secrets.choice`` so codes are not predictable from each other
   (if codes were just 1, 2, 3... encoded, anyone could guess the
   next person's link). Collisions are handled by retrying in
   ``main.py`` when the database rejects a duplicate code.
"""

from __future__ import annotations

import re
import secrets

BASE62_ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"

DEFAULT_CODE_LENGTH = 6

# Aliases a user may pick themselves: letters, numbers, "-" and "_",
# between 3 and 32 characters. Anything else (spaces, slashes, dots)
# would break the URL or look confusing, so it is rejected.
ALIAS_PATTERN = re.compile(r"^[A-Za-z0-9_-]{3,32}$")

# Words the API already uses for its own routes. Letting someone claim
# "health" or "stats" as an alias would shadow those endpoints.
RESERVED_ALIASES = {"health", "stats", "shorten", "docs", "redoc", "openapi.json"}


def encode_base62(number: int) -> str:
    """Encode a non-negative integer as a base62 string.

    This is the same idea as writing a number in base 10, except each
    "digit" can be one of 62 characters, so numbers stay short:
    62**6 is about 56 billion, which is why 6-character codes are
    plenty for a project of this size.
    """
    if number < 0:
        raise ValueError("base62 encoding only supports non-negative integers")
    if number == 0:
        return BASE62_ALPHABET[0]

    digits: list[str] = []
    while number > 0:
        number, remainder = divmod(number, 62)
        digits.append(BASE62_ALPHABET[remainder])
    return "".join(reversed(digits))


def decode_base62(code: str) -> int:
    """Decode a base62 string back into an integer (inverse of encode)."""
    if not code:
        raise ValueError("cannot decode an empty code")

    number = 0
    for char in code:
        if char not in BASE62_ALPHABET:
            raise ValueError(f"invalid base62 character: {char!r}")
        number = number * 62 + BASE62_ALPHABET.index(char)
    return number


def generate_code(length: int = DEFAULT_CODE_LENGTH) -> str:
    """Return a random base62 code of the given length.

    ``secrets`` is used instead of ``random`` because it is designed
    for values that should not be guessable.
    """
    if length < 1:
        raise ValueError("code length must be at least 1")
    return "".join(secrets.choice(BASE62_ALPHABET) for _ in range(length))


def validate_alias(alias: str) -> str:
    """Check a custom alias and return it unchanged if it is usable.

    Raises ``ValueError`` with a plain-English message otherwise; the
    API layer turns that into a 422 response.
    """
    if not ALIAS_PATTERN.match(alias):
        raise ValueError(
            "custom_alias must be 3-32 characters and contain only "
            "letters, numbers, '-' or '_'"
        )
    if alias.lower() in RESERVED_ALIASES:
        raise ValueError(f"'{alias}' is reserved and cannot be used as an alias")
    return alias
