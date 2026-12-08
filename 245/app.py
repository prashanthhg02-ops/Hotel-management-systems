import os
import sqlite3
from datetime import date
from pathlib import Path

from flask import Flask, flash, g, redirect, render_template, request, url_for


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("HOTEL_SECRET_KEY", "local-development-key"),
        DATABASE=os.environ.get(
            "HOTEL_DATABASE", os.path.join(app.instance_path, "hotel.db")
        ),
    )
    if test_config:
        app.config.update(test_config)

    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    if app.config["DATABASE"] != ":memory:":
        Path(app.config["DATABASE"]).parent.mkdir(parents=True, exist_ok=True)

    def get_db():
        if "db" not in g:
            g.db = sqlite3.connect(app.config["DATABASE"])
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys = ON")
        return g.db

    @app.teardown_appcontext
    def close_db(_error=None):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    def init_db():
        get_db().executescript(
            """
            CREATE TABLE IF NOT EXISTS rooms (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                number TEXT NOT NULL UNIQUE,
                room_type TEXT NOT NULL,
                rate REAL NOT NULL CHECK (rate > 0),
                status TEXT NOT NULL DEFAULT 'available'
                    CHECK (status IN ('available', 'maintenance'))
            );
            CREATE TABLE IF NOT EXISTS guests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL,
                phone TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS reservations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guest_id INTEGER NOT NULL REFERENCES guests(id),
                room_id INTEGER NOT NULL REFERENCES rooms(id),
                check_in TEXT NOT NULL,
                check_out TEXT NOT NULL,
                total REAL NOT NULL CHECK (total > 0),
                status TEXT NOT NULL DEFAULT 'reserved'
                    CHECK (status IN ('reserved', 'checked_in', 'checked_out', 'cancelled')),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                CHECK (check_out > check_in)
            );
            CREATE TABLE IF NOT EXISTS payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                reservation_id INTEGER NOT NULL REFERENCES reservations(id),
                amount REAL NOT NULL CHECK (amount > 0),
                method TEXT NOT NULL,
                paid_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        get_db().commit()

    @app.template_filter("money")
    def money(value):
        return f"${value:,.2f}"

    @app.get("/")
    def dashboard():
        db = get_db()
        rooms = db.execute("SELECT * FROM rooms ORDER BY number").fetchall()
        guests = db.execute("SELECT * FROM guests ORDER BY name").fetchall()
        reservations = db.execute(
            """
            SELECT r.*, g.name AS guest_name, rm.number AS room_number,
                   rm.room_type, rm.rate,
                   COALESCE(SUM(p.amount), 0) AS paid
            FROM reservations r
            JOIN guests g ON g.id = r.guest_id
            JOIN rooms rm ON rm.id = r.room_id
            LEFT JOIN payments p ON p.reservation_id = r.id
            GROUP BY r.id
            ORDER BY r.check_in DESC, r.id DESC
            """
        ).fetchall()
        stats = {
            "rooms": len(rooms),
            "available": db.execute(
                """
                SELECT COUNT(*) FROM rooms rm
                WHERE rm.status = 'available'
                  AND NOT EXISTS (
                    SELECT 1 FROM reservations r
                    WHERE r.room_id = rm.id
                      AND r.status IN ('reserved', 'checked_in')
                      AND r.check_in <= ? AND r.check_out > ?
                  )
                """,
                (date.today().isoformat(), date.today().isoformat()),
            ).fetchone()[0],
            "guests": len(guests),
            "active": sum(
                reservation["status"] in ("reserved", "checked_in")
                for reservation in reservations
            ),
        }
        return render_template(
            "index.html", rooms=rooms, guests=guests,
            reservations=reservations, stats=stats, today=date.today().isoformat()
        )

    @app.post("/rooms")
    def add_room():
        number = request.form.get("number", "").strip()
        room_type = request.form.get("room_type", "").strip()
        try:
            rate = float(request.form.get("rate", ""))
            if not number or not room_type or rate <= 0:
                raise ValueError
            get_db().execute(
                "INSERT INTO rooms (number, room_type, rate) VALUES (?, ?, ?)",
                (number, room_type, rate),
            )
            get_db().commit()
            flash(f"Room {number} added.", "success")
        except ValueError:
            flash("Enter a room number, room type, and a rate greater than zero.", "error")
        except sqlite3.IntegrityError:
            flash("That room number already exists.", "error")
        return redirect(url_for("dashboard"))

    @app.post("/rooms/<int:room_id>/maintenance")
    def toggle_room_maintenance(room_id):
        db = get_db()
        room = db.execute(
            "SELECT status, number FROM rooms WHERE id = ?", (room_id,)
        ).fetchone()
        if room is None:
            flash("Room not found.", "error")
        elif room["status"] == "available":
            has_upcoming_stay = db.execute(
                """
                SELECT 1 FROM reservations
                WHERE room_id = ? AND status IN ('reserved', 'checked_in')
                  AND check_out > ?
                """,
                (room_id, date.today().isoformat()),
            ).fetchone()
            if has_upcoming_stay:
                flash("A room with an upcoming reservation cannot be marked for maintenance.", "error")
            else:
                db.execute(
                    "UPDATE rooms SET status = 'maintenance' WHERE id = ?", (room_id,)
                )
                db.commit()
                flash(f"Room {room['number']} marked for maintenance.", "success")
        else:
            db.execute("UPDATE rooms SET status = 'available' WHERE id = ?", (room_id,))
            db.commit()
            flash(f"Room {room['number']} is available for booking.", "success")
        return redirect(url_for("dashboard"))

    @app.post("/guests")
    def add_guest():
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip()
        phone = request.form.get("phone", "").strip()
        if not name or not email or not phone:
            flash("Enter the guest's name, email, and phone number.", "error")
        else:
            get_db().execute(
                "INSERT INTO guests (name, email, phone) VALUES (?, ?, ?)",
                (name, email, phone),
            )
            get_db().commit()
            flash(f"Guest {name} added.", "success")
        return redirect(url_for("dashboard"))

    @app.post("/reservations")
    def add_reservation():
        db = get_db()
        try:
            guest_id = int(request.form.get("guest_id", ""))
            room_id = int(request.form.get("room_id", ""))
            check_in = date.fromisoformat(request.form.get("check_in", ""))
            check_out = date.fromisoformat(request.form.get("check_out", ""))
            if check_out <= check_in or check_in < date.today():
                raise ValueError

            room = db.execute(
                "SELECT rate, status FROM rooms WHERE id = ?", (room_id,)
            ).fetchone()
            guest_exists = db.execute(
                "SELECT 1 FROM guests WHERE id = ?", (guest_id,)
            ).fetchone()
            if room is None or guest_exists is None:
                raise ValueError
            if room["status"] != "available":
                flash("This room is marked for maintenance.", "error")
                return redirect(url_for("dashboard"))

            conflict = db.execute(
                """
                SELECT 1 FROM reservations
                WHERE room_id = ?
                  AND status IN ('reserved', 'checked_in')
                  AND check_in < ? AND check_out > ?
                """,
                (room_id, check_out.isoformat(), check_in.isoformat()),
            ).fetchone()
            if conflict:
                flash("That room is already booked for some of those dates.", "error")
                return redirect(url_for("dashboard"))

            total = (check_out - check_in).days * room["rate"]
            db.execute(
                """
                INSERT INTO reservations (guest_id, room_id, check_in, check_out, total)
                VALUES (?, ?, ?, ?, ?)
                """,
                (guest_id, room_id, check_in.isoformat(), check_out.isoformat(), total),
            )
            db.commit()
            flash("Reservation created.", "success")
        except (ValueError, TypeError):
            flash("Enter a valid guest, room, and future date range.", "error")
        return redirect(url_for("dashboard"))

    @app.post("/reservations/<int:reservation_id>/<action>")
    def update_reservation(reservation_id, action):
        db = get_db()
        reservation = db.execute(
            "SELECT status FROM reservations WHERE id = ?", (reservation_id,)
        ).fetchone()
        allowed = {
            "check-in": ("reserved", "checked_in"),
            "check-out": ("checked_in", "checked_out"),
            "cancel": ("reserved", "cancelled"),
        }
        if action not in allowed:
            flash("Unknown reservation action.", "error")
        elif reservation is None or reservation["status"] != allowed[action][0]:
            flash("This reservation cannot be changed to that status.", "error")
        else:
            db.execute(
                "UPDATE reservations SET status = ? WHERE id = ?",
                (allowed[action][1], reservation_id),
            )
            db.commit()
            flash("Reservation updated.", "success")
        return redirect(url_for("dashboard"))

    @app.post("/reservations/<int:reservation_id>/payments")
    def add_payment(reservation_id):
        db = get_db()
        try:
            amount = round(float(request.form.get("amount", "")), 2)
            method = request.form.get("method", "").strip()
            reservation = db.execute(
                """
                SELECT r.total, r.status, COALESCE(SUM(p.amount), 0) AS paid
                FROM reservations r
                LEFT JOIN payments p ON p.reservation_id = r.id
                WHERE r.id = ? GROUP BY r.id
                """,
                (reservation_id,),
            ).fetchone()
            if (
                reservation is None
                or reservation["status"] == "cancelled"
                or amount <= 0
                or not method
                or amount > round(reservation["total"] - reservation["paid"], 2)
            ):
                raise ValueError
            db.execute(
                "INSERT INTO payments (reservation_id, amount, method) VALUES (?, ?, ?)",
                (reservation_id, amount, method),
            )
            db.commit()
            flash("Payment recorded.", "success")
        except (ValueError, TypeError):
            flash("Enter a valid payment amount no greater than the outstanding balance.", "error")
        return redirect(url_for("dashboard"))

    with app.app_context():
        init_db()

    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
