# BookEasy

[![Tests](https://github.com/mahadsheikh644-ui/bookeasy/actions/workflows/ci.yml/badge.svg)](https://github.com/mahadsheikh644-ui/bookeasy/actions/workflows/ci.yml)

**Online booking for salons, clinics and other appointment businesses.**
Customers pick a service, a person and a time, and get an SMS and email confirmation plus a
reminder before the visit. The team sees the day's bookings on a dashboard, so there are fewer
"is 4 pm free?" calls and messages.

![Choosing a time](docs/booking.jpg)

*The booking page for the built-in demo salon. Ayesha's Mondays are greyed out (her day off);
missing times are already booked.*

## What it does

**For customers**
- Book in four steps (service, staff member or "anyone available", day and time, name and number).
  No account needed.
- Only real free times are shown: inside working hours, around lunch breaks, holidays and other
  bookings, with minimum notice and a booking window.
- Confirmation by SMS and email with a private link to view or cancel (online cancellation closes
  a set number of hours before).
- A reminder the day before (skipped for last-minute bookings, which just got their confirmation).

**For the business**
- A dashboard of the day's appointments, with takings, upcoming bookings and the no-show rate.
  Mark each visit done, no-show or cancelled in one click.
- Settings in the Django admin: services and prices, staff and what each one does, weekly hours
  with breaks, time off, and booking rules (slot length, notice, cancellation cutoff, reminder time).
- "Anyone available" gives the booking to whoever has the fewest appointments that day.

![Confirmation](docs/confirmation.jpg)
![Staff dashboard](docs/dashboard.jpg)

## How it works

| Part | Where |
|---|---|
| Data model: business, services, staff, hours, time off, appointments | `booking/models.py` |
| Free-time calculation | `booking/availability.py` |
| Booking and cancelling (double-booking protection) | `booking/services.py` |
| SMS (Twilio) and email messages, reminders | `booking/notifications.py` |
| Pages | `booking/views.py`, `booking/templates/` |
| Reminder worker, demo data, owner account | `booking/management/commands/` |

**Design choices**

- **Server-rendered pages with HTMX.** Every step of the booking is a query parameter
  (`/book/?service=1&staff=any&date=…&start=…`). The page works without JavaScript, the back
  button works, and links can be shared. HTMX only swaps the booking panel, so it feels like an app
  with almost no JavaScript.
- **No double bookings.** The availability check and the insert run in one transaction. PostgreSQL
  locks the staff member's row; SQLite takes the write lock at the start of the transaction. Two
  people clicking the same time at once: one gets it, the other sees "that time was just taken".
- **Messages never block a booking.** Confirmations are sent after the booking is saved
  (`on_commit`). If the SMS gateway is down, the booking still stands and the error is logged.
- **Reminders can't double-send.** Each reminder is claimed with a conditional update before
  sending, so it's safe to run several workers or rerun the job.
- **Times are stored in UTC** and shown in the business's time zone (`TIME_ZONE`, default
  Asia/Karachi).

## Run it

### With Docker (PostgreSQL, web app and reminder worker)

```bash
python3 scripts/init_env.py      # creates .env with random secrets and prints the owner login
docker compose up -d --build --wait
```

### Without Docker (SQLite)

```bash
python -m venv .venv
.venv/Scripts/activate            # Windows; on Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
python scripts/init_env.py        # then set DEBUG=true in .env for local development
python manage.py migrate
python manage.py ensure_admin     # owner account from .env
python manage.py seed_demo        # optional: the demo salon
python manage.py runserver 8001
```

| Page | Address |
|---|---|
| Booking page | http://localhost:8001/book/ |
| Staff dashboard (owner login from `.env`) | http://localhost:8001/dashboard/ |
| Settings (services, staff, hours) | http://localhost:8001/admin/ |

Reminders: Docker runs the worker for you. Without Docker, run
`python manage.py send_reminders` from cron or Task Scheduler, or
`python manage.py send_reminders --loop 300` in a terminal.

**Real SMS and email.** By default both are printed to the log. For real email, fill in the `EMAIL_*`
settings in `.env` (any SMTP service, e.g. Gmail with an app password). For real SMS, set
`SMS_BACKEND=twilio` and the three `TWILIO_*` values.

## Test it

```bash
pytest
```

34 tests cover:
- free times: working blocks, breaks, existing bookings, cancellations, time off, notice,
  booking window, days off, "anyone", inactive staff and services
- double booking and the "anyone available" assignment
- confirmations, and a failing SMS gateway not losing the booking
- cancellation rules, and reminders being sent exactly once and not right after a last-minute booking
- the full booking flow through the pages, including HTMX
- dashboard access and status changes

GitHub Actions runs them, then starts the full Docker stack and runs Django's production checks.

## Limits and next steps

- One business per installation (a separate install per client keeps their data apart).
- Payments are taken at the shop; online deposits (e.g. JazzCash, Stripe) would cut no-shows further.
- Possible additions: rescheduling from the customer's link, WhatsApp messages, Google Calendar sync for staff.

## Want this for your business?

I can set it up with your own services, prices, staff and opening hours. Customers book from a link you
can share on Instagram or WhatsApp, and the reminders go out on their own.
