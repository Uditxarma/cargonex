# CARGONEX

Internal TMS: master lists → loads → dispatch board → paperwork → invoicing → driver and carrier pay.
The full spec is in [CARGONEX_SPEC.md](CARGONEX_SPEC.md). **Current state: Phases 1–8 built** (TOTP for admins, optional in the spec, is not).

More docs: [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) (5-minute demo) · [docs/DEPLOY.md](docs/DEPLOY.md) (AWS).

## Run locally

Needs Postgres running on your machine (port 5432), Node 24, Python 3.12, and on macOS `brew install pango` (WeasyPrint uses it for PDFs).

One time:

```bash
cp .env.example .env     # skip if .env exists
make db-setup            # creates the cargonex database and tables (asks for the postgres password)
cd backend && python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"   # skip if .venv exists
cd ../frontend && npm ci                                                       # skip if node_modules exists
make admin EMAIL=you@company.com NAME="Your Name"   # prompts for the password
```

Every day, two terminals in the project folder:

```bash
make backend             # terminal 1 -> API docs at http://localhost:8000/api/docs
make frontend            # terminal 2 -> http://localhost:5173
```

Optional fake data for trying things out (development/demo only; refuses if loads already exist):

```bash
make seed                # prints three demo logins once: admin@ / dispatch@ / accounts@demo.cargonex
```

Run backend tools as `.venv/bin/python -m <tool>` (the Makefile does). Because the project path
contains a space, the `.venv/bin/<tool>` launchers start through `/bin/sh`, and macOS strips the
`DYLD_FALLBACK_LIBRARY_PATH` that WeasyPrint needs, so PDFs would fail.

Migrations: `make backend` applies them on start. New one:
`cd backend && .venv/bin/alembic revision --autogenerate -m "what changed"`

## Checks (same as CI)

Backend (Python 3.12; `uv` is optional):

```bash
cd backend
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -e ".[dev]"
export DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib   # macOS only, for the PDF test
.venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/mypy app tests alembic && .venv/bin/python -m pytest -q
```

Backend tests need Postgres: they create and migrate `<DATABASE_URL's database>_test` on the same server
(CI starts a `postgres:16` service for this).

Frontend (Node 24):

```bash
cd frontend
npm ci && npm run lint && npm run format:check && npm run typecheck && npm test && npm run build
```

CI: [.github/workflows/ci.yml](.github/workflows/ci.yml) runs both on every push and pull request.

## Deploy

See [docs/DEPLOY.md](docs/DEPLOY.md): `docker-compose.prod.yml` (backend on Gunicorn + Uvicorn workers,
Nginx serving the built app with security headers and a login rate limit), RDS, S3, SES and SSM steps.

## What you supply

| What | Needed for | Where it comes from |
|---|---|---|
| Company name, address, MC/DOT, logo, footer notes | Every PDF | Settings → Company in the app |
| `SMTP_HOST/PORT/USER/PASSWORD`, `MAIL_FROM` in `.env` | Emailing documents (without them emails are only logged) | AWS SES SMTP credentials (production) or any SMTP provider, e.g. a Gmail app password, for testing |
| `GOOGLE_MAPS_API_KEY` in `.env` (optional) | "Calculate miles" button on the load form | Google Cloud Console → enable the Distance Matrix API → create an API key |
| AWS account: EC2, RDS, S3 bucket, SES domain, SSM parameters | Production | See docs/DEPLOY.md |
| A long random `JWT_SECRET` per environment | Anything outside development | `python3 -c "import secrets; print(secrets.token_urlsafe(48))"` |

## Assumptions

- **Node 24 LTS, not Node 20.** The spec fixes Node 20, but Node 20 reached end of life in April 2026
  and Vitest 5 needs Node 22 or newer. Node is only used for the dev server and the build; production
  serves static files from Nginx.
- **TypeScript 5.9, not 7.** typescript-eslint does not support TypeScript 7 yet.
- **Sync SQLAlchemy with psycopg 3.** FastAPI runs sync endpoints in a thread pool. This is simpler
  than async and fine for an internal tool's load.
- **`/api/v1/health` checks that the process is up; it does not query the database.**
- **API docs are served at `/api/docs`** (not `/docs`), so Nginx only needs to proxy `/api`.
- **`DOCS_ENABLED` defaults to false**, so a missing env var never exposes docs in production.
  The dev `.env` turns it on.
- **Tests use FastAPI's TestClient (httpx)** as the spec says. Starlette logs a deprecation warning
  suggesting `httpx2`; this does not affect results.
- **Phase 1 auth details.**
  - Login answers 401 "Invalid email or password." for an unknown email, a wrong password or a deactivated user.
    A locked account gets 423 with a lockout message, which the login page shows. Unknown emails still run a
    dummy Argon2 check, so response time does not reveal which emails exist.
  - The refresh cookie is scoped to `/api/v1/auth`, so the browser sends it only to the auth endpoints.
  - Reusing a rotated refresh token revokes all of that user's refresh tokens (the token was likely stolen).
  - `Secure` cookies are off only when `APP_ENV=development` (the Vite proxy and the tests use plain http).
    Outside development the app refuses to start unless `JWT_SECRET` is set to 32+ characters.
  - The CSRF check (`X-Requested-With: cargonex` on POST/PUT/PATCH/DELETE) is FastAPI middleware and covers
    every route, including login.
  - An admin cannot demote or deactivate themselves, so user management always keeps at least one admin.
  - `create-admin` creates the admin with `must_change_password = false`, because they chose the password.
  - Emails are only shape-checked and lowercased (no `email-validator` dependency). Add it once the app
    sends mail to these addresses.
  - The users list has no pagination (an internal company has tens of users).
- **Frontend.** Tailwind v4 and TanStack Query. The few primitives (buttons, inputs, a side drawer on the
  native `<dialog>`) are plain Tailwind classes in `components/`, and toasts come from a small module store.
  The router is a data router (`createBrowserRouter`) so the load form can warn about unsaved changes.
- **Phases 2–8.**
  - Forms use plain React state, and tables are plain Tailwind tables: no react-hook-form/zod, TanStack Table or
    shadcn/ui. The load form is the most complex form and stayed readable without them.
  - Load charges are saved with the load (`PATCH /loads/{id}` replaces stops and charges), so there are no
    separate `/loads/{id}/charges` endpoints.
  - The load form shows the dispatcher but does not let you pick one: the users list is admin-only. New loads
    belong to whoever creates them.
  - Invoiced or settled loads cannot be edited; un-invoice or reverse the settlement first.
  - Percent driver pay is a percentage of line haul + FSC + P/D. Other charges (lumper etc.) are pass-through
    and excluded.
  - Duplicating a load copies the customer, rates, stops and charges, but not dates or the assignment.
  - CSV imports use the template's column names; money columns ending in `_cents` are in cents and driver pay
    rates are cents (or basis points for percent pay).
  - Dashboard "Delivered not invoiced" is the current backlog, not limited to the chosen period. The chart is
    plain SVG (no chart library).
  - Accounting lists show up to 500 rows (no pagination); loads search is paginated.
  - Local development uses your system Postgres, not Docker Compose; `docker-compose.prod.yml` covers production
    and a `demo` profile.

