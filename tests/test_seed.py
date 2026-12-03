"""Seed generator."""

from datetime import UTC, datetime

from swampsales.seed import generate_companies

NOW = datetime(2026, 10, 1, tzinfo=UTC)


def test_deterministic():
    assert generate_companies(40, now=NOW) == generate_companies(40, now=NOW)
    assert generate_companies(40, seed=1, now=NOW) != generate_companies(40, now=NOW)


def test_shape():
    rows = generate_companies(40, now=NOW)
    assert len(rows) == 40
    assert len({c.name for c, _, _ in rows}) == 40
    for c, created, updated in rows:
        assert c.website.endswith(".example")
        assert c.contact_email.endswith(".example")
        assert created <= updated <= NOW.isoformat()
