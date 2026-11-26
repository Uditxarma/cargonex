# CARGONEX: 5-minute demo script

Run this on a **demo** instance only, never on production data.

## Before the demo

```bash
cd backend
APP_ENV=demo .venv/bin/python -m app.cli seed-demo   # or APP_ENV=development locally
```

It prints three logins once. Save them:

| Login | Role |
|---|---|
| `dispatch@demo.cargonex` | Dispatcher |
| `accounts@demo.cargonex` | Accounting |
| `admin@demo.cargonex` | Admin |

The seed creates the company **CARGONEX Demo Freight**, 8 customers, 15 locations, 6 drivers,
6 trucks, 6 trailers, 5 carriers and 40 loads over the last 8 weeks. Things the script relies on:

- **Marcus Bell** is a driver whose **medical card has expired**.
- **Lena Fischer** and **truck 106** are free: no warnings.
- **Truck 104**'s plate expires in 10 days. It shows on the dashboard.
- **Granite State Hauling** is a carrier with **expired insurance**. Assigning it is blocked.
- Load **#1022** is On Route with no check call for 6 hours ("Needs attention").

Open two browser windows, one normal and one private, so you can switch users quickly.

## The script

1. **Log in as `dispatch@demo.cargonex`.** Open **Lists → Customers → New** and add
   *Riverbend Market Co.* (Memphis, TN, terms 30 days). Under **Lists → Locations** add two locations:
   *Riverbend Warehouse*, Memphis TN, and *Ozark Fresh DC*, Springfield MO.
2. Open **Dispatch Board → New load**. Choose customer *Riverbend Market Co.*. Enter a flat rate of
   $2,400, P/D $0 and an 18% FSC. Add a pickup at *Riverbend Warehouse* (today) and a delivery at
   *Ozark Fresh DC* (tomorrow). Enter loaded miles 285. **The total updates as you type ($2,832.00).**
3. Under **Assignment**, choose **Driver**, then **Marcus Bell**. **A warning shows that his medical
   card has expired.** Switch to **Lena Fischer**, truck **106** and trailer **5306**. The warning
   disappears and the **margin updates live**. Save.
4. On the load page, open **Documents → Driver load sheet**. Show the PDF: driver pay basis only,
   no customer dollar amounts. Then **Email** it to any address. Without SMTP set up, the email is
   logged and shows in the load's **History**.
5. Move the load **Open → Dispatched → On Route** with the status dropdown. On the **History** tab,
   **add a check call** (Little Rock, AR, "On schedule"). Then move it to **Delivered**. It leaves
   the board.
6. On the **Files** tab, drag a PDF or photo in as a **POD**. **Log in as `accounts@demo.cargonex`.**
   Open the load and mark it **Completed**. Go to **Accounting → Receivables → Completed**, tick it
   and click **Invoice**. The invoice PDF opens with the next invoice number.
7. Go to **Accounting → Driver Pay**. Pick **Lena Fischer** and this week's dates. On her new load
   add a **$250.00 deduction, "Fuel advance"**. Preview the settlement, then **Generate**.
8. Open the **Dashboard** (this month). Revenue, Margin and "Delivered not invoiced" now include the
   new load. "Unpaid invoices" includes the new invoice. Point out "Needs attention" (load #1022,
   Marcus Bell's medical card, truck 104's plate and Granite State Hauling's insurance).

## Reset

Seed a fresh demo database: drop it, run `alembic upgrade head`, then `seed-demo`.
`seed-demo` never deletes anything, and it refuses to run on a database that already has
loads unless you pass `--force`.
