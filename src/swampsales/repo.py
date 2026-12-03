"""User and company queries. Every function takes a connection first; SQL is parameterised."""

import json
import sqlite3
from datetime import UTC, datetime
from typing import Any

from swampsales.models import CompanyIn, Identity, Role, User


class LastAdminError(Exception):
    """Raised when a role change would leave no admins."""


def now_iso() -> str:
    """Current UTC time, ISO-8601."""
    return datetime.now(UTC).isoformat(timespec="seconds")


# --- users ---------------------------------------------------------------------------------


def upsert_user(conn: sqlite3.Connection, identity: Identity, bootstrap: frozenset[str]) -> User:
    """Create the user on first visit, else refresh token-derived fields. Never touches role."""
    now = now_iso()
    groups = json.dumps(list(identity.groups))
    location = json.dumps(identity.location.as_dict()) if identity.location else None
    role = Role.admin if identity.email.lower() in bootstrap else Role.read_only
    conn.execute(
        """
        INSERT INTO users (tg_user_id, email, first_name, last_name, groups, role,
                           last_location, first_seen, last_seen)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (tg_user_id) DO UPDATE SET
            email = excluded.email, first_name = excluded.first_name,
            last_name = excluded.last_name, groups = excluded.groups,
            last_location = COALESCE(excluded.last_location, users.last_location),
            last_seen = excluded.last_seen
        """,
        (
            identity.user_id,
            identity.email,
            identity.first_name,
            identity.last_name,
            groups,
            role.value,
            location,
            now,
            now,
        ),
    )
    row = conn.execute("SELECT * FROM users WHERE tg_user_id = ?", (identity.user_id,)).fetchone()
    return User.from_row(row)


def get_user(conn: sqlite3.Connection, tg_user_id: str) -> User | None:
    """One user, or None."""
    row = conn.execute("SELECT * FROM users WHERE tg_user_id = ?", (tg_user_id,)).fetchone()
    return User.from_row(row) if row else None


def list_users(conn: sqlite3.Connection, page: int, per_page: int) -> tuple[list[User], int]:
    """A page of users, most recently seen first, and the total count."""
    total = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    rows = conn.execute(
        "SELECT * FROM users ORDER BY last_seen DESC LIMIT ? OFFSET ?",
        (per_page, (page - 1) * per_page),
    ).fetchall()
    return [User.from_row(r) for r in rows], total


def set_role(conn: sqlite3.Connection, tg_user_id: str, role: Role) -> User | None:
    """Change a role. Raises LastAdminError if no admin would remain."""
    current = get_user(conn, tg_user_id)
    if current is None:
        return None
    if current.role is Role.admin and role is not Role.admin:
        admins = conn.execute("SELECT COUNT(*) FROM users WHERE role = 'admin'").fetchone()[0]
        if admins <= 1:
            raise LastAdminError
    conn.execute("UPDATE users SET role = ? WHERE tg_user_id = ?", (role.value, tg_user_id))
    return get_user(conn, tg_user_id)


def set_theme(conn: sqlite3.Connection, tg_user_id: str, theme: str) -> None:
    """Save the user's theme preference."""
    conn.execute("UPDATE users SET theme = ? WHERE tg_user_id = ?", (theme, tg_user_id))


# --- companies -----------------------------------------------------------------------------

_COMPANY_FIELDS = tuple(CompanyIn.model_fields)


def list_companies(
    conn: sqlite3.Connection, page: int, per_page: int
) -> tuple[list[dict[str, Any]], int]:
    """A page of companies, most recently updated first, and the total count."""
    total = conn.execute("SELECT COUNT(*) FROM companies").fetchone()[0]
    rows = conn.execute(
        "SELECT * FROM companies ORDER BY updated_at DESC, id DESC LIMIT ? OFFSET ?",
        (per_page, (page - 1) * per_page),
    ).fetchall()
    return [dict(r) for r in rows], total


def count_companies(conn: sqlite3.Connection) -> int:
    """Number of companies."""
    return conn.execute("SELECT COUNT(*) FROM companies").fetchone()[0]


def get_company(conn: sqlite3.Connection, company_id: int) -> dict[str, Any] | None:
    """One company, or None."""
    row = conn.execute("SELECT * FROM companies WHERE id = ?", (company_id,)).fetchone()
    return dict(row) if row else None


def create_company(
    conn: sqlite3.Connection,
    data: CompanyIn,
    by: str,
    created_at: str | None = None,
    updated_at: str | None = None,
) -> dict[str, Any]:
    """Insert a company and return it."""
    now = now_iso()
    values = data.model_dump()
    cols = ", ".join(_COMPANY_FIELDS)
    marks = ", ".join("?" for _ in _COMPANY_FIELDS)
    cur = conn.execute(
        f"INSERT INTO companies ({cols}, created_at, updated_at, updated_by) "  # noqa: S608
        f"VALUES ({marks}, ?, ?, ?)",
        (*(values[f] for f in _COMPANY_FIELDS), created_at or now, updated_at or now, by),
    )
    return get_company(conn, cur.lastrowid)  # type: ignore[arg-type,return-value]


def update_company(
    conn: sqlite3.Connection, company_id: int, data: CompanyIn, by: str
) -> dict[str, Any] | None:
    """Update a company and return it, or None if missing."""
    values = data.model_dump()
    assignments = ", ".join(f"{f} = ?" for f in _COMPANY_FIELDS)
    cur = conn.execute(
        f"UPDATE companies SET {assignments}, updated_at = ?, updated_by = ? "  # noqa: S608
        "WHERE id = ?",
        (*(values[f] for f in _COMPANY_FIELDS), now_iso(), by, company_id),
    )
    return get_company(conn, company_id) if cur.rowcount else None


def delete_company(conn: sqlite3.Connection, company_id: int) -> bool:
    """Delete a company. True if a row was removed."""
    return conn.execute("DELETE FROM companies WHERE id = ?", (company_id,)).rowcount > 0


def replace_companies(conn: sqlite3.Connection, seeded: list[tuple[CompanyIn, str, str]]) -> None:
    """Delete every company and insert the seed list (data, created_at, updated_at)."""
    conn.execute("DELETE FROM companies")
    conn.execute("DELETE FROM sqlite_sequence WHERE name = 'companies'")
    for data, created, updated in seeded:
        create_company(conn, data, "seed", created, updated)
