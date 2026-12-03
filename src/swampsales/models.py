"""Domain types: roles, the verified identity, users and companies."""

import json
import re
import sqlite3
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ValidationError, field_validator


class Role(StrEnum):
    """User roles, lowest to highest."""

    read_only = "read_only"
    editor = "editor"
    admin = "admin"

    @property
    def rank(self) -> int:
        """Ordering used by `at_least`."""
        return list(Role).index(self)

    @property
    def label(self) -> str:
        """Human-readable name."""
        return {"read_only": "Read only", "editor": "Editor", "admin": "Admin"}[self.value]

    def at_least(self, other: "Role") -> bool:
        """True when this role includes `other`'s permissions."""
        return self.rank >= other.rank


@dataclass(frozen=True)
class Location:
    """Device location from the GAT; every field optional."""

    lat: float | None = None
    lon: float | None = None
    country: str | None = None
    city: str | None = None

    @classmethod
    def from_claim(cls, value: Any) -> "Location | None":
        """Build from `device.location`, or None when absent or malformed."""
        if not isinstance(value, dict):
            return None

        def num(v: Any) -> float | None:
            return float(v) if isinstance(v, int | float) and not isinstance(v, bool) else None

        def text(v: Any) -> str | None:
            return v if isinstance(v, str) and v else None

        loc = cls(
            num(value.get("lat")),
            num(value.get("lon")),
            text(value.get("country")),
            text(value.get("city")),
        )
        return (
            loc if any(v is not None for v in (loc.lat, loc.lon, loc.country, loc.city)) else None
        )

    def as_dict(self) -> dict[str, Any]:
        """JSON-serialisable form for the DB."""
        return {"lat": self.lat, "lon": self.lon, "country": self.country, "city": self.city}

    @property
    def place(self) -> str:
        """`City, Country` or whichever part exists."""
        return ", ".join(p for p in (self.city, self.country) if p)


@dataclass(frozen=True)
class Identity:
    """A user identity taken from a verified GAT. Never holds the raw token."""

    user_id: str
    email: str
    first_name: str
    last_name: str
    groups: tuple[str, ...]
    device_id: str | None
    location: Location | None
    resource_id: str
    resource_address: str
    iat: int
    exp: int

    @property
    def display_name(self) -> str:
        """Full name, or the email when no name claims exist."""
        return f"{self.first_name} {self.last_name}".strip() or self.email


def initials(first: str, last: str, email: str) -> str:
    """Two-letter avatar initials with an email fallback."""
    if first or last:
        return (first[:1] + last[:1]).upper()
    return email[:1].upper() or "?"


@dataclass(frozen=True)
class User:
    """A row of the `users` table."""

    tg_user_id: str
    email: str
    first_name: str
    last_name: str
    groups: list[str]
    role: Role
    theme: str | None
    last_location: Location | None
    first_seen: str
    last_seen: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "User":
        """Build from a DB row."""
        loc = json.loads(row["last_location"]) if row["last_location"] else None
        return cls(
            tg_user_id=row["tg_user_id"],
            email=row["email"],
            first_name=row["first_name"],
            last_name=row["last_name"],
            groups=json.loads(row["groups"]),
            role=Role(row["role"]),
            theme=row["theme"],
            last_location=Location(**loc) if loc else None,
            first_seen=row["first_seen"],
            last_seen=row["last_seen"],
        )

    @property
    def display_name(self) -> str:
        """Full name, or the email."""
        return f"{self.first_name} {self.last_name}".strip() or self.email

    @property
    def initials(self) -> str:
        """Avatar initials."""
        return initials(self.first_name, self.last_name, self.email)


INDUSTRIES: tuple[str, ...] = (
    "Agriculture",
    "Biotech",
    "Construction",
    "Education",
    "Energy",
    "Finance",
    "Food & Beverage",
    "Healthcare",
    "Logistics",
    "Manufacturing",
    "Retail",
    "Software",
)
DEAL_STAGES: tuple[str, ...] = ("Prospect", "Qualified", "Proposal", "Negotiation", "Won", "Lost")

_URL_RE = re.compile(r"^https?://\S+$")


class CompanyIn(BaseModel):
    """Validated company form input."""

    name: str
    industry: str
    website: str = ""
    hq_city: str = ""
    hq_country: str = ""
    employees: int = 0
    annual_revenue: int = 0
    deal_stage: str = "Prospect"
    deal_value: int = 0
    account_owner: str = ""
    contact_name: str = ""
    contact_email: str = ""
    contact_phone: str = ""
    notes: str = ""

    @field_validator("*", mode="before")
    @classmethod
    def _strip(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value

    @field_validator("employees", "annual_revenue", "deal_value", mode="before")
    @classmethod
    def _int_or_zero(cls, value: Any) -> Any:
        if value in ("", None):
            return 0
        if isinstance(value, str):
            value = value.replace(",", "").replace("$", "")
        return value

    @field_validator("employees", "annual_revenue", "deal_value")
    @classmethod
    def _non_negative(cls, value: int) -> int:
        if value < 0:
            raise ValueError("must be 0 or more")
        return value

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        if not 1 <= len(value) <= 120:
            raise ValueError("name is required (max 120 characters)")
        return value

    @field_validator("industry")
    @classmethod
    def _industry(cls, value: str) -> str:
        if value not in INDUSTRIES:
            raise ValueError("choose an industry from the list")
        return value

    @field_validator("deal_stage")
    @classmethod
    def _stage(cls, value: str) -> str:
        if value not in DEAL_STAGES:
            raise ValueError("choose a deal stage from the list")
        return value

    @field_validator("website")
    @classmethod
    def _website(cls, value: str) -> str:
        if value and not _URL_RE.match(value):
            raise ValueError("must start with http:// or https://")
        return value

    @field_validator("contact_email")
    @classmethod
    def _email(cls, value: str) -> str:
        if value and "@" not in value:
            raise ValueError("must be an email address")
        return value

    @field_validator(
        "hq_city", "hq_country", "account_owner", "contact_name", "contact_phone", "notes"
    )
    @classmethod
    def _max_len(cls, value: str) -> str:
        if len(value) > 2000:
            raise ValueError("max 2000 characters")
        return value


def parse_company_form(data: dict[str, Any]) -> tuple[CompanyIn | None, dict[str, str]]:
    """Validate form data; return the model or a field -> message map."""
    fields = {k: v for k, v in data.items() if k in CompanyIn.model_fields}
    try:
        return CompanyIn.model_validate(fields), {}
    except ValidationError as exc:
        errors: dict[str, str] = {}
        for err in exc.errors():
            field = str(err["loc"][0]) if err["loc"] else "form"
            msg = err["msg"].removeprefix("Value error, ")
            if err["type"].startswith("int_"):
                msg = "must be a whole number"
            errors.setdefault(field, msg)
        return None, errors
