"""Entry, profile and health routes."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.responses import Response

from swampsales.auth.middleware import safe_next, set_entry_cookie
from swampsales.web import render

router = APIRouter()


@router.get("/healthz", include_in_schema=False)
async def healthz(request: Request) -> JSONResponse:
    """Liveness. A JWKS failure is reported but never fails the check."""
    jwks = request.app.state.jwks
    return JSONResponse(
        {
            "status": "ok",
            "jwks": {
                "ok": jwks.last_ok,
                "keys": jwks.key_count,
                "fetched_at": jwks.fetched_at.isoformat() if jwks.fetched_at else None,
            },
        }
    )


@router.get("/")
async def entry(request: Request, next: str | None = None) -> Response:
    """Branded entry page: who Twingate says you are. Marks this user as having seen it."""
    response = render(request, "entry.html", {"next_url": safe_next(next)})
    set_entry_cookie(response, request, request.state.identity.user_id)
    return response


@router.get("/profile")
async def profile(request: Request) -> Response:
    """Read-only profile from the token and the DB."""
    return render(request, "profile.html")
