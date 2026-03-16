"""Slug validation for series URLs."""

import re

SLUG_PATTERN = re.compile(r'^[a-z0-9][a-z0-9-]{1,48}[a-z0-9]$')

RESERVED_SLUGS = frozenset({
    'auth', 'profile', 'explore', 'create', 'admin', 'api',
    'health', 'series', 'episode', 'episodes', 'settings',
    'stripe', 'checkout', 'videos', 'search', 'app', 'stream',
})


def validate_slug(slug: str) -> str | None:
    """Validate a slug. Returns error message or None if valid."""
    if not slug:
        return "Slug is required"
    if slug != slug.lower():
        return "Slug must be lowercase"
    if not SLUG_PATTERN.match(slug):
        return (
            "Slug must be 3-50 characters, start and end with a letter or number, "
            "and contain only lowercase letters, numbers, and hyphens"
        )
    if slug in RESERVED_SLUGS:
        return f"'{slug}' is a reserved word and cannot be used as a slug"
    return None
