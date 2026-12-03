"""User preferences."""

from fastapi import APIRouter, Form, HTTPException, Request
from starlette.responses import Response

from swampsales import repo

router = APIRouter()


@router.post("/prefs/theme")
async def set_theme(request: Request, theme: str = Form(...)) -> Response:
    """Save light/dark on the user's row."""
    if theme not in ("light", "dark"):
        raise HTTPException(422, "Theme must be light or dark.")
    await request.app.state.db.run(repo.set_theme, request.state.user.tg_user_id, theme)
    return Response(status_code=204)
