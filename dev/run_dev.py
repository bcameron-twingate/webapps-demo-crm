"""Local dev server with fake Twingate tokens.

Lives outside the package and is never copied into the image. It signs GATs with an in-memory
key, serves a matching JWKS through the `jwks_transport` seam, and injects
`Authorization: Bearer <token>` for the persona chosen at http://127.0.0.1:8000/__dev/.
"""

import base64
import html
import json
import os
import time
import uuid
from http.cookies import SimpleCookie
from typing import Any

import httpx
import jwt
import uvicorn
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm
from starlette.responses import HTMLResponse, RedirectResponse

NETWORK = "devnet"
RESOURCE_ID = base64.b64encode(b"Resource:dev-swampsales").decode()

os.environ.setdefault("TWINGATE_NETWORK", NETWORK)
os.environ.setdefault("DATABASE_PATH", "./.dev/swampsales.db")
os.environ.setdefault("BOOTSTRAP_ADMINS", "ada@swampsales.example")
os.environ.setdefault("GAT_EXPECTED_RESOURCE_ID", RESOURCE_ID)
os.environ.setdefault("LOG_LEVEL", "info")

from swampsales.main import create_app  # noqa: E402  (env must be set first)

KEY = ec.generate_private_key(ec.SECP256R1())
JWK = json.loads(ECAlgorithm.to_jwk(KEY.public_key()))
JWK.pop("alg", None)
JWK.pop("use", None)
JWK["kid"] = "dev-key-1"

TRANSPORT = httpx.MockTransport(
    lambda request: httpx.Response(
        200, json={"keys": [JWK]}, headers={"Cache-Control": "public, max-age=18000"}
    )
)

PEOPLE: dict[str, dict[str, Any]] = {
    "ada": {
        "first": "Ada",
        "last": "Gator",
        "groups": ["WebApps", "Sales Leads"],
        "loc": {"lat": 29.95, "lon": -90.07, "country": "US", "city": "New Orleans"},
        "note": "BOOTSTRAP_ADMINS: starts as Admin",
    },
    "eddie": {
        "first": "Eddie",
        "last": "Bayou",
        "groups": ["WebApps", "Sales"],
        "loc": {"lat": 49.28, "lon": -123.12, "country": "CA", "city": "Vancouver"},
        "note": "starts Read only; promote to Editor from Admin",
    },
    "rita": {
        "first": "Rita",
        "last": "Reed",
        "groups": ["WebApps"],
        "loc": {"lat": 51.51, "lon": -0.13, "country": "GB", "city": "London"},
        "note": "Read only",
    },
}
SPECIAL = {
    "service-account": "service account token (blocked, 403)",
    "other-resource": "valid token for a different web app (403)",
    "expired": "expired token (401)",
    "none": "no token at all, as if Twingate were off (401)",
}


def _claims(name: str) -> dict[str, Any]:
    now = int(time.time())
    p = PEOPLE.get(name, PEOPLE["rita"])
    user_id = base64.b64encode(f"User:dev-{name}".encode()).decode()
    email = f"{name}@swampsales.example"
    return {
        "iss": "twingate",
        "aud": NETWORK,
        "sub": user_id,
        "jti": str(uuid.uuid4()),
        "iat": now,
        "exp": now + 43_200,
        "rnw": now + 2_760,
        "typ": "GAT",
        "ver": "1",
        "zver": "dev",
        "cpk": "dev",
        "resource": {"id": RESOURCE_ID, "type": "WEB_APP", "address": "swampsales.localhost"},
        "user": {
            "id": user_id,
            "username": email,
            "email": email,
            "first_name": p["first"],
            "last_name": p["last"],
            "groups": p["groups"],
        },
        "device": {
            "id": base64.b64encode(f"Device:dev-{name}".encode()).decode(),
            "location": p["loc"],
        },
    }


def token_for(persona: str) -> str | None:
    """A signed GAT for the persona, or None for `none`."""
    if persona == "none":
        return None
    claims = _claims(persona)
    if persona == "service-account":
        sa = base64.b64encode(b"ServiceAccountKey:dev-agent").decode()
        claims["sub"] = sa
        claims["user"] = {"id": sa, "username": sa, "groups": ["crm-agent", sa]}
        claims.pop("device")
    elif persona == "other-resource":
        claims["resource"]["id"] = base64.b64encode(b"Resource:some-other-app").decode()
    elif persona == "expired":
        claims["iat"] -= 50_000
        claims["exp"] = int(time.time()) - 60
    return jwt.encode(claims, KEY, algorithm="ES256", headers={"typ": "GAT", "kid": "dev-key-1"})


def picker(current: str) -> HTMLResponse:
    rows = []
    for name, info in [*((n, p["note"]) for n, p in PEOPLE.items()), *SPECIAL.items()]:
        mark = " (current)" if name == current else ""
        rows.append(
            f'<li><a href="/__dev/as/{name}">{html.escape(name)}</a>{mark}'
            f" — {html.escape(info)}</li>"
        )
    body = (
        "<!doctype html><title>SwampSales dev personas</title>"
        "<body style='font:16px system-ui;max-width:640px;margin:3rem auto'>"
        "<h1>Dev personas</h1><p>Pick who the fake gateway says you are.</p>"
        f"<ul>{''.join(rows)}</ul><p><a href='/'>Open the app</a></p></body>"
    )
    return HTMLResponse(body)


class DevAuth:
    """ASGI wrapper that plays the gateway: injects a token for the chosen persona."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] == "http":
            headers = dict(scope["headers"])
            cookie = SimpleCookie(headers.get(b"cookie", b"").decode())
            persona = cookie["dev_persona"].value if "dev_persona" in cookie else "ada"
            path = scope["path"]
            if path.rstrip("/") == "/__dev":
                await picker(persona)(scope, receive, send)
                return
            if path.startswith("/__dev/as/"):
                chosen = path.removeprefix("/__dev/as/")
                response = RedirectResponse("/", status_code=303)
                if chosen in PEOPLE or chosen in SPECIAL:
                    response.set_cookie("dev_persona", chosen, httponly=True, samesite="strict")
                await response(scope, receive, send)
                return
            token = token_for(persona)
            new_headers = [(k, v) for k, v in scope["headers"] if k != b"authorization"]
            if token:
                new_headers.append((b"authorization", f"Bearer {token}".encode()))
            scope = {**scope, "headers": new_headers}
        await self.app(scope, receive, send)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    print(f"SwampSales dev: http://127.0.0.1:{port}/__dev/ to pick a persona")
    uvicorn.run(
        DevAuth(create_app(jwks_transport=TRANSPORT)), host="127.0.0.1", port=port, access_log=False
    )
