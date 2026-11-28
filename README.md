# CARGONEX

Transport management for UAE trucking companies, sold by subscription. There is no online
payment: the super admin adds each company by hand and sets its subscription end date.
Backend: Python (FastAPI). Frontend: React.
Deployment: [docs/DEPLOY.md](docs/DEPLOY.md).

## Roles

| Role | Can |
|---|---|
| **Super Admin** (you) | See every client company and its users (view only); add companies, set their subscription, suspend; **Open** a company to look at its data. Cannot deactivate users or reset passwords. |
| **Admin** (client) | The one admin of the company (created with the company, never a second one): users (deactivate, reset passwords), customers, drivers, trucks, trailers, settings. Assigns each customer to a dispatcher. |
| **Dispatcher** | Only their own loads and assigned customers. Creates loads (typing each stop's place), moves statuses until **To Invoice**. |
| **Accounts** | Only the Accounts portal, shared by all Accounts users of the company: invoice, mark sent / paid, reopen a load to its dispatcher. |

Load flow: Open → … → Delivered → **To Invoice** (leaves the dispatcher) →
**Invoiced** → sent → paid. Admin or Accounts can **reopen** a load back to its dispatcher.

Subscriptions: the super admin creates the company and its admin (a temporary password is
shown once) and sets the subscription end date. After that date nobody in the company can sign
in until the super admin extends it. Nothing is emailed by the platform.

Trucks have a type from a fixed list (pickup, 5/10/15–20 ton, flatbed, reefer, tankers, …;
see `TRUCK_TYPES` in `backend/app/models/lists.py` and `frontend/src/lib/truckTypes.ts`).
Carriers and a locations list are not used any more. Existing databases need
`ALTER TABLE trucks ADD COLUMN truck_type VARCHAR(100);`.

## Run locally (Windows, no PostgreSQL needed)

Needs Python 3.12 and Node 24. Locally the data lives in `backend/cargonex.db` (SQLite).

```bash
cd backend
py -3.12 -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"
.venv/Scripts/python -m app.cli init-db
.venv/Scripts/python -m app.cli create-superadmin --email you@company.com --name "Your Name"
.venv/Scripts/python -m app.cli seed-demo          # optional demo company; prints 4 logins once
.venv/Scripts/python -m uvicorn app.main:app --reload

cd ../frontend
npm ci
npm run dev                                        # http://localhost:5173
```

On macOS/Linux use `.venv/bin/python` (or the Makefile targets).

Optional setting in `backend/.env`: `DATABASE_URL` (PostgreSQL instead of SQLite).

PDFs need WeasyPrint's system libraries (GTK/Pango). They are in the Docker image; on Windows
without GTK the PDF buttons say the PDF engine is missing.

## Database

[db-setup.sql](db-setup.sql) is the full PostgreSQL schema, generated from the models
(`python -m app.cli schema-sql > ../db-setup.sql`); a test fails if it is out of date.
`python -m app.cli init-db` creates the same tables. There are no automatic migrations.

## Tests

```bash
cd backend
.venv/Scripts/ruff check . && .venv/Scripts/mypy app tests && .venv/Scripts/python -m pytest -q

cd ../frontend
npm run lint && npm run typecheck && npm test && npm run build
```

Backend tests use a throwaway SQLite database. The real-PDF tests run where WeasyPrint's
libraries exist, e.g. inside the backend Docker image.
