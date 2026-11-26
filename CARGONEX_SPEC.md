# CARGONEX: Build Spec and Copilot Prompt

> **How to use this file:** save it as `dispatch/CARGONEX_SPEC.md`. In Copilot Chat (Agent mode), send:
> *"Read CARGONEX_SPEC.md in full. Do Phase 0 only. When its acceptance checks pass, stop, list what you built and what you skipped, and wait for me."*
> Then send the next phase number each time. Do not ask Copilot to build everything at once.

---

## 1. Your role and the goal

You are a senior full-stack engineer building **CARGONEX**, an internal transportation management system (TMS) for a trucking company that runs its own trucks and also brokers loads to outside carriers.

CARGONEX covers one loop end to end:

**set up master lists → create a load → run it on the dispatch board → print and email the paperwork → invoice the customer → pay the driver or carrier.**

Two uses:
1. **Internal tool** for the company's staff (admins, dispatchers, accountants). There is no public sign-up.
2. **Live demo** for presentations, running on a separate instance with fake seeded data.

Build only what this spec lists. Anything that is not listed is out of scope. If something is unclear, pick the simplest option that meets the acceptance checks, write it down under "Assumptions" in `README.md`, and keep going.

### Things you must not do
- Do not use the names, logos, colours, screen layouts, help text or document templates of any existing TMS product (for example ITS Dispatch or Truckstop). Design CARGONEX's UI and documents from scratch.
- Do not add libraries this spec does not name unless you cannot do the job without them, and say why when you add one.
- Do not build multi-tenancy, microservices, message queues, GraphQL, Redux or Kubernetes. This is one company, one backend and one database.
- Do not store money as floats.
- Never commit secrets. `.env` goes in `.gitignore`. Commit `.env.example`.

---

## 2. Tech stack (fixed)

| Layer | Choice |
|---|---|
| Frontend | React 18 + TypeScript, built with **Vite** on **Node.js 20 LTS** |
| UI | Tailwind CSS + shadcn/ui components, lucide-react icons |
| Data fetching | TanStack Query |
| Tables | TanStack Table |
| Forms | react-hook-form + zod |
| Routing | React Router v6 |
| Backend | **Python 3.12 + FastAPI** |
| ORM and migrations | SQLAlchemy 2.0 (typed models) + Alembic |
| Validation | Pydantic v2 |
| Database | PostgreSQL 16 |
| Password hashing | Argon2id (`pwdlib[argon2]`) |
| Tokens | PyJWT |
| PDFs | Jinja2 HTML templates rendered with WeasyPrint |
| File storage | Local disk in development, AWS S3 in production (`boto3`) |
| Email | SMTP (AWS SES SMTP in production). If SMTP is not configured, log the email to the console and to the load history instead of failing |
| Server | Gunicorn with Uvicorn workers, behind Nginx |
| Tests | pytest + httpx (backend); Vitest for any frontend logic that does maths |
| Local dev | Docker Compose (postgres, backend, frontend) |

---

## 3. Folder structure

```
dispatch/
├── CARGONEX_SPEC.md
├── README.md                  # setup, run, deploy, assumptions
├── docker-compose.yml         # local dev: db + backend + frontend
├── docker-compose.prod.yml    # production: backend + nginx (db is RDS)
├── .env.example
├── frontend/
│   ├── package.json
│   ├── vite.config.ts
│   ├── index.html
│   └── src/
│       ├── main.tsx
│       ├── App.tsx            # routes
│       ├── api/               # one client.ts (fetch wrapper) + one file per resource
│       ├── auth/              # AuthProvider, RequireRole guard, login page
│       ├── components/        # shared UI: DataTable, StatusBadge, MoneyInput, EntityPicker, Drawer
│       ├── pages/             # one folder per screen (see section 9)
│       └── lib/               # money.ts (cents formatting), dates.ts, status.ts
└── backend/
    ├── pyproject.toml
    ├── Dockerfile
    ├── alembic.ini
    ├── alembic/
    ├── app/
    │   ├── main.py            # FastAPI app, CORS, routers, security headers
    │   ├── config.py          # pydantic-settings, reads env
    │   ├── db.py              # engine + session
    │   ├── security.py        # hashing, JWT, cookies, role dependency
    │   ├── models/            # SQLAlchemy models, one file per area
    │   ├── schemas/           # Pydantic schemas
    │   ├── routers/           # auth, users, customers, locations, drivers, trucks, trailers, carriers, loads, documents, files, accounting, dashboard, settings, audit
    │   ├── services/          # rates.py (all money maths), status.py (transition rules), numbering.py, pdf.py, email.py, storage.py, csv_import.py
    │   ├── templates/         # Jinja2 HTML for PDFs
    │   ├── cli.py             # create-admin, seed-demo
    │   └── seed/demo_data.py
    └── tests/
```

Keep it flat. Do not add repository/service/factory layers beyond what is shown.

---

## 4. Security (internal software; do not cut corners here)

### Authentication
- **No registration endpoint.** The first admin is created from the command line: `python -m app.cli create-admin --email ... --name ...` (it prompts for the password). After that, only admins create users.
- New users get a temporary password and `must_change_password = true`. They must set a new password before they can use any other endpoint.
- Password policy: at least 12 characters. Check new passwords against a small bundled list of common passwords. Hash with Argon2id.
- Login returns two **httpOnly, Secure, SameSite=Strict** cookies:
  - access token (JWT, 15 minutes), sent on every request
  - refresh token (random 256-bit value, 8 hours). Store only its SHA-256 hash in `refresh_tokens`. Issue a new one on each refresh (rotation) and revoke the old one.
- Never store tokens in `localStorage`.
- Logout revokes the refresh token. Deactivating a user or changing their password revokes all of their refresh tokens.
- **Lockout:** after 5 failed logins, lock the account for 15 minutes. Return the same generic "invalid email or password" message whether the email exists or not.
- **CSRF:** SameSite=Strict cookies, plus every POST, PUT, PATCH and DELETE must carry the header `X-Requested-With: cargonex`. Reject the request otherwise.
- Optional, last in Phase 8: TOTP two-factor login for Admin users (`pyotp`).

### Authorisation (enforced on the backend for every endpoint, and also in the UI)

| Capability | Admin | Dispatcher | Accounting |
|---|---|---|---|
| Dispatch board, create and edit loads, check calls | ✅ | ✅ | view only |
| Master lists (customers, locations, drivers, fleet, carriers) | ✅ | ✅ | view only |
| See customer rates and margin | ✅ | ✅ | ✅ |
| Mark load Completed, invoices, driver pay, carrier pay | ✅ | ❌ | ✅ |
| Dashboard money tiles | ✅ | ❌ (operational tiles only) | ✅ |
| Users, company settings, audit log | ✅ | ❌ | ❌ |

- New users default to **Dispatcher**, never Admin.
- One `require_role(*roles)` FastAPI dependency. No permission framework.

### Hardening
- CORS allows only the configured frontend origin.
- Security headers via Nginx: HSTS, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin` and a Content-Security-Policy suitable for a Vite build.
- Rate-limit `/api/v1/auth/login` in Nginx (`limit_req`, for example 5 requests per minute per IP).
- File uploads: accept only PDF, JPG and PNG up to 10 MB. Check the type from the file bytes, not the filename. Store files under random keys. Serve them through short-lived (5-minute) S3 presigned URLs, or through an authenticated endpoint in development.
- **Audit log** row for: login success and failure, user created, changed or deactivated, load status change, invoice created, voided or paid, settlement generated or reversed, carrier bill paid or unpaid, and settings change.
- Use SQLAlchemy only; no raw SQL string building. Use Pydantic for all input.
- Hide FastAPI `/docs` in production (`DOCS_ENABLED=false`).

---

## 5. Data model

Single company. Every table has `id` (UUID primary key), `created_at` and `updated_at`. Store **money as integer cents** (`*_cents`), **percentages as basis points** (`1800` = 18.00%) and dates as `date` or `timestamptz`. Master records use `is_active` instead of hard deletes.

**Auth and system**
- `users`: email (unique, lowercase), full_name, password_hash, role (`admin | dispatcher | accounting`), is_active, must_change_password, failed_login_count, locked_until, last_login_at
- `refresh_tokens`: user_id, token_hash, expires_at, revoked_at
- `audit_log`: user_id, action, entity_type, entity_id, details (JSONB), ip_address
- `company_settings` (exactly one row): name, address fields, phone, email, mc_number, dot_number, logo_file_key, currency (default `USD`), next_load_number (default 1001), next_invoice_number (default 5001), invoice_date_mode (`creation | delivery`), require_carrier_insurance (bool), footer notes: `ratecon_note`, `driver_sheet_note`, `bol_note`, `invoice_note`

**Master lists**
- `customers`: name, billing address fields, contact_name, phone, email, payment_terms_days (default 30), credit_limit_cents, notes, is_active
- `locations` (one list for shippers and consignees): name, address1, address2, city, state, postal_code, country (default `US`), contact_name, phone, hours, appointment_required, notes (printed on the rate confirmation, for example "Door 3, ask for Bob")
- `drivers`: first_name, last_name, phone, email, default_pay_type (`per_mile | percent | hourly | flat`), default_pay_rate (cents per mile, basis points, cents per hour or cents per load), cdl_number, cdl_expiry, medical_card_expiry, drug_test_date, is_active
- `driver_recurring_items`: driver_id, kind (`addition | deduction`), description, amount_cents, is_active. Applied once per settlement, not per load.
- `trucks`: unit_number (unique), make, model, year, vin, plate, plate_state, plate_expiry, inspection_expiry, insurance_expiry, is_active
- `trailers`: unit_number (unique), trailer_type, plate, plate_expiry, inspection_expiry, is_active
- `carriers`: name, address fields, contact_name, phone, email, mc_number, dot_number, tax_id, payment_terms_days, insurance_provider, insurance_expiry, is_active

**Loads**
- `loads`:
  - load_number (int, unique, **null while Pending**), status, version (int, for optimistic locking)
  - customer_id, dispatcher_id (user), customer_ref (the customer's own reference), equipment_type
  - **Customer rate:** cust_rate_type (`flat | per_mile`), cust_rate_cents, cust_pd_cents (extra picks and drops), cust_fsc_type (`flat | percent`), cust_fsc_value
  - assignment_type (`none | driver | carrier`)
  - driver_id, truck_id, trailer_id, driver_pay_type and driver_pay_rate (null means use the driver's default; a value overrides it for this load only), driver_miles, driver_hours
  - carrier_id, **carrier rate**: carr_rate_type, carr_rate_cents, carr_pd_cents, carr_fsc_type, carr_fsc_value
  - loaded_miles, empty_miles
  - dispatch_notes (carrier and driver see these), customer_notes (customer sees these), internal_notes (staff only)
  - invoice_id, driver_settlement_id, delivered_at, completed_at
- `stops`: load_id, sequence, stop_type (`pickup | delivery`), location_id, date, time_from, time_to, reference_numbers, commodity, pieces, weight_lbs, notes
- `load_charges` (other charges such as lumper or detention): load_id, side (`customer | carrier`), description, amount_cents
- `driver_pay_adjustments` (per load, before settlement): load_id, kind (`addition | deduction | reimbursement`), description, amount_cents
- `load_events` (the load's history): load_id, event_type (`status_change | check_call | email_sent | document_generated | note`), from_status, to_status, city, state, is_late, note, user_id
- `files`: entity_type, entity_id, storage_key, original_name, content_type, size_bytes, category (`pod | bol | ratecon | other`), uploaded_by

**Accounting**
- `invoices`: invoice_number (unique, never reused), customer_id, invoice_date, due_date, status (`open | paid | void`), total_cents, paid_at, note. Loads link to it through `loads.invoice_id`, which allows batch invoices later.
- `driver_settlements`: driver_id, period_start, period_end, status (`generated | reversed`), total_cents; `settlement_lines`: settlement_id, load_id (nullable), kind (`standard | addition | deduction | reimbursement | recurring_addition | recurring_deduction`), description, amount_cents
- `carrier_bills`: load_id, carrier_id, carrier_invoice_number, received_date, amount_cents, status (`received | paid`), paid_at, paid_reference

---

## 6. Business rules

### 6.1 Money maths (one module: `services/rates.py`, fully unit-tested)

```
line_haul   = rate_cents                        if rate_type == flat
            = rate_cents × loaded_miles         if rate_type == per_mile
fsc         = fsc_value                         if fsc_type == flat
            = round(line_haul × fsc_bp / 10000) if fsc_type == percent
total       = line_haul + pd + fsc + sum(other charges for that side)

customer_total = total(customer side)
carrier_cost   = total(carrier side)                     # carrier loads
driver_pay     = see 6.4                                 # driver loads
margin         = customer_total − (carrier_cost or driver_pay)
margin_pct     = margin / customer_total (show "—" when the total is 0)
```

Required test (from a real training example): line haul $10,000, P/D $500, FSC 18% gives **$12,300**; adding a $100 lumper gives **$12,400**. Carrier side with a flat $1,800 FSC: $8,500 + $500 + $1,800 = **$10,800**. With an 18% FSC instead: $8,500 + $500 + $1,530 = **$10,530**. The `rates.py` tests must assert these numbers exactly. Round half up and use `Decimal` for intermediate steps.

The frontend shows the same totals live as the user types. Write it as one TypeScript function in `lib/money.ts` with the same tests in Vitest. The backend value is the source of truth when saving.

### 6.2 Load numbers
- **New Active Load:** gets the next `load_number` on save (`SELECT ... FOR UPDATE` on `company_settings`), with status **Open**.
- **New Pending Load** (a quote or phone call that is not confirmed yet): only customer, customer rate and equipment are required. No number. The board shows "—" in place of the number.
- Pending → Open assigns the number. Deleting a pending load never uses up a number.

### 6.3 Status lifecycle (one module: `services/status.py`)

Statuses: `pending, open, covered, dispatched, loading, on_route, unloading, in_yard, delivered, completed, refused, deleted`.

Allowed moves:
- pending → open, refused, deleted
- open → covered, dispatched, refused, deleted
- covered → dispatched, open, refused, deleted
- dispatched → loading, on_route, open
- loading → on_route
- on_route → unloading, in_yard, delivered
- in_yard → on_route, unloading
- unloading → delivered
- delivered → completed (**Admin or Accounting only**), on_route (to undo)
- completed → delivered (only if not invoiced)
- refused or deleted → restore to the status the load had before (keeps its number)

Other rules:
- Moving to dispatched or later requires an assignment (a driver and truck, or a carrier).
- Every change writes a `load_events` row and an audit row.
- Any other move returns HTTP 409 with a readable message.
- Delivered loads leave the main board and appear in Accounting → Receivables.

### 6.4 Driver pay
Standard pay for a load, using the load's override if it has one, otherwise the driver's default:
- `per_mile`: rate × driver_miles (fall back to loaded_miles + empty_miles)
- `percent`: bp × (line_haul + fsc + pd) / 10000. Other charges such as a lumper are pass-through and are excluded. Write this assumption in the README.
- `hourly`: rate × driver_hours
- `flat`: rate

Settlement = Σ standard + Σ additions − Σ deductions + Σ reimbursements, then once per settlement + recurring additions − recurring deductions.

Required test: percent 80% of $2,200 = $1,760; + $100 unloading − $250 fuel advance + $80 tolls = **$1,690**.

### 6.5 The accounting pattern (copy it for all three managers)
Run a report → tick rows → preview the PDF → **Generate** locks the rows so nobody is paid twice → every Generate can be undone.
- **Receivables:** tabs Delivered → Completed → Invoiced → Paid. Only Completed loads can be invoiced. Invoicing assigns the next invoice number and opens the PDF. *Un-invoice* voids the invoice (the number is kept for the record, never reused) and sends the load back to Completed so amounts can be fixed. *Mark paid* and *Mark unpaid*.
- **Driver pay:** pick a driver and a date range (by delivery date) to list delivered or completed driver loads not yet settled. Edit adjustments per load. Preview offers to add recurring items. Generate creates the settlement and links the loads. *Reverse* unlinks them and marks the settlement reversed.
- **Carrier pay:** lists carrier loads at delivered or later. *Receive bill*: carrier invoice number, date received and amount. Show a warning if the amount differs from the agreed carrier cost. The **Aging** column shows days since received. Tick bills, then *Pay* with a reference such as a cheque or ACH number. *Unpay* reverses it.

### 6.6 Warnings when assigning (warn, do not block, except where stated)
Show a warning banner on the load form when the selected:
- driver has a medical card or CDL that is expired or expires within 30 days
- truck or trailer has a plate, inspection or insurance that is expired or expires within 30 days
- driver or truck is already on another load at dispatched to unloading
- carrier's insurance is expired or expires within 30 days. **Block** the assignment if `require_carrier_insurance` is on and the insurance has expired.

### 6.7 Concurrency
Every load update sends `version`. If the stored version differs, return 409 "This load was changed by someone else. Reload to see their changes." Do not lock records.

### 6.8 Who sees which rate (test this)
The rate confirmation and driver load sheet must **never** contain the customer rate. Customer-facing documents must **never** contain the carrier or driver rate. Write a test that renders each document's HTML and asserts that the other side's amounts are absent.

---

## 7. API (`/api/v1`, JSON, cookie auth)

- **auth:** `POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout`, `GET /auth/me`, `POST /auth/change-password`
- **users** (admin): `GET/POST /users`, `PATCH /users/{id}` (role, active), `POST /users/{id}/reset-password`
- **master lists:** for each of `customers, locations, drivers, trucks, trailers, carriers`, provide `GET` (with `?q=` search, `?active=`, and pagination), `POST`, `GET /{id}`, `PATCH /{id}`, `POST /import` (CSV) and `GET /template.csv`. Add `GET/POST/PATCH /drivers/{id}/recurring-items`.
- **loads:** `GET /loads` (filters: status group `board | delivered | all`, date range, customer, driver, carrier, text search), `POST /loads` (`?pending=true`), `GET /loads/{id}`, `PATCH /loads/{id}`, `POST /loads/{id}/status`, `POST /loads/{id}/duplicate`, `GET/POST /loads/{id}/events` (check calls), `GET/POST/DELETE /loads/{id}/charges`, `GET/POST/DELETE /loads/{id}/pay-adjustments`, `GET /loads/{id}/warnings`, `GET /loads/export.csv`
- **documents:** `GET /loads/{id}/documents/{ratecon|driver-sheet|bol|invoice}.pdf`, `POST /loads/{id}/documents/{type}/email` (to, cc, message; logs a `load_events` row)
- **files:** `POST /files` (multipart: entity_type, entity_id, category), `GET /files?entity_type=&entity_id=`, `GET /files/{id}/url`, `DELETE /files/{id}`
- **accounting:** `GET /accounting/receivables?tab=`, `POST /invoices` (load_ids), `POST /invoices/{id}/void`, `POST /invoices/{id}/paid`, `POST /invoices/{id}/unpaid`, `GET /invoices/{id}.pdf`; `GET /accounting/driver-pay?driver_id=&from=&to=`, `POST /settlements/preview`, `POST /settlements`, `POST /settlements/{id}/reverse`, `GET /settlements/{id}.pdf`; `GET /accounting/carrier-pay`, `POST /carrier-bills`, `POST /carrier-bills/pay`, `POST /carrier-bills/{id}/unpay`
- **dashboard:** `GET /dashboard?from=&to=`
- **settings and audit** (admin): `GET/PATCH /settings`, `POST /settings/logo`, `GET /audit-log`
- `GET /health` for the load balancer and uptime checks

Errors use one shape: `{"detail": "readable message", "field_errors": {...}}`.

---

## 8. Documents (PDF)

Build from Jinja2 HTML with one shared stylesheet. Each document has the company logo and details, the document's footer note from settings, and a generated date. Use clean modern typography; do not imitate any other TMS's layout.

| Document | Recipient | Contents |
|---|---|---|
| Rate confirmation | Carrier | Load number, dispatcher name, phone and email, carrier, equipment, stops with location notes and reference numbers, dispatch notes, **carrier rate breakdown only**, terms footer, signature block ("Accepted by / driver name / cell / truck / trailer / date") |
| Driver load sheet | Company driver | Same as above but with the driver, truck and trailer, and **no customer dollar amounts** (show the pay basis, for example "$0.65/mi × 812 mi") |
| Bill of lading | Shipper and driver | BOL number (= load number), shipper, consignee, pickup and delivery dates, item lines (pieces, commodity, weight), reference and PO numbers, freight terms (prepaid, collect or third party, as a field on the load), signature lines for shipper, carrier and consignee |
| Invoice | Customer | Invoice number and date, due date from payment terms, bill-to, customer reference, stops, line haul, P/D, FSC, other customer charges, total, invoice note |
| Driver settlement | Driver | Period, each load with its basis and standard pay, additions, deductions, reimbursements, recurring items, net pay |
| Carrier payment summary | Internal | Paid bills: carrier, carrier invoice number, received date, amount, payment reference |

Emails go from the company's own domain (SES with verified domain, SPF and DKIM; document this in the README), with the PDF attached and the sender's email as Reply-To.

---

## 9. Frontend screens

**Layout:** a fixed left sidebar (CARGONEX wordmark, Dashboard, Dispatch Board, Loads Search, Accounting ▸ Receivables / Driver Pay / Carrier Pay, Lists ▸ Customers / Locations / Drivers / Trucks / Trailers / Carriers, Settings) and a top bar with the user's name, role and logout. Hide menu items the role cannot use. Use desktop-first dense tables that still work at 1280px. Edit records in **side drawers**, not popup windows. Use toast notifications, and empty, loading and error states on every page.

**Look:** professional and calm. A dark navy sidebar, white content area, one accent colour (amber or teal; pick one) and Inter or the system font. Each status has its own colour, chosen by you, shown both as a badge and as a legend on the board.

1. **Login.** Email and password, generic error, lockout message. Then a forced **Change password** page when required.
2. **Dashboard.** Tiles for the selected period (default this month): Revenue, Margin $, Margin %, Open loads, Delivered not invoiced (count and $), Unpaid invoices $. Hide the money tiles from Dispatchers. Add one simple bar chart of weekly revenue and margin, and a "Needs attention" list: loads with no check call in 4+ hours while on route, and expiring documents in the next 30 days.
3. **Dispatch board.** A table of all loads from pending to unloading and in yard. Columns: load number, status (inline dropdown that offers only allowed moves), customer, customer ref, origin city/state → destination city/state, pickup date, delivery date, driver/carrier and phone, truck, last check call. Add a search box, date range, status filter chips, and "New load" and "New pending load" buttons. Refetch every 30 seconds and on window focus. Hovering a row shows the last 3 check calls.
4. **Load form** (new and edit, one page, sections stacked):
   - Load info: customer picker (type-ahead with "+ add new" that opens the customer drawer without leaving the form), dispatcher, customer ref, equipment
   - Customer rate: flat or per mile, rate, P/D, FSC ($ or %), other charges table, **live total**
   - Assignment: Driver or Carrier toggle. For a driver: driver, truck, trailer, and pay override (optional). For a carrier: carrier, carrier rate block with live total. Show the **margin live** and the warnings banner here.
   - Stops: an ordered list of pickup and delivery cards. Add, remove and reorder. Each has a location picker, date, time window and notes.
   - Miles: loaded, empty, driver miles and hours (manual entry; see section 12)
   - Notes: dispatch, customer, internal
   - Sticky footer: Save, Save & Open documents, Cancel. Warn about unsaved changes on leaving.
5. **Load detail.** A header with number, status and key facts. Tabs: Overview, Documents (preview, download, email for each document), Files (drag-and-drop upload with a POD category), History (status changes, check calls, emails, all in one timeline, plus an "Add check call" form: city, state, note, late flag), Driver pay adjustments (Admin and Accounting only).
6. **Loads search.** All loads, with filters (date range by pickup or delivery, status, customer, driver, carrier, invoice status, text), sortable, paginated, **Export CSV**.
7. **Master lists.** One reusable list page (search, active filter, table) plus a drawer form per list. Add **Import CSV** with a downloadable template, row-level error report and a "valid rows imported / rows rejected" summary. Driver and fleet rows show a red or amber dot for expired or expiring documents.
8. **Accounting: Receivables, Driver Pay, Carrier Pay** as described in 6.5. Checkbox selection, a totals bar for the selected rows, PDF preview in a new tab, and confirm dialogs before Generate, Void, Reverse and Unpay.
9. **Settings** (admin): company profile and logo, numbering (next load and invoice number; can only be raised, never lowered), footer notes, carrier insurance rule, invoice date mode. **Users**: list, invite (shows the temporary password once), change role, deactivate, reset password. **Audit log**: filterable table.

Money inputs show dollars, but the frontend converts to and from cents in one place (`lib/money.ts`).

---

## 10. Demo data and demo script

`python -m app.cli seed-demo` (refuses to run unless `APP_ENV=demo` or `development`) creates:
- the company "CARGONEX Demo Freight"
- 3 users: admin@demo.cargonex, dispatch@demo.cargonex, accounts@demo.cargonex, with the passwords printed once
- 8 customers, 15 locations across US states, 6 drivers (one with an **expired medical card**, others with mixed pay types), 6 trucks (one plate expiring in 10 days), 6 trailers, 5 carriers (one with expired insurance)
- about 40 loads spread across the last 8 weeks in every status, with check calls, some invoiced and paid, one driver settlement and two carrier bills received

The demo must run this 5-minute script with no errors (write it as `docs/DEMO_SCRIPT.md`):
1. Log in as dispatch. Add a customer and two locations.
2. Create a 2-stop load and watch the total and margin update.
3. Assign the driver with the expired medical card. The warning shows; switch to another driver.
4. Open the driver load sheet PDF and email it.
5. Move the load Open → Dispatched → On Route (add a check call) → Delivered.
6. Upload a POD. Log in as accounts. Mark the load Completed, invoice it and open the invoice PDF.
7. Run driver pay with a $250 fuel-advance deduction and generate the settlement.
8. Show the dashboard numbers changing.

---

## 11. Deployment on AWS

Run **two separate environments**: `prod` (internal, real data) and `demo` (public for presentations, seeded fake data only). Never demo on prod.

Keep it simple for both:
- **EC2** (t3.small for demo, t3.medium for prod; Amazon Linux 2023 or Ubuntu 24.04) running `docker-compose.prod.yml`: Nginx (serves the built React app and proxies `/api` to the backend) plus the backend container.
- **Database:** prod uses **RDS PostgreSQL** (private subnet, automated backups kept for 7+ days, encryption on). Demo can use a Postgres container on the same EC2.
- **Files:** a private **S3** bucket per environment, with Block Public Access on, SSE-S3 encryption, and access through an EC2 instance role (no access keys on the server).
- **Email:** SES with a verified domain, SPF and DKIM.
- **HTTPS:** Let's Encrypt (certbot) in Nginx, or an ALB with an ACM certificate. Redirect HTTP to HTTPS.
- **Secrets:** AWS SSM Parameter Store (SecureString), loaded into the container environment at start-up. Use a different `JWT_SECRET` per environment.
- **Network (prod):** the security group allows 443 only from the office IP(s) or a VPN. The internal app must not be open to the whole internet. SSH is closed; use SSM Session Manager.
- `README.md` must have copy-paste steps: create the resources, set the parameters, `docker compose -f docker-compose.prod.yml up -d`, run `alembic upgrade head`, run `create-admin`, and how to restore a backup.
- Add a GitHub Actions workflow that runs backend tests, frontend type-check and build, and Vitest on every push. Deployment can stay manual (SSH-free: pull the image or code through SSM).

`.env.example` must list every variable: `APP_ENV, DATABASE_URL, JWT_SECRET, ACCESS_TOKEN_MINUTES, REFRESH_TOKEN_HOURS, FRONTEND_ORIGIN, COOKIE_DOMAIN, STORAGE_BACKEND (local|s3), S3_BUCKET, AWS_REGION, SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, MAIL_FROM, DOCS_ENABLED, GOOGLE_MAPS_API_KEY (optional)`.

---

## 12. Decisions already made (do not reopen them)

- **Single company and single database.** No `company_id` and no tenant logic.
- **Market: US.** Currency USD, miles, pounds, MC and DOT numbers. Keep units and currency in `company_settings` and `lib/money.ts`, so a later change is not a rewrite. Do not build IFTA, 1099s or QuickBooks.
- **Miles are entered by hand** in the MVP. If `GOOGLE_MAPS_API_KEY` is set, add a "Calculate" button that fills loaded miles from the Distance Matrix API across the stops in order. Without the key, hide the button.
- **No websockets.** The board polls every 30 seconds.
- **Out of scope for the MVP:** LTL, multi-leg loads, quick or batch invoice UI (the schema already allows batch), sales reps and commissions, factoring, customer portal, driver mobile app, IFTA, maintenance, CRM, load-board or ELD integrations, QuickBooks, e-signature, multi-office.

---

## 13. Build order (one phase per Copilot run)

Each phase ends with: tests pass, `docker compose up` works, the README is updated, then **stop and report**.

| Phase | Build | Acceptance checks |
|---|---|---|
| **0. Scaffold** | Folder structure, Docker Compose (db, backend, frontend with hot reload), FastAPI `/health`, Vite app showing a CARGONEX placeholder, Alembic set up, ruff + mypy, ESLint + Prettier, the CI workflow | `docker compose up` serves both; `/api/v1/health` returns ok; CI passes |
| **1. Auth and users** | Users, refresh tokens, audit log, login, refresh, logout, me, change password, lockout, CSRF header check, `create-admin` CLI, role dependency, frontend login, protected routes, app shell with role-aware sidebar, Users admin page | Tests: wrong password ×5 locks the account; dispatcher gets 403 on `/users`; a missing CSRF header gets 403; a refresh token cannot be reused after rotation; a must-change-password user is blocked until they change it |
| **2. Settings and master lists** | Company settings and logo, the 6 lists with CRUD, search, active filter, CSV import and template, recurring driver items, expiry dots | CSV import of 50 customers with 3 bad rows imports 47 and reports the 3; Accounting cannot edit lists |
| **3. Loads and rates** | Load, stop, charge and event models; `rates.py`; `status.py`; numbering; load form with live totals and margin; pending vs active; duplicate; warnings endpoint; optimistic locking | The `rates.py` tests in 6.1 pass; numbers are sequential with no gaps under 20 concurrent creates; a pending load has no number until opened; a stale `version` returns 409; an invalid status move returns 409 |
| **4. Dispatch board and load detail** | Board with inline status, filters, polling and hover check calls; load detail tabs; check calls; history timeline; file upload (local storage) with POD category | The demo script's steps 1–5 work by hand, except PDFs and email |
| **5. Documents and email** | Jinja2 templates, WeasyPrint, the 4 load documents, email with attachment and logging, S3 storage backend | The rate-visibility test in 6.8 passes; email without SMTP config logs instead of crashing |
| **6. Accounting** | Receivables tabs, invoicing, void, paid and unpaid; driver pay with adjustments, recurring items, generate and reverse; carrier bills, aging, pay and unpay; settlement and payment PDFs | The $1,690 settlement test passes; a load cannot be invoiced twice; reversing a settlement frees its loads; void keeps the invoice number unused |
| **7. Dashboard and search** | Dashboard tiles, chart, needs-attention list, loads search, CSV export | Dashboard totals match a hand-calculated sum over the seed data (write it as a test) |
| **8. Demo, deploy, harden** | `seed-demo`, `docs/DEMO_SCRIPT.md`, `docker-compose.prod.yml`, Nginx config with headers and rate limit, AWS README, optional admin TOTP | The full demo script runs on a fresh `seed-demo` database; `DOCS_ENABLED=false` hides `/docs`; the security headers are present (check with curl) |

## 14. Code quality rules

- Put all money and status logic in `services/rates.py` and `services/status.py`. Routers call them and never do maths themselves.
- Every money formula and permission rule has a test. Do not chase coverage numbers beyond that.
- Type everything: TypeScript `strict`, and mypy on the backend.
- Write short functions with clear names. Comment why, not what.
- Use one database transaction per request. Number assignment and Generate actions must be atomic.
- When you finish a phase, list: files added, decisions you made, anything stubbed, and the commands to verify.
