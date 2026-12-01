"""Tests for referee profile validation, synchronization, and cancellation."""

from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from services.auth_service import authenticate
from services.referee_service import (
    add_referee,
    delete_referee,
    load_referees,
    update_own_referee,
    update_referee,
)
from test_support import IsolatedDatabaseTestCase


class RefereeServiceTests(IsolatedDatabaseTestCase):
    def new_profile(self, referee_id="REF-2", **overrides):
        profile = {
            "id": referee_id,
            "name": "Másik Játékvezető",
            "residence": "Debrecen",
            "cadre": "megye2",
            "has_car": False,
            "active": True,
            "banned_teams": [],
            "unavailable_dates": [],
        }
        profile.update(overrides)
        return profile

    def test_add_profile_creates_linked_referee_account(self):
        profile = add_referee(self.new_profile())
        self.assertEqual(profile["id"], "REF-2")
        account = authenticate("REF-2", "REF-2")
        self.assertIsNotNone(account)
        self.assertEqual(account["role"], "referee")
        self.assertTrue(account["must_change_password"])

    def test_new_profile_defaults_to_active(self):
        profile = add_referee(self.new_profile(active=None))
        self.assertTrue(profile["active"])
        self.assertIsNotNone(authenticate("REF-2", "REF-2"))

    def test_duplicate_referee_id_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Már létezik"):
            add_referee(self.new_profile(referee_id=self.referee["id"]))

    def test_profile_requires_id_and_name(self):
        with self.assertRaisesRegex(ValueError, "azonosító"):
            add_referee(self.new_profile(id=" "))
        with self.assertRaisesRegex(ValueError, "[Nn]év"):
            add_referee(self.new_profile(name=""))

    def test_profile_rejects_unknown_cadre_and_invalid_car_value(self):
        with self.assertRaisesRegex(ValueError, "keretkategória"):
            add_referee(self.new_profile(cadre="országos"))
        with self.assertRaisesRegex(ValueError, "autó mező"):
            add_referee(self.new_profile(has_car="igen"))

    def test_unavailable_dates_must_use_iso_format(self):
        with self.assertRaisesRegex(ValueError, "YYYY-MM-DD"):
            add_referee(self.new_profile(unavailable_dates=["2040.01.02"]))

    def test_admin_update_preserves_id_and_unavailable_dates(self):
        original = update_own_referee(
            self.referee["id"],
            {"unavailable_dates": [(datetime.now(ZoneInfo("Europe/Budapest")).date() + timedelta(days=10)).isoformat()]},
        )
        updated = update_referee(
            self.referee["id"],
            {"id": "CHANGED", "name": "Átnevezett", "residence": "Hajdúszoboszló"},
        )
        self.assertEqual(updated["id"], self.referee["id"])
        self.assertEqual(updated["name"], "Átnevezett")
        self.assertEqual(updated["residence"], "Hajdúszoboszló")
        self.assertEqual(updated["unavailable_dates"], original["unavailable_dates"])

    def test_referee_update_rejects_admin_only_fields(self):
        with self.assertRaisesRegex(ValueError, "[Cc]sak a lakóhely"):
            update_own_referee(self.referee["id"], {"name": "Másik név"})

    def test_referee_cannot_add_cancellation_less_than_five_days_ahead(self):
        class FrozenDateTime(datetime):
            @classmethod
            def now(cls, tz=None):
                fixed = cls(2042, 5, 1, 12, 0, 0)
                return fixed.replace(tzinfo=tz) if tz else fixed

        with patch("services.referee_service.datetime", FrozenDateTime):
            with self.assertRaisesRegex(ValueError, "5 nappal"):
                update_own_referee(self.referee["id"], {"unavailable_dates": ["2042-05-05"]})
            updated = update_own_referee(
                self.referee["id"], {"unavailable_dates": ["2042-05-06"]}
            )
        self.assertIn("2042-05-06", updated["unavailable_dates"])

    def test_delete_removes_profile_and_deactivates_linked_account(self):
        referee_id = self.referee["id"]
        self.assertTrue(delete_referee(referee_id))
        self.assertFalse(any(item["id"] == referee_id for item in load_referees()))
        self.assertIsNone(authenticate(referee_id, referee_id))
        self.assertFalse(delete_referee(referee_id))

