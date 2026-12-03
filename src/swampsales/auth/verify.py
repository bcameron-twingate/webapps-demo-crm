"""GAT verification pipeline: one result per check, first failure stops the run."""

import base64
import binascii
from dataclasses import dataclass
from typing import Any, Literal

import jwt

from swampsales.auth.jwks import JwksCache
from swampsales.config import Settings
from swampsales.models import Identity, Location

MAX_TOKEN_BYTES = 16 * 1024

Status = Literal["pass", "fail", "skip", "not_run"]

CHECKS: dict[str, str] = {
    "present": "Token present",
    "size": "Token size",
    "decode": "Decodes",
    "alg": "Algorithm is ES256",
    "kid": "Key id present",
    "iss": "Issuer",
    "aud": "Audience",
    "key": "Signing key found",
    "signature": "Signature",
    "exp": "Not expired",
    "iat": "Issued-at",
    "typ": "Payload typ",
    "ver": "Payload ver",
    "resource_type": "Resource type",
    "resource_id": "Resource id",
    "claims": "User claims",
    "principal": "Human user",
}


@dataclass(frozen=True)
class CheckResult:
    """One check outcome. `detail` is always a fixed string from this module."""

    id: str
    label: str
    status: Status
    detail: str


@dataclass(frozen=True)
class VerifyOutcome:
    """Result of verifying one request."""

    identity: Identity | None
    checks: list[CheckResult]
    status_code: int

    @property
    def failed_check(self) -> str | None:
        """Id of the failing check, if any."""
        return next((c.id for c in self.checks if c.status == "fail"), None)


class _Fail(Exception):
    def __init__(self, check_id: str, detail: str, status_code: int = 401) -> None:
        self.check_id, self.detail, self.status_code = check_id, detail, status_code


def is_service_account_id(user_id: str) -> bool:
    """True when a Twingate global id decodes to a ServiceAccountKey."""
    try:
        decoded = base64.b64decode(user_id + "=" * (-len(user_id) % 4), validate=False)
    except (binascii.Error, ValueError):
        return False
    return decoded.startswith(b"ServiceAccountKey:")


def _str(value: Any) -> str:
    return value if isinstance(value, str) else ""


async def verify_authorization(
    authorization: str | None, settings: Settings, jwks: JwksCache
) -> VerifyOutcome:
    """Run every check against an `Authorization` header value."""
    done: list[CheckResult] = []

    def ok(check_id: str, detail: str, status: Status = "pass") -> None:
        done.append(CheckResult(check_id, CHECKS[check_id], status, detail))

    try:
        if not authorization:
            raise _Fail("present", "no Authorization header")
        scheme, _, token = authorization.partition(" ")
        token = token.strip()
        if scheme.lower() != "bearer" or not token:
            raise _Fail("present", "Authorization is not a Bearer token")
        ok("present", "bearer token found")

        if len(token.encode()) > MAX_TOKEN_BYTES:
            raise _Fail("size", "token larger than 16 KiB")
        ok("size", "within 16 KiB")

        try:
            header = jwt.get_unverified_header(token)
            unverified = jwt.decode(token, options={"verify_signature": False})
        except jwt.PyJWTError:
            raise _Fail("decode", "not a decodable JWT") from None
        ok("decode", "decoded")

        # Never read jku, x5u, jwk or x5c: the key source is configuration only.
        if header.get("alg") != "ES256":
            raise _Fail("alg", "algorithm is not ES256")
        ok("alg", "ES256")

        kid = header.get("kid")
        if not isinstance(kid, str) or not kid:
            raise _Fail("kid", "kid missing")
        ok("kid", "kid present")

        # Pre-checks: junk tokens must not drive JWKS traffic.
        if unverified.get("iss") != settings.issuer:
            raise _Fail("iss", "issuer does not match this tenant")
        ok("iss", "matches expected issuer")
        aud = unverified.get("aud")
        auds = [aud] if isinstance(aud, str) else aud if isinstance(aud, list) else []
        if settings.twingate_network not in auds:
            raise _Fail("aud", "audience is not this network")
        ok("aud", "matches network")

        key, key_detail = await jwks.get(kid)
        if key is None:
            raise _Fail("key", key_detail)
        ok("key", key_detail)

        try:
            claims = jwt.decode(
                token,
                key,
                algorithms=["ES256"],
                issuer=settings.issuer,
                audience=settings.twingate_network,
                leeway=30,
                options={"require": ["exp", "iat", "iss", "aud"]},
            )
        except jwt.ExpiredSignatureError:
            ok("signature", "valid ES256 signature")
            raise _Fail("exp", "token has expired") from None
        except jwt.ImmatureSignatureError:
            ok("signature", "valid ES256 signature")
            ok("exp", "not expired")
            raise _Fail("iat", "token issued in the future") from None
        except jwt.MissingRequiredClaimError:
            raise _Fail("signature", "required claim missing") from None
        except jwt.InvalidSignatureError:
            raise _Fail("signature", "signature does not verify") from None
        except jwt.PyJWTError:
            raise _Fail("signature", "token rejected by verifier") from None
        ok("signature", "valid ES256 signature")
        ok("exp", "not expired")
        ok("iat", "issued in the past")

        if claims.get("typ") != "GAT":
            raise _Fail("typ", "payload typ is not GAT")
        ok("typ", "GAT")
        if claims.get("ver") != "1":
            raise _Fail("ver", "payload ver is not 1")
        ok("ver", "1")

        resource = claims.get("resource") if isinstance(claims.get("resource"), dict) else {}
        if resource.get("type") != "WEB_APP":
            raise _Fail("resource_type", "resource type is not WEB_APP")
        ok("resource_type", "WEB_APP")

        expected = settings.gat_expected_resource_id
        if expected is None:
            ok("resource_id", "not configured: tokens for sibling apps would pass", "skip")
        elif resource.get("id") != expected:
            raise _Fail("resource_id", "token was issued for a different resource", 403)
        else:
            ok("resource_id", "matches this app's resource id")

        user = claims.get("user") if isinstance(claims.get("user"), dict) else {}
        user_id = _str(user.get("id"))
        if not user_id:
            raise _Fail("claims", "user id claim missing")
        ok("claims", "user claims present")

        email = _str(user.get("email"))
        if is_service_account_id(user_id) or not email:
            raise _Fail("principal", "service accounts are not allowed", 403)
        ok("principal", "human user")

        device = claims.get("device") if isinstance(claims.get("device"), dict) else {}
        groups = user.get("groups") if isinstance(user.get("groups"), list) else []
        identity = Identity(
            user_id=user_id,
            email=email,
            first_name=_str(user.get("first_name")),
            last_name=_str(user.get("last_name")),
            groups=tuple(g for g in groups if isinstance(g, str)),
            device_id=_str(device.get("id")) or None,
            location=Location.from_claim(device.get("location")),
            resource_id=_str(resource.get("id")),
            resource_address=_str(resource.get("address")),
            iat=int(claims["iat"]),
            exp=int(claims["exp"]),
        )
        return VerifyOutcome(identity, done, 200)
    except _Fail as failure:
        done.append(CheckResult(failure.check_id, CHECKS[failure.check_id], "fail", failure.detail))
        seen = {c.id for c in done}
        done.extend(
            CheckResult(cid, label, "not_run", "")
            for cid, label in CHECKS.items()
            if cid not in seen
        )
        return VerifyOutcome(None, done, failure.status_code)
