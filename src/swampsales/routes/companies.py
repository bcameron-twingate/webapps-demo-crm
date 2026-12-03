"""Company list, detail and CRUD."""

import math

from fastapi import APIRouter, HTTPException, Request
from starlette.responses import Response

from swampsales import repo
from swampsales.auth.middleware import require_role
from swampsales.models import Role, User, parse_company_form
from swampsales.web import render

router = APIRouter()

PER_PAGE = 25
CLOSE_DIALOG = "swampsales:close-dialog"


def _is_htmx(request: Request) -> bool:
    return request.headers.get("hx-request") == "true"


async def _load(request: Request, company_id: int) -> dict:
    company = await request.app.state.db.run(repo.get_company, company_id)
    if company is None:
        raise HTTPException(404, "That company doesn't exist (it may have been deleted).")
    return company


def _form_error(request: Request, form: dict, errors: dict, company_id: int | None) -> Response:
    return render(
        request,
        "companies/_form.html",
        {"form": form, "errors": errors, "company_id": company_id},
        status_code=422,
        headers={"HX-Retarget": "#company-form", "HX-Reswap": "outerHTML"},
    )


@router.get("/companies")
async def list_companies(request: Request, page: int = 1) -> Response:
    """Paginated list. htmx requests get the table fragment only."""
    companies, total = await request.app.state.db.run(repo.list_companies, max(page, 1), PER_PAGE)
    pages = max(1, math.ceil(total / PER_PAGE))
    ctx = {"companies": companies, "total": total, "page": min(max(page, 1), pages), "pages": pages}
    if _is_htmx(request) and request.headers.get("hx-target") == "company-table":
        return render(request, "companies/_table.html", ctx)
    return render(request, "companies/list.html", ctx)


@router.post("/companies", status_code=201)
async def create_company(request: Request, user: User = require_role(Role.editor)) -> Response:
    """Create from the add dialog; returns the new table row."""
    form = dict(await request.form())
    data, errors = parse_company_form(form)
    if data is None:
        return _form_error(request, form, errors, None)
    company = await request.app.state.db.run(repo.create_company, data, user.email)
    return render(
        request,
        "companies/_row.html",
        {"c": company, "new": True},
        status_code=201,
        headers={"HX-Trigger": CLOSE_DIALOG},
    )


@router.get("/companies/{company_id}")
async def company_detail(request: Request, company_id: int) -> Response:
    """Detail page."""
    return render(request, "companies/detail.html", {"c": await _load(request, company_id)})


@router.get("/companies/{company_id}/edit")
async def edit_form(
    request: Request, company_id: int, user: User = require_role(Role.editor)
) -> Response:
    """Prefilled form for the edit dialog."""
    company = await _load(request, company_id)
    return render(
        request, "companies/_form.html", {"form": company, "errors": {}, "company_id": company_id}
    )


@router.put("/companies/{company_id}")
async def update_company(
    request: Request, company_id: int, user: User = require_role(Role.editor)
) -> Response:
    """Save the edit dialog; returns the detail fragment."""
    await _load(request, company_id)
    form = dict(await request.form())
    data, errors = parse_company_form(form)
    if data is None:
        return _form_error(request, form, errors, company_id)
    company = await request.app.state.db.run(repo.update_company, company_id, data, user.email)
    return render(
        request, "companies/_detail.html", {"c": company}, headers={"HX-Trigger": CLOSE_DIALOG}
    )


@router.delete("/companies/{company_id}")
async def delete_company(
    request: Request, company_id: int, user: User = require_role(Role.editor)
) -> Response:
    """Delete, then send the browser back to the list."""
    await _load(request, company_id)
    await request.app.state.db.run(repo.delete_company, company_id)
    return Response(status_code=200, headers={"HX-Redirect": "/companies"})
