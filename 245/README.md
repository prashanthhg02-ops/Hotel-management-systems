# Harbor House Hotel Management

A lightweight hotel front-desk application built with Flask and SQLite. It manages rooms, guests, reservations, check-in/check-out, and reservation payments.

## Run locally

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000. The SQLite database is created automatically at `instance/hotel.db`.

To use a different database file, set `HOTEL_DATABASE` to its path. To set a non-development Flask secret, set `HOTEL_SECRET_KEY`.

## Database

- `rooms`: unique room number, type, nightly rate, and maintenance/availability status.
- `guests`: guest contact details.
- `reservations`: guest and room references, stay dates, snapshotted total, and stay status.
- `payments`: payment amount and method associated with a reservation.

Reservation dates use a check-in-inclusive/check-out-exclusive range. Creating a reservation checks for overlapping active stays, and the total is calculated from the room's rate at booking time.

## Scope and deployment

This is a local starter app, not a production-ready property management system. It has no login, role permissions, CSRF protection, or production server configuration. Configure those before exposing it to a network or using it for real guest data.
