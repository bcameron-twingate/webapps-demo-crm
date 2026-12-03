"""App factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import structlog
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from starlette.responses import Response

from swampsales import repo
from swampsales.auth.jwks import JwksCache
from swampsales.auth.middleware import AuthMiddleware, CsrfGuard, SecurityHeadersMiddleware
from swampsales.config import Settings
from swampsales.db import Database
from swampsales.logging import configure_logging
from swampsales.routes import admin, companies, pages, prefs
from swampsales.seed import generate_companies
from swampsales.web import PACKAGE_DIR, make_templates, render

log = structlog.get_logger(__name__)


def create_app(
    settings: Settings | None = None, *, jwks_transport: httpx.AsyncBaseTransport | None = None
) -> FastAPI:
    """Build the app. `jwks_transport` is the only seam for tests and the dev runner."""
    settings = settings or Settings()  # type: ignore[call-arg]
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        db: Database = app.state.db
        db.init()
        if db.call(repo.count_companies) == 0:
            db.call(repo.replace_companies, generate_companies(settings.seed_company_count))
        if settings.gat_expected_resource_id is None:
            log.warning(
                "resource_id_check_disabled",
                detail="GAT_EXPECTED_RESOURCE_ID unset; sibling-app tokens would pass",
            )
        await app.state.jwks.refresh()
        yield
        await app.state.jwks.aclose()

    app = FastAPI(
        title=settings.app_name, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None
    )
    app.state.settings = settings
    app.state.jwks = JwksCache(settings.jwks_url, transport=jwks_transport)
    app.state.db = Database(settings.database_path)
    app.state.repo = repo
    app.state.templates = make_templates(settings)

    app.add_middleware(CsrfGuard)
    app.add_middleware(AuthMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)

    app.mount("/static", StaticFiles(directory=PACKAGE_DIR / "static"), name="static")
    for module in (pages, companies, admin, prefs):
        app.include_router(module.router)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> Response:
        message = exc.detail if isinstance(exc.detail, str) else "Request failed."
        if request.headers.get("hx-request") == "true":
            return render(
                request,
                "_flash.html",
                {"message": message, "kind": "error"},
                status_code=exc.status_code,
                headers={"HX-Retarget": "#flash", "HX-Reswap": "innerHTML"},
            )
        return render(
            request,
            "error.html",
            {"message": message, "status": exc.status_code},
            status_code=exc.status_code,
        )

    return app
