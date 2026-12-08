# SwampSales

> This project is meant as a working example and foundation for teams who want to build web apps that trust the Twingate Gateway Access Token. Fork it, adapt it, and make it fit your environment. Please use the [issue tracker](../../issues) for bug reports and questions.
>
> This software is provided under the [Apache License 2.0](LICENSE) — without warranty of any kind, express or implied. Use in production environments is at your own discretion and risk. See the license for the full disclaimer of warranties and limitation of liability.
>
> This project was developed with assistance from AI language model tools.

SwampSales (*Deals with bite*) is a small sample CRM for demos and testing of
[Twingate web-app access](https://www.twingate.com/docs/web-app-access). It runs behind the
Twingate Gateway and takes its users' identity only from the Gateway Access Token (GAT) that
the gateway sends with every request. There is no login form, no password and no session
cookie. All data in it is fake.

What it shows:

- **Access through Twingate.** Connected through the Twingate Client, the entry page greets
  you by name. Without Twingate, or with a token for a different app, you get a block page with
  a "Technical details" panel listing each verification check.
- **Per-user roles.** New users start as **Read only**. An admin promotes them to **Editor**
  (add, edit and delete companies) or **Admin** (adds the admin page). Changes apply on the
  next click.
- **Identity from the token.** The profile page shows name, email, groups, device and location
  from the GAT. Twingate groups are displayed but never grant a role.

Python 3.12, FastAPI, Jinja2, htmx (vendored), SQLite, PyJWT and httpx, in one container that
runs as a non-root user and writes only to `/data`.

## How it verifies the token

```text
Browser ─► Twingate Client ─► Twingate Gateway ─► TLS reverse proxy ─► swampsales:8000
                              adds Authorization: Bearer {{jwt}}
```

On every request except `/healthz` and `/static`, the app checks:

- the ES256 signature against your network's JWKS
  (`https://<network>.<shard>.twingate.com/api/v1/jwk/ec`);
- `iss`, `aud`, `exp` and `iat`, with 30 s leeway;
- the payload `typ`, `ver` and `resource.type`;
- `resource.id` against `GAT_EXPECTED_RESOURCE_ID`, so tokens for other web apps are rejected;
- that the caller is a human user (service-account tokens are blocked).

A failure renders the block page with 401, or 403 for a wrong resource or a service account.
The token is never logged, stored or displayed.

## Try it locally

No Twingate tenant needed: the dev runner plays the gateway, signing tokens with an in-memory
key.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python dev\run_dev.py
```

Open <http://127.0.0.1:8000/__dev/> and pick a persona:

| Persona | Shows |
|---|---|
| `ada` | Bootstrap admin |
| `eddie` | Arrives as Read only; promote to Editor from Admin |
| `rita` | Read only |
| `service-account` | Blocked, 403 |
| `other-resource` | Token for another web app, 403 |
| `expired` | Expired token, 401 |
| `none` | No token, as if Twingate were off, 401 |

The dev database is `.dev/swampsales.db`; delete it to start over. Tests and lint:

```powershell
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m ruff check .
```

## Deploy behind the Twingate Gateway

You need a Twingate network with a Gateway deployed, and a reverse proxy with a certificate
the Gateway trusts. The Gateway only sends `{{jwt}}` to an upstream it reaches over verified
TLS, so the app cannot sit behind it on plain HTTP.

1. **Run the container.** Use [docker-compose.yml](docker-compose.yml) with the variables in
   [.env.example](.env.example). Set `TWINGATE_NETWORK` to your network name and
   `TWINGATE_HOST` to the rest of your tenant URL: for `acme.us1.twingate.com` they are `acme`
   and `us1.twingate.com`. Set `BOOTSTRAP_ADMINS` to your email. Leave
   `GAT_EXPECTED_RESOURCE_ID` empty for now. The container publishes no port; attach it to
   your reverse proxy's Docker network (`PROXY_NETWORK`).
2. **Add the reverse proxy.** Create a host for the app's hostname with a valid certificate,
   forwarding to `http://swampsales:8000`. It must pass the `Authorization` header through
   unchanged, so do not add basic auth to it.
3. **Create the web-app resource.** In the Twingate Admin Console, add a web-app resource on
   your Gateway for the app's hostname, with full upstream TLS verification, a request header
   `Authorization` set to `Bearer {{jwt}}`, and access for the group that should use it.
4. **Pin the resource id.** Connect with the Twingate Client, open the app, go to **Profile**
   and copy **Resource id**. Set `GAT_EXPECTED_RESOURCE_ID` to it and restart the container.
   Until it is set, the app logs a warning and accepts tokens minted for any web app on your
   network.
5. **Check it works.**
   - Through Twingate, the entry page greets you by name and the bootstrap admin sees Admin.
   - A second user arrives as Read only and can be promoted from Admin.
   - With the Twingate Client disconnected, the block page shows the `present` check failed.
   - `GET /healthz` returns 200 without a token.
   - The container logs contain no `Bearer` and no `eyJ`.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `TWINGATE_NETWORK` | required | Network name: expected `aud` and JWKS host |
| `TWINGATE_HOST` | `twingate.com` | Tenant URL after the network name, e.g. `us1.twingate.com`. JWKS host |
| `GAT_EXPECTED_RESOURCE_ID` | unset | This app's resource id. Unset means tokens for other web apps pass |
| `BOOTSTRAP_ADMINS` | empty | Comma-separated emails made Admin on first login only |
| `APP_NAME` / `APP_TAGLINE` | `SwampSales` / `Deals with bite` | Branding |
| `DATABASE_PATH` | `/data/swampsales.db` | SQLite file |
| `SEED_COMPANY_COUNT` | `40` | Companies seeded on an empty database and on reset |
| `LOG_LEVEL` | `info` | |

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). AI coding assistants should also read
[AGENTS.md](AGENTS.md).
