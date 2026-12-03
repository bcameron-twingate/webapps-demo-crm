# Guide for AI coding assistants

Read this before changing code in this repository. It applies to any LLM-based assistant
(Claude Code, Codex, Copilot, Cursor and similar). Human contributors should read
[CONTRIBUTING.md](CONTRIBUTING.md); everything there applies here too.

## What this is

SwampSales is a small sample CRM (FastAPI, Jinja2, htmx, SQLite) that sits behind the Twingate
Gateway as a web-app resource. Its only source of identity is the Gateway Access Token (GAT),
an ES256 JWT the gateway sends as `Authorization: Bearer <token>`. Every request except
`/healthz` and `/static` verifies that token. All data is fake.

## Layout

```text
src/swampsales/
  main.py            create_app(settings=None, *, jwks_transport=None) factory
  config.py          Settings (environment variables), ISSUERS map
  auth/jwks.py       JwksCache: httpx fetch, Cache-Control TTL, unknown-kid cooldown
  auth/verify.py     ordered check pipeline returning a VerifyOutcome
  auth/middleware.py AuthMiddleware, CsrfGuard, require_role()
  db.py, repo.py     SQLite schema and queries (Database.run uses asyncio.to_thread)
  seed.py            deterministic fake companies
  routes/            pages, companies, admin, prefs
  templates/, static/
dev/run_dev.py       local server with fake tokens; never shipped in the image
tests/               pytest suite
```

## Commands

```bash
pip install -e ".[dev]"
python dev/run_dev.py        # http://127.0.0.1:8000/__dev/
pytest -q
ruff check .
ruff format .
```

## Rules that must hold

**Auth.**
- ES256 only. The JWKS URL comes from configuration; never read `jku`, `x5u`, `jwk` or `x5c`.
- JWKS fetch: 5 s timeout, no redirects, 64 KiB cap, TTL from `Cache-Control` (60–86 400 s,
  else 300 s), unknown `kid` refetch at most once per 60 s, keep stale keys if a refresh fails.
- Pre-check `iss` and `aud` without verifying before any JWKS fetch.
- `jwt.decode(..., algorithms=["ES256"], leeway=30, options={"require": ["exp","iat","iss","aud"]})`.
- Payload: `typ == "GAT"`, `ver == "1"`, `resource.type == "WEB_APP"`, and `resource.id` equal
  to `GAT_EXPECTED_RESOURCE_ID` when set.
- Service-account tokens are blocked with 403 and a distinct reason.
- Failures render `block.html` with 401 (`WWW-Authenticate: Bearer`) or 403. HTMX requests also
  get `HX-Refresh: true`.
- Never log, store or render the token, the `Authorization` header or any request header.
  Check details are fixed strings in code.

**Roles.**
- `read_only` < `editor` (company create, edit, delete) < `admin` (adds `/admin`).
- `require_role()` on every mutating route and every `/admin` route. Hiding a button is not
  access control.
- `user.groups` is displayed only; it never grants a role.
- `BOOTSTRAP_ADMINS` applies when a user row is first created, never again.
- A role change that would leave zero admins returns 409.

**Web.**
- Every non-GET/HEAD request needs `HX-Request: true`; reject `Sec-Fetch-Site` other than
  `same-origin`. The gateway attaches the token to every request, so it behaves like an ambient
  cookie.
- CSP `default-src 'self'` with no inline script or style. No `hx-on:*`, no `js:` values.
  Behaviour goes in `static/app.js`.
- Templates are `.html` (autoescaped). Root-relative links only.

**Code.**
- Async handlers; database access through `Database.run`; parameterised SQL only.
- Type hints on every signature; docstrings on public classes and functions.
- Do not add dependencies without the maintainer's agreement.
- Fake tokens live only in `dev/run_dev.py`. Never add a setting or environment variable that
  enables them inside the package.

## Before you finish

Run `ruff check .`, `ruff format --check .` and `pytest -q`, and make sure all three pass.
