"""Tenant host handling: base and regional shard hosts."""

import pytest
from pydantic import ValidationError

from swampsales.config import Settings

NETWORK = "acme"


def settings(host: str) -> Settings:
    return Settings(twingate_network=NETWORK, twingate_host=host)


@pytest.mark.parametrize(
    ("host", "jwks_url"),
    [
        ("twingate.com", "https://acme.twingate.com/api/v1/jwk/ec"),
        ("us1.twingate.com", "https://acme.us1.twingate.com/api/v1/jwk/ec"),
        (" EU1.Twingate.com ", "https://acme.eu1.twingate.com/api/v1/jwk/ec"),
    ],
)
def test_accepted_host_builds_jwks_url_and_twingate_issuer(host, jwks_url):
    cfg = settings(host)

    assert cfg.jwks_url == jwks_url
    assert cfg.issuer == "twingate"


@pytest.mark.parametrize(
    "host",
    [
        "evil.com",
        "twingate.com.evil.com",
        "eviltwingate.com",
        "a.b.twingate.com",
        "us1/x.twingate.com",
        ".twingate.com",
    ],
)
def test_host_outside_twingate_fails_startup(host):
    with pytest.raises(ValidationError, match="TWINGATE_HOST"):
        settings(host)
