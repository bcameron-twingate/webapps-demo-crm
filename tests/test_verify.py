"""Verification pipeline: one failing case per check."""

import base64
import time

import jwt
import pytest
from conftest import KEY, NETWORK, OTHER_KEY, RESOURCE_ID, JwksServer, make_token, public_jwk

from swampsales.auth.jwks import JwksCache, ttl_from_cache_control
from swampsales.auth.verify import verify_authorization
from swampsales.config import Settings


@pytest.fixture
def cfg(tmp_path) -> Settings:
    return Settings(
        twingate_network=NETWORK,
        gat_expected_resource_id=RESOURCE_ID,
        database_path=tmp_path / "x.db",
    )


def cache(server: JwksServer, clock=time.monotonic) -> JwksCache:
    return JwksCache(
        "https://testnet.twingate.com/api/v1/jwk/ec", transport=server.transport, clock=clock
    )


async def run(token_header, cfg, server):
    return await verify_authorization(token_header, cfg, cache(server))


def statuses(outcome):
    return {c.id: c.status for c in outcome.checks}


async def test_valid_token_passes(cfg, jwks_server):
    out = await run(f"Bearer {make_token()}", cfg, jwks_server)
    assert out.status_code == 200
    assert out.identity is not None
    assert out.identity.email == "ada@example.com"
    assert out.identity.location.city == "Victoria"
    assert set(statuses(out).values()) == {"pass"}


@pytest.mark.parametrize(
    ("header", "check"),
    [
        (None, "present"),
        ("Basic abc", "present"),
        ("Bearer not-a-jwt", "decode"),
        ("Bearer " + "a" * 17_000, "size"),
    ],
)
async def test_early_failures(cfg, jwks_server, header, check):
    out = await run(header, cfg, jwks_server)
    assert out.failed_check == check
    assert out.status_code == 401
    assert jwks_server.requests == 0


async def test_hs256_rejected(cfg, jwks_server):
    token = jwt.encode(
        {"iss": "twingate", "aud": NETWORK}, "secret" * 8, algorithm="HS256", headers={"kid": "k1"}
    )
    out = await run(f"Bearer {token}", cfg, jwks_server)
    assert out.failed_check == "alg"


async def test_alg_none_rejected(cfg, jwks_server):
    header = base64.urlsafe_b64encode(b'{"alg":"none","kid":"k1"}').rstrip(b"=").decode()
    body = base64.urlsafe_b64encode(b'{"iss":"twingate"}').rstrip(b"=").decode()
    out = await run(f"Bearer {header}.{body}.", cfg, jwks_server)
    assert out.failed_check == "alg"


@pytest.mark.parametrize(
    ("override", "check"), [({"iss": "evil"}, "iss"), ({"aud": "other"}, "aud")]
)
async def test_precheck_failure_makes_no_jwks_fetch(cfg, jwks_server, override, check):
    out = await run(f"Bearer {make_token(override)}", cfg, jwks_server)
    assert out.failed_check == check
    assert jwks_server.requests == 0
    later = statuses(out)
    assert later["signature"] == "not_run"
    assert later["principal"] == "not_run"


async def test_unknown_kid(cfg, jwks_server):
    out = await run(f"Bearer {make_token(kid='nope')}", cfg, jwks_server)
    assert out.failed_check == "key"


async def test_forged_signature(cfg, jwks_server):
    out = await run(f"Bearer {make_token(key=OTHER_KEY)}", cfg, jwks_server)
    assert out.failed_check == "signature"


async def test_expired(cfg, jwks_server):
    now = int(time.time())
    out = await run(
        f"Bearer {make_token({'iat': now - 50_000, 'exp': now - 100})}", cfg, jwks_server
    )
    assert out.failed_check == "exp"
    assert statuses(out)["signature"] == "pass"


async def test_issued_in_future(cfg, jwks_server):
    now = int(time.time())
    out = await run(f"Bearer {make_token({'iat': now + 300})}", cfg, jwks_server)
    assert out.failed_check == "iat"


@pytest.mark.parametrize(
    ("override", "check", "code"),
    [
        ({"typ": "JWT"}, "typ", 401),
        ({"ver": "2"}, "ver", 401),
        ({"resource": {"type": "SSH"}}, "resource_type", 401),
        ({"resource": {"id": "UmVzb3VyY2U6OTk5"}}, "resource_id", 403),
        ({"user": {"id": None}}, "claims", 401),
    ],
)
async def test_payload_checks(cfg, jwks_server, override, check, code):
    out = await run(f"Bearer {make_token(override)}", cfg, jwks_server)
    assert out.failed_check == check
    assert out.status_code == code


async def test_resource_id_skipped_when_unset(cfg, jwks_server):
    cfg = cfg.model_copy(update={"gat_expected_resource_id": None})
    out = await run(f"Bearer {make_token({'resource': {'id': 'anything'}})}", cfg, jwks_server)
    assert out.identity is not None
    assert statuses(out)["resource_id"] == "skip"


async def test_service_account_blocked(cfg, jwks_server):
    sa_id = base64.b64encode(b"ServiceAccountKey:42").decode()
    token = make_token(
        {"sub": sa_id, "user": {"id": sa_id, "email": None, "first_name": None, "last_name": None}}
    )
    out = await run(f"Bearer {token}", cfg, jwks_server)
    assert out.failed_check == "principal"
    assert out.status_code == 403


async def test_unknown_kid_refetch_cooldown():
    now = [1000.0]
    server = JwksServer([public_jwk(KEY, "k1")])
    c = cache(server, clock=lambda: now[0])
    assert (await c.get("k1"))[0] is not None
    assert server.requests == 1
    assert (await c.get("k2"))[0] is None
    assert server.requests == 2
    assert (await c.get("k2"))[1].endswith("cooling down)")
    assert server.requests == 2
    now[0] += 61
    server.keys.append(public_jwk(OTHER_KEY, "k2"))
    key, detail = await c.get("k2")
    assert key is not None and detail == "found after refetch"
    assert server.requests == 3


def test_ttl_parsing():
    assert ttl_from_cache_control("public, max-age=18000") == 18000
    assert ttl_from_cache_control("max-age=5") == 60
    assert ttl_from_cache_control("no-store") == 300
    assert ttl_from_cache_control(None) == 300
