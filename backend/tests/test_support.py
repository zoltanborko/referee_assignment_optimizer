"""Shared fixtures for isolated backend tests."""

import sys
import tempfile
import unittest
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import app
from services import database
from services.referee_service import add_referee
from services.ref_pool_service import set_ref_pool


class IsolatedDatabaseTestCase(unittest.TestCase):
    """Give each test a clean SQLite database and known test accounts."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(prefix="referee-test-")
        # Use a fresh database and reset the initialization cache.
        database.DATABASE_PATH = Path(self.temp_dir.name) / "test.sqlite3"
        database._initialized = False
        database.initialize_database()

        self.referee = add_referee({
            "id": "REF-1",
            "name": "Teszt Játékvezető",
            "residence": "Debrecen",
            "cadre": "megye1",
            "has_car": True,
            "active": True,
            "banned_teams": [],
            "unavailable_dates": [],
        })
        set_ref_pool([self.referee["id"]])

        app.config.update(TESTING=True)
        self.client = app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()
        database._initialized = False

    def get_csrf(self):
        response = self.client.get("/auth/csrf")
        self.assertEqual(response.status_code, 200)
        return response.get_json()["csrf_token"]

    def login(self, username, password):
        csrf = self.get_csrf()
        response = self.client.post(
            "/auth/login",
            json={"username": username, "password": password},
            headers={"X-CSRF-Token": csrf},
        )
        return response

    def change_password(self, current_password, new_password="ChangedPass123"):
        csrf = self.get_csrf()
        return self.client.post(
            "/auth/change-password",
            json={
                "current_password": current_password,
                "new_password": new_password,
            },
            headers={"X-CSRF-Token": csrf},
        )

    @staticmethod
    def make_match(match_id=1, match_date="2040-01-01", **overrides):
        match = {
            "id": match_id,
            "date": match_date,
            "time": "10:00",
            "age_group": "U-14",
            "location": "Debrecen",
            "home_team": f"Hazai {match_id}",
            "away_team": f"Vendég {match_id}",
            "required_referees": 1,
            "required_cadre": "Megye 1",
        }
        match.update(overrides)
        return match
