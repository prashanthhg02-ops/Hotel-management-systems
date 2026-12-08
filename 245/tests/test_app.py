import tempfile
import unittest
from pathlib import Path

from app import create_app


class HotelManagementTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        database = str(Path(self.temp_dir.name) / "hotel-test.db")
        self.app = create_app(
            {"TESTING": True, "DATABASE": database, "SECRET_KEY": "test-key"}
        )
        self.client = self.app.test_client()
        self._add_room()
        self._add_guest("Avery Stone")
        self._add_guest("Jordan Lee")

    def tearDown(self):
        self.temp_dir.cleanup()

    def _add_room(self):
        self.client.post(
            "/rooms",
            data={"number": "204", "room_type": "Deluxe", "rate": "120"},
        )

    def _add_guest(self, name):
        self.client.post(
            "/guests",
            data={"name": name, "email": "guest@example.com", "phone": "555-0100"},
        )

    def _reserve(self, guest_id, check_in, check_out):
        return self.client.post(
            "/reservations",
            data={
                "guest_id": guest_id,
                "room_id": "1",
                "check_in": check_in,
                "check_out": check_out,
            },
            follow_redirects=True,
        )

    def test_overlapping_stays_are_rejected_but_adjacent_stays_are_allowed(self):
        self._reserve("1", "2099-06-01", "2099-06-04")
        conflict = self._reserve("2", "2099-06-03", "2099-06-05")
        self.assertIn(b"already booked", conflict.data)

        adjacent = self._reserve("2", "2099-06-04", "2099-06-06")
        self.assertIn(b"Reservation created.", adjacent.data)

    def test_payments_cannot_exceed_reservation_total(self):
        self._reserve("1", "2099-07-01", "2099-07-03")
        too_much = self.client.post(
            "/reservations/1/payments",
            data={"amount": "240.01", "method": "Card"},
            follow_redirects=True,
        )
        self.assertIn(b"no greater than the outstanding balance", too_much.data)

        accepted = self.client.post(
            "/reservations/1/payments",
            data={"amount": "120", "method": "Card"},
            follow_redirects=True,
        )
        self.assertIn(b"Payment recorded.", accepted.data)
        self.assertIn(b"$120.00", accepted.data)


if __name__ == "__main__":
    unittest.main()
