"""Request middleware: security headers and logging, GAT auth, CSRF guard; role dependency."""

import hashlib
import time
from collections.abc import Awaitable, Callable
from urllib.parse import urlencode

import structlog
from fastapi import Depends, HTTPException, Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import PlainTextResponse, RedirectResponse, Response

from swampsales.auth.verify import verify_authorization
from swampsales.models import Role, User
from swampsales.web import utc_now_text

log = structlog.get_logger("swampsales.request")

CallNext = Callable[[Request], Awaitable[Response]]

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "frame-ancestors 'none'; form-action 'self'"
)


def is_public(path: str) -> bool:
    """Paths served without a token."""
    return path == "/healthz" or path.startswith("/static/")


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Outermost: adds security headers and writes one log line per request.

    Never logs request headers, the token or `Authorization`.
    """

    async def dispatch(self, request: Request, call_next: CallNext) -> Response:
        start = time.perf_counter()
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path != "/healthz":
            log.info(
                "request",
                method=request.method,
                path=request.url.path,
                status=response.status_code,
                user_id=getattr(request.state, "user_id", None),
                outcome=getattr(request.state, "outcome", "public"),
                failed_check=getattr(request.state, "failed_check", None),
                duration_ms=round((time.perf_counter() - start) * 1000, 1),
            )
        return response


class AuthMiddleware(BaseHTTPMiddleware):
    """Verifies the GAT on every non-public request; blocks on any failure."""

    async def dispatch(self, request: Request, call_next: CallNext) -> Response:
        if is_public(request.url.path):
            return await call_next(request)
        state = request.app.state
        outcome = await verify_authorization(
            request.headers.get("authorization"), state.settings, state.jwks
        )
        request.state.failed_check = outcome.failed_check
        if outcome.identity is None:
            request.state.outcome = "blocked"
            return render_block(request, outcome.checks, outcome.status_code)
        request.state.outcome = "allowed"
        request.state.identity = outcome.identity
        request.state.user_id = outcome.identity.user_id
        request.state.user = await state.db.run(
            state.repo.upsert_user, outcome.identity, state.settings.bootstrap_admin_emails
        )
        if needs_entry_page(request, outcome.identity.user_id):
            target = request.url.path + (f"?{request.url.query}" if request.url.query else "")
            return RedirectResponse(f"/?{urlencode({'next': target})}", status_code=303)
        return await call_next(request)


ENTRY_COOKIE = "swampsales_entered"
ENTRY_COOKIE_MAX_AGE = 30 * 60  # fixed: landing page returns 30 min after it was last shown


def set_entry_cookie(response: Response, request: Request, user_id: str) -> None:
    """Mark this browser as having seen the landing page as this user, for 30 minutes."""
    response.set_cookie(
        ENTRY_COOKIE,
        entry_marker(user_id),
        max_age=ENTRY_COOKIE_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=request.headers.get("x-forwarded-proto") == "https",
    )


def entry_marker(user_id: str) -> str:
    """Cookie value tying the landing page to one Twingate user. UX only, not auth."""
    return hashlib.sha256(user_id.encode()).hexdigest()[:16]


def needs_entry_page(request: Request, user_id: str) -> bool:
    """True for a browser page navigation by a user who hasn't seen the landing page yet.

    Only top-level navigations (`Sec-Fetch-Mode: navigate`) are redirected, so htmx calls and
    API-style requests are never bounced. Switching Twingate users changes the marker.
    """
    return (
        request.method == "GET"
        and request.url.path != "/"
        and request.headers.get("sec-fetch-mode") == "navigate"
        and request.cookies.get(ENTRY_COOKIE) != entry_marker(user_id)
    )


def safe_next(value: str | None) -> str:
    """A same-site path to continue to after the landing page; defaults to /companies."""
    if value and value.startswith("/") and not value.startswith(("//", "/\\")):
        return value
    return "/companies"


def render_block(request: Request, checks: list, status_code: int) -> Response:
    """The friendly block page, with a technical-details table of fixed strings."""
    headers = {"WWW-Authenticate": "Bearer"} if status_code == 401 else {}
    if request.headers.get("hx-request") == "true":
        headers["HX-Refresh"] = "true"
    return request.app.state.templates.TemplateResponse(
        request,
        "block.html",
        {"checks": checks, "status_code": status_code, "checked_at": utc_now_text()},
        status_code=status_code,
        headers=headers,
    )


class CsrfGuard(BaseHTTPMiddleware):
    """Rejects non-GET requests not sent by htmx from the same origin.

    The gateway attaches the token to every request from the user's machine, so it is
    ambient like a cookie.
    """

    async def dispatch(self, request: Request, call_next: CallNext) -> Response:
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            site = request.headers.get("sec-fetch-site")
            if request.headers.get("hx-request") != "true" or (site and site != "same-origin"):
                return PlainTextResponse("Cross-site request refused", status_code=403)
        return await call_next(request)


def require_role(minimum: Role) -> object:
    """FastAPI dependency: 403 unless the current user has at least `minimum`."""

    async def check(request: Request) -> User:
        user: User = request.state.user
        if not user.role.at_least(minimum):
            raise HTTPException(403, f"This action needs the {minimum.label} role.")
        return user

    return Depends(check)
