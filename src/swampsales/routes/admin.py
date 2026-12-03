"""Admin: user roles and demo reset."""

import math

from fastapi import APIRouter, Form, HTTPException, Request
from starlette.responses import Response

from swampsales import repo
from swampsales.auth.middleware import require_role
from swampsales.models import Role, User
from swampsales.seed import generate_companies
from swampsales.web import flash_trigger, render

router = APIRouter(prefix="/admin")

PER_PAGE = 50


@router.get("")
async def admin_index(
    request: Request, page: int = 1, user: User = require_role(Role.admin)
) -> Response:
    """Users table."""
    users, total = await request.app.state.db.run(repo.list_users, max(page, 1), PER_PAGE)
    pages = max(1, math.ceil(total / PER_PAGE))
    return render(
        request,
        "admin/index.html",
        {"users": users, "total": total, "page": min(max(page, 1), pages), "pages": pages},
    )


@router.post("/role")
async def change_role(
    request: Request,
    tg_user_id: str = Form(...),
    role: str = Form(...),
    user: User = require_role(Role.admin),
) -> Response:
    """Change one user's role; returns the updated row plus a flash."""
    try:
        new_role = Role(role)
    except ValueError:
        raise HTTPException(422, "Unknown role.") from None
    db = request.app.state.db
    try:
        target = await db.run(repo.set_role, tg_user_id, new_role)
    except repo.LastAdminError:
        target = await db.run(repo.get_user, tg_user_id)
        return render(
            request,
            "admin/_user_row.html",
            {"u": target},
            status_code=409,
            headers=flash_trigger("At least one admin is required.", "error"),
        )
    if target is None:
        raise HTTPException(404, "That user doesn't exist.")
    return render(
        request,
        "admin/_user_row.html",
        {"u": target},
        headers=flash_trigger(f"{target.display_name} is now {new_role.label}."),
    )


@router.post("/reset-demo")
async def reset_demo(request: Request, user: User = require_role(Role.admin)) -> Response:
    """Delete and re-seed companies. Users are kept."""
    count = request.app.state.settings.seed_company_count
    await request.app.state.db.run(repo.replace_companies, generate_companies(count))
    return render(
        request,
        "_flash.html",
        {"message": f"Demo data reset: {count} companies re-seeded.", "kind": "ok"},
    )
