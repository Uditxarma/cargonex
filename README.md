# CARGONEX

Transport management for UAE trucking companies, sold by subscription (**AED 350 per company
per month**, paid by card through Stripe). Backend: Python (FastAPI). Frontend: React.
Deployment: [docs/DEPLOY.md](docs/DEPLOY.md).

## Roles

| Role | Can |
|---|---|
| **Super Admin** (you) | See every client company and user; create companies by hand (trials), change dates, suspend; **Open** any company to see and manage its data as its admin. |
| **Admin** (client) | Everything in their company: users, customers, drivers, trucks, trailers, carriers, settings, billing. Assigns each customer to a dispatcher. |
| **Dispatcher** | Only their own loads and assigned customers. Creates loads, adds locations, moves statuses until **To Invoice**. |
| **Accounts** | Only the Accounts portal, shared by all Accounts users of the company: invoice, mark sent / paid, reopen a load to its dispatcher. |

Load flow: Pending → Open → … → Delivered → **To Invoice** (leaves the dispatcher) →
**Invoiced** → sent → paid. Admin or Accounts can **reopen** a load back to its dispatcher.

Subscriptions: a client signs up at `/signup` and pays on Stripe; the company is active until
the end of each paid month. If a payment is missing, only its admin can sign in, and only to
pay on the Billing page.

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

Optional settings in `backend/.env`: `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET` (payments;
see docs/DEPLOY.md), `SMTP_*` / `MAIL_FROM` (email; otherwise emails are only logged),
`GOOGLE_MAPS_API_KEY` (mileage), `DATABASE_URL` (PostgreSQL instead of SQLite).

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
