# Contributing

Thanks for your interest in SwampSales. It is a sample app, so the bar for changes is that they
keep it small, readable and correct about Gateway Access Token (GAT) verification. Bug reports
and questions go in the [issue tracker](../../issues).

## Getting started

Python 3.12 or later.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python dev\run_dev.py
```

On Linux or macOS:

```bash
python3.12 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python dev/run_dev.py
```

Open <http://127.0.0.1:8000/__dev/> and pick a persona. The dev runner signs tokens with an
in-memory key and injects them, so no Twingate tenant is needed.

## Checks

Every pull request must pass the same checks CI runs:

```bash
ruff check .
ruff format --check .
pytest -q
```

Tests make no network calls; the JWKS is served through an in-process transport.

## Design constraints

These are intentional. Please don't relax them in a pull request.

- **Identity comes only from the verified GAT.** No login form, no session cookie, and the
  `X-Twingate-User` / `X-Twingate-Groups` headers are ignored.
- **Verification is strict.** ES256 only, JWKS URL from configuration only (never `jku`,
  `x5u`, `jwk` or `x5c`), `iss`/`aud` pre-checked before any JWKS fetch, and `resource.id`
  checked against `GAT_EXPECTED_RESOURCE_ID` when it is set.
- **Tokens and request headers are never logged, stored or rendered.** Block-page details are
  fixed strings from code.
- **Roles come from the database.** Twingate groups are displayed but never grant a role.
  Every mutating route and every `/admin` route uses `require_role()`.
- **CSRF and CSP stay strict.** Non-GET requests need `HX-Request: true`; no inline script or
  style; behaviour lives in `static/app.js`.
- **Fake tokens exist only in `dev/run_dev.py`.** No setting or environment variable enables
  them, and the `dev/` directory is never copied into the image.
- **Dependencies.** Open an issue before adding a runtime dependency.

## Code style

- Type hints on every signature; docstrings on public classes and functions.
- Async handlers; database calls go through `Database.run`. Parameterised SQL only.
- `ruff format` decides formatting (line length 100).

## Pull request checklist

- [ ] `ruff check .`, `ruff format --check .` and `pytest -q` pass
- [ ] New behaviour has tests
- [ ] README updated if configuration or deployment changed

## License

By contributing, you agree that your contributions are licensed under the
[Apache License 2.0](LICENSE).
