"""Unit tests for base62 encoding, code generation and alias rules."""

import pytest

from src.shortener import (
    BASE62_ALPHABET,
    decode_base62,
    encode_base62,
    generate_code,
    validate_alias,
)


def test_encode_known_values():
    assert encode_base62(0) == "0"
    assert encode_base62(1) == "1"
    assert encode_base62(61) == "Z"
    assert encode_base62(62) == "10"
    assert encode_base62(62**2) == "100"


def test_encode_decode_round_trip():
    for number in [0, 5, 61, 62, 12345, 62**6 - 1, 987654321]:
        assert decode_base62(encode_base62(number)) == number


def test_encode_rejects_negative():
    with pytest.raises(ValueError):
        encode_base62(-1)


def test_decode_rejects_invalid_characters():
    with pytest.raises(ValueError):
        decode_base62("abc!")
    with pytest.raises(ValueError):
        decode_base62("")


def test_generate_code_length_and_charset():
    code = generate_code()
    assert len(code) == 6
    assert all(char in BASE62_ALPHABET for char in code)
    assert len(generate_code(10)) == 10


def test_generate_code_rejects_bad_length():
    with pytest.raises(ValueError):
        generate_code(0)


def test_validate_alias_accepts_good_aliases():
    assert validate_alias("my-blog") == "my-blog"
    assert validate_alias("notes_2026") == "notes_2026"
    assert validate_alias("abc") == "abc"


@pytest.mark.parametrize(
    "alias",
    ["ab", "a" * 33, "has space", "slash/inside", "dot.name", "", "emoji-🔗"],
)
def test_validate_alias_rejects_bad_formats(alias):
    with pytest.raises(ValueError):
        validate_alias(alias)


@pytest.mark.parametrize("alias", ["health", "stats", "shorten", "Health"])
def test_validate_alias_rejects_reserved_words(alias):
    with pytest.raises(ValueError):
        validate_alias(alias)
