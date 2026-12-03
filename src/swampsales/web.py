"""Templates, Jinja filters and the render helper."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import Request
from fastapi.templating import Jinja2Templates
from starlette.responses import Response

from swampsales.config import Settings
from swampsales.models import DEAL_STAGES, INDUSTRIES, Role

PACKAGE_DIR = Path(__file__).parent


def utc_now_text() -> str:
    """Current time as `YYYY-MM-DD HH:MM:SS UTC`."""
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")


def _to_dt(value: str | int | float | None) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, int | float):
        return datetime.fromtimestamp(value, UTC)
    return datetime.fromisoformat(value)


def fmt_utc(value: str | int | float | None) -> str:
    """ISO string or epoch seconds as a UTC timestamp."""
    dt = _to_dt(value)
    return dt.strftime("%Y-%m-%d %H:%M UTC") if dt else "—"


def fmt_date(value: str | None) -> str:
    """ISO string as a date."""
    dt = _to_dt(value)
    return dt.strftime("%b %d, %Y") if dt else "—"


def fmt_relative(value: str | int | float | None) -> str:
    """Human relative time: `in 3h 2m` or `5m ago`."""
    dt = _to_dt(value)
    if dt is None:
        return "—"
    seconds = int((dt - datetime.now(UTC)).total_seconds())
    future, s = seconds > 0, abs(seconds)
    if s < 60:
        text = f"{s}s"
    elif s < 3600:
        text = f"{s // 60}m"
    elif s < 86_400:
        text = f"{s // 3600}h {s % 3600 // 60}m"
    else:
        text = f"{s // 86_400}d"
    return f"in {text}" if future else f"{text} ago"


def fmt_money(value: int | None) -> str:
    """Whole USD with compact suffixes."""
    v = int(value or 0)
    if v >= 1_000_000_000:
        return f"${v / 1_000_000_000:.1f}B"
    if v >= 1_000_000:
        return f"${v / 1_000_000:.1f}M"
    if v >= 10_000:
        return f"${v / 1000:.0f}K"
    return f"${v:,}"


def make_templates(settings: Settings) -> Jinja2Templates:
    """Jinja environment with app globals and filters. Templates are `.html` (autoescaped)."""
    templates = Jinja2Templates(directory=str(PACKAGE_DIR / "templates"))
    templates.env.globals.update(
        app_name=settings.app_name,
        app_tagline=settings.app_tagline,
        Role=Role,
        DEAL_STAGES=DEAL_STAGES,
        INDUSTRIES=INDUSTRIES,
    )
    templates.env.filters.update(utc=fmt_utc, date=fmt_date, relative=fmt_relative, money=fmt_money)
    return templates


def render(
    request: Request,
    name: str,
    context: dict[str, Any] | None = None,
    *,
    status_code: int = 200,
    headers: dict[str, str] | None = None,
) -> Response:
    """Render a template with the current user and identity in context."""
    ctx: dict[str, Any] = {
        "user": getattr(request.state, "user", None),
        "identity": getattr(request.state, "identity", None),
    }
    ctx.update(context or {})
    return request.app.state.templates.TemplateResponse(
        request, name, ctx, status_code=status_code, headers=headers
    )


def flash_trigger(message: str, kind: str = "ok") -> dict[str, str]:
    """HX-Trigger header that makes app.js show a flash message."""
    return {"HX-Trigger": json.dumps({"swampsales:flash": {"message": message, "kind": kind}})}
