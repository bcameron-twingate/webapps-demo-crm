"""Block page, roles, CSRF guard, privacy."""

import sqlite3

from conftest import ADMIN, HX, RITA, as_user, bearer, make_token

COMPANY = {
    "name": "Test Gator Co",
    "industry": "Software",
    "deal_stage": "Qualified",
    "deal_value": "5000",
}


def test_no_token_shows_block_page(client):
    r = client.get("/companies")
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Bearer"
    assert "not authorized" in r.text
    assert "Connect with the Twingate Client" in r.text
    assert "<code>present</code>" in r.text


def test_wrong_resource_is_403(client):
    r = client.get("/", headers=bearer(make_token({"resource": {"id": "other"}})))
    assert r.status_code == 403


def test_token_never_echoed(client, capsys):
    token = make_token({"aud": "other"})
    r = client.get("/", headers=bearer(token))
    assert token not in r.text
    ok = make_token()
    r = client.get("/profile", headers=bearer(ok))
    assert r.status_code == 200
    out = capsys.readouterr()
    assert token not in out.out + out.err
    assert ok not in out.out + out.err + r.text


def test_healthz_needs_no_token(client):
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json()["jwks"]["keys"] == 1


def test_security_headers(client):
    r = client.get("/", headers=ADMIN)
    assert "script-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"


def test_entry_page_greets_user(client):
    r = client.get("/", headers=ADMIN)
    assert r.status_code == 200
    assert "Ada Gator" in r.text
    assert "Admin" in r.text


def test_new_user_is_read_only_and_groups_do_not_grant(client):
    token = make_token(
        {
            "user": {"id": "VXNlcjo3", "email": "g@example.com", "groups": ["admins", "WebApps"]},
            "sub": "VXNlcjo3",
        }
    )
    h = bearer(token)
    assert "Read only" in client.get("/", headers=h).text
    assert client.get("/admin", headers=h).status_code == 403


def test_read_only_cannot_mutate(client):
    assert client.post("/companies", data=COMPANY, headers={**RITA, **HX}).status_code == 403
    assert client.put("/companies/1", data=COMPANY, headers={**RITA, **HX}).status_code == 403
    assert client.delete("/companies/1", headers={**RITA, **HX}).status_code == 403
    assert client.get("/admin", headers=RITA).status_code == 403


def test_editor_crud(client, settings):
    client.get("/", headers=RITA)
    client.get("/", headers=ADMIN)
    r = client.post(
        "/admin/role",
        data={"tg_user_id": "VXNlcjoxMDI=", "role": "editor"},
        headers={**ADMIN, **HX},
    )
    assert r.status_code == 200
    assert "swampsales:flash" in r.headers["hx-trigger"]

    r = client.post("/companies", data=COMPANY, headers={**RITA, **HX})
    assert r.status_code == 201
    assert "Test Gator Co" in r.text
    conn = sqlite3.connect(settings.database_path)
    cid, by = conn.execute(
        "SELECT id, updated_by FROM companies WHERE name = 'Test Gator Co'"
    ).fetchone()
    assert by == "rita@example.com"

    bad = client.post("/companies", data={**COMPANY, "website": "nope"}, headers={**RITA, **HX})
    assert bad.status_code == 422
    assert "must start with http" in bad.text

    r = client.put(f"/companies/{cid}", data={**COMPANY, "name": "Renamed"}, headers={**RITA, **HX})
    assert r.status_code == 200 and "Renamed" in r.text
    r = client.delete(f"/companies/{cid}", headers={**RITA, **HX})
    assert r.headers["hx-redirect"] == "/companies"
    assert client.get(f"/companies/{cid}", headers=RITA).status_code == 404


def test_bootstrap_admin_demotion_sticks(client):
    client.get("/", headers=ADMIN)
    client.get("/", headers=RITA)
    client.post(
        "/admin/role", data={"tg_user_id": "VXNlcjoxMDI=", "role": "admin"}, headers={**ADMIN, **HX}
    )
    r = client.post(
        "/admin/role",
        data={"tg_user_id": "VXNlcjoxMDE=", "role": "read_only"},
        headers={**RITA, **HX},
    )
    assert r.status_code == 200
    assert client.get("/admin", headers=ADMIN).status_code == 403


def test_last_admin_cannot_demote_self(client):
    client.get("/", headers=ADMIN)
    r = client.post(
        "/admin/role",
        data={"tg_user_id": "VXNlcjoxMDE=", "role": "editor"},
        headers={**ADMIN, **HX},
    )
    assert r.status_code == 409
    assert "At least one admin" in r.headers["hx-trigger"]
    assert client.get("/admin", headers=ADMIN).status_code == 200


def test_csrf_guard(client):
    client.get("/", headers=ADMIN)
    assert client.post("/companies", data=COMPANY, headers=ADMIN).status_code == 403
    r = client.post(
        "/companies", data=COMPANY, headers={**ADMIN, **HX, "Sec-Fetch-Site": "cross-site"}
    )
    assert r.status_code == 403


def test_theme_persists(client):
    h = as_user("VXNlcjo4", "t@example.com")
    assert 'data-theme="dark"' not in client.get("/", headers=h).text
    assert (
        client.post("/prefs/theme", data={"theme": "dark"}, headers={**h, **HX}).status_code == 204
    )
    assert '<html lang="en" data-theme="dark">' in client.get("/", headers=h).text


def test_reset_demo_keeps_users(client, settings):
    client.get("/", headers=ADMIN)
    client.post("/companies", data=COMPANY, headers={**ADMIN, **HX})
    r = client.post("/admin/reset-demo", headers={**ADMIN, **HX})
    assert r.status_code == 200
    conn = sqlite3.connect(settings.database_path)
    assert conn.execute("SELECT COUNT(*) FROM companies").fetchone()[0] == 5
    assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1


def test_pages_render(client):
    for path in ("/companies", "/companies/1", "/profile", "/admin", "/companies?page=2"):
        assert client.get(path, headers=ADMIN).status_code == 200, path
    assert client.get("/companies/1/edit", headers={**ADMIN, **HX}).status_code == 200


NAV = {"Sec-Fetch-Mode": "navigate"}


def test_landing_page_shown_once_per_user(client):
    r = client.get("/profile", headers={**ADMIN, **NAV}, follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == "/?next=%2Fprofile"
    r = client.get("/?next=/profile", headers={**ADMIN, **NAV})
    assert 'href="/profile"' in r.text
    assert client.get("/profile", headers={**ADMIN, **NAV}).status_code == 200
    # A different Twingate user on the same browser sees the landing page again.
    r = client.get("/profile", headers={**RITA, **NAV}, follow_redirects=False)
    assert r.status_code == 303


def test_landing_gate_skips_htmx_and_bad_next(client):
    assert client.get("/companies", headers={**ADMIN, **HX}).status_code == 200
    r = client.get("/?next=//evil.example", headers=ADMIN)
    assert 'href="/companies"' in r.text


def test_landing_cookie_expires_after_30_minutes(client):
    r = client.get("/", headers=ADMIN)
    cookie = r.headers["set-cookie"]
    assert "swampsales_entered=" in cookie and "Max-Age=1800" in cookie
    r = client.get("/profile", headers={**ADMIN, **NAV})
    assert "set-cookie" not in r.headers  # fixed expiry: never renewed
