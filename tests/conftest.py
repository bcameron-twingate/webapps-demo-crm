"""Shared fixtures: a local P-256 key, a JWKS without `alg`, token builder, app client."""

import copy
import json
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from jwt.algorithms import ECAlgorithm

from swampsales.config import Settings
from swampsales.main import create_app

NETWORK = "testnet"
RESOURCE_ID = "UmVzb3VyY2U6MTIzNDU="

KEY = ec.generate_private_key(ec.SECP256R1())
OTHER_KEY = ec.generate_private_key(ec.SECP256R1())


def public_jwk(key: ec.EllipticCurvePrivateKey, kid: str) -> dict[str, Any]:
    """JWK shaped like Twingate's: no `alg`, no `use`."""
    jwk = json.loads(ECAlgorithm.to_jwk(key.public_key()))
    jwk.pop("alg", None)
    jwk.pop("use", None)
    jwk["kid"] = kid
    return jwk


class JwksServer:
    """MockTransport serving a JWKS; counts requests."""

    def __init__(self, keys: list[dict[str, Any]]) -> None:
        self.keys = keys
        self.requests = 0
        self.transport = httpx.MockTransport(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests += 1
        return httpx.Response(
            200, json={"keys": self.keys}, headers={"Cache-Control": "public, max-age=18000"}
        )


def base_claims(
    user_id: str = "VXNlcjoxMDE=",
    email: str = "ada@example.com",
    first: str = "Ada",
    last: str = "Gator",
) -> dict[str, Any]:
    """Human-user GAT claims shaped like the live token."""
    now = int(time.time())
    return {
        "iss": "twingate",
        "aud": NETWORK,
        "sub": user_id,
        "jti": "j-1",
        "iat": now,
        "exp": now + 43_200,
        "rnw": now + 2_700,
        "typ": "GAT",
        "ver": "1",
        "zver": "0.1.0",
        "cpk": "x",
        "resource": {"id": RESOURCE_ID, "type": "WEB_APP", "address": "crm.example"},
        "user": {
            "id": user_id,
            "username": email,
            "email": email,
            "first_name": first,
            "last_name": last,
            "groups": ["WebApps"],
        },
        "device": {
            "id": "RGV2aWNlOjE=",
            "location": {"lat": 48.48, "lon": -123.37, "country": "CA", "city": "Victoria"},
        },
    }


def _merge(target: dict[str, Any], overrides: dict[str, Any]) -> None:
    for k, v in overrides.items():
        if v is None:
            target.pop(k, None)
        elif isinstance(v, dict) and isinstance(target.get(k), dict):
            _merge(target[k], v)
        else:
            target[k] = v


def make_token(
    overrides: dict[str, Any] | None = None,
    *,
    key: Any = KEY,
    kid: str = "k1",
    alg: str = "ES256",
    claims: dict[str, Any] | None = None,
) -> str:
    """Sign a GAT. Nested overrides merge; a None value deletes the claim."""
    payload = copy.deepcopy(claims or base_claims())
    _merge(payload, overrides or {})
    return jwt.encode(payload, key, algorithm=alg, headers={"typ": "GAT", "kid": kid})


def bearer(token: str) -> dict[str, str]:
    """Authorization header."""
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def jwks_server() -> JwksServer:
    return JwksServer([public_jwk(KEY, "k1")])


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        twingate_network=NETWORK,
        gat_expected_resource_id=RESOURCE_ID,
        bootstrap_admins="ada@example.com",
        database_path=tmp_path / "t.db",
        seed_company_count=5,
    )


@pytest.fixture
def make_client(settings: Settings, jwks_server: JwksServer) -> Iterator[Callable[..., TestClient]]:
    clients: list[TestClient] = []

    def build(**changes: Any) -> TestClient:
        s = settings.model_copy(update=changes)
        client = TestClient(create_app(s, jwks_transport=jwks_server.transport))
        client.__enter__()
        clients.append(client)
        return client

    yield build
    for c in clients:
        c.__exit__(None, None, None)


@pytest.fixture
def client(make_client: Callable[..., TestClient]) -> TestClient:
    return make_client()


HX = {"HX-Request": "true"}


def as_user(user_id: str, email: str, first: str = "Test", last: str = "User") -> dict[str, str]:
    """Headers for a request as the given human user."""
    return bearer(make_token(claims=base_claims(user_id, email, first, last)))


ADMIN = as_user("VXNlcjoxMDE=", "ada@example.com", "Ada", "Gator")
RITA = as_user("VXNlcjoxMDI=", "rita@example.com", "Rita", "Reed")
