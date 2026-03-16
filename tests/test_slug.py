from utils.slug import validate_slug


def test_valid_slugs():
    assert validate_slug("my-show") is None
    assert validate_slug("abc") is None
    assert validate_slug("my-great-series-2024") is None
    assert validate_slug("a1b") is None


def test_too_short():
    assert validate_slug("ab") is not None
    assert validate_slug("a") is not None


def test_uppercase():
    assert validate_slug("MY-SHOW") is not None
    assert validate_slug("My-Show") is not None


def test_invalid_characters():
    assert validate_slug("my show") is not None
    assert validate_slug("my_show") is not None
    assert validate_slug("my@show") is not None


def test_starts_or_ends_with_hyphen():
    assert validate_slug("-my-show") is not None
    assert validate_slug("my-show-") is not None


def test_empty():
    assert validate_slug("") is not None


def test_reserved_slugs():
    assert validate_slug("profile") is not None
    assert validate_slug("auth") is not None
    assert validate_slug("admin") is not None
    assert validate_slug("stream") is not None
    assert validate_slug("create") is not None
