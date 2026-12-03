"""JWKS cache for the Twingate GAT signing keys."""

import asyncio
import json
import re
import time
from collections.abc import Callable
from datetime import UTC, datetime

import httpx
import jwt
import structlog

log = structlog.get_logger(__name__)

MAX_JWKS_BYTES = 64 * 1024
DEFAULT_TTL = 300.0
MIN_TTL, MAX_TTL = 60.0, 86_400.0
UNKNOWN_KID_COOLDOWN = 60.0

_MAX_AGE_RE = re.compile(r"max-age=(\d+)")


def ttl_from_cache_control(value: str | None) -> float:
    """TTL from Cache-Control max-age, clamped; 300 s when absent or no-store."""
    if not value or "no-store" in value:
        return DEFAULT_TTL
    match = _MAX_AGE_RE.search(value)
    if not match:
        return DEFAULT_TTL
    return min(max(float(match.group(1)), MIN_TTL), MAX_TTL)


class JwksCache:
    """Fetches and caches the tenant JWKS, keyed by `kid`.

    The URL comes from configuration only. Unknown `kid`s trigger at most one refetch per
    cooldown window. A failed refresh keeps serving the previous keys.
    """

    def __init__(
        self,
        url: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
        cooldown: float = UNKNOWN_KID_COOLDOWN,
    ) -> None:
        self._url = url
        self._client = httpx.AsyncClient(timeout=5.0, follow_redirects=False, transport=transport)
        self._clock = clock
        self._cooldown = cooldown
        self._keys: dict[str, jwt.PyJWK] = {}
        self._expires_at = 0.0
        self._last_unknown_refetch: float | None = None
        self._lock = asyncio.Lock()
        self.fetch_count = 0
        self.fetched_at: datetime | None = None
        self.last_ok = False

    @property
    def key_count(self) -> int:
        """Number of usable keys."""
        return len(self._keys)

    async def aclose(self) -> None:
        """Close the HTTP client."""
        await self._client.aclose()

    async def refresh(self) -> bool:
        """Fetch the JWKS now. Returns True on success."""
        async with self._lock:
            return await self._fetch()

    async def _fetch(self) -> bool:
        self.fetch_count += 1
        try:
            async with self._client.stream("GET", self._url) as resp:
                if resp.status_code != 200:
                    raise ValueError(f"HTTP {resp.status_code}")
                body = b""
                async for chunk in resp.aiter_bytes():
                    body += chunk
                    if len(body) > MAX_JWKS_BYTES:
                        raise ValueError("JWKS response too large")
                cache_control = resp.headers.get("cache-control")
            data = json.loads(body)
            raw_keys = data["keys"]
            if not isinstance(raw_keys, list):
                raise ValueError("keys is not a list")
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            self.last_ok = False
            log.warning("jwks_fetch_failed", error=type(exc).__name__, kept_keys=len(self._keys))
            return False

        keys: dict[str, jwt.PyJWK] = {}
        for raw in raw_keys:
            kid = raw.get("kid") if isinstance(raw, dict) else None
            try:
                if not isinstance(kid, str) or not kid:
                    raise ValueError("missing kid")
                keys[kid] = jwt.PyJWK(raw, algorithm="ES256")
            except (jwt.PyJWTError, ValueError, TypeError):
                log.warning("jwks_key_skipped", kid=kid if isinstance(kid, str) else None)
        self._keys = keys
        self._expires_at = self._clock() + ttl_from_cache_control(cache_control)
        self.fetched_at = datetime.now(UTC)
        self.last_ok = True
        return True

    async def get(self, kid: str) -> tuple[jwt.PyJWK | None, str]:
        """Return the key for `kid` and a fixed, non-sensitive detail string."""
        async with self._lock:
            fetched = False
            if not self._keys or self._clock() >= self._expires_at:
                await self._fetch()
                fetched = True
            if kid in self._keys:
                return self._keys[kid], "found after fetch" if fetched else "found in cache"
            if fetched:
                return None, "kid not in JWKS" if self.last_ok else "JWKS fetch failed"
            now = self._clock()
            last = self._last_unknown_refetch
            if last is not None and now - last < self._cooldown:
                return None, "kid not in JWKS (refetch cooling down)"
            self._last_unknown_refetch = now
            ok = await self._fetch()
            if kid in self._keys:
                return self._keys[kid], "found after refetch"
            return None, "kid not in JWKS" if ok else "JWKS fetch failed"
