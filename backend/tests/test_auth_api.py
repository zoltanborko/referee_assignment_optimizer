"""Authentication, authorization, account, and publication API tests."""

from unittest.mock import patch
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from services.auth_service import authenticate
from services.match_pool_service import create_match_pool
from test_support import IsolatedDatabaseTestCase


class AuthApiTests(IsolatedDatabaseTestCase):
    def post_json(self, path, payload):
        return self.client.post(
            path,
            json=payload,
            headers={"X-CSRF-Token": self.get_csrf()},
        )

    def put_json(self, path, payload):
        return self.client.put(
            path,
            json=payload,
            headers={"X-CSRF-Token": self.get_csrf()},
        )

    def test_login_and_required_first_password_change(self):
        self.assertEqual(self.client.get("/users").status_code, 401)
        self.assertEqual(self.login("admin", "wrong").status_code, 401)

        response = self.login("admin", "admin")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["user"]["must_change_password"])
        self.assertEqual(self.client.get("/users").status_code, 403)
        self.assertTrue(self.client.get("/auth/me").get_json()["user"]["must_change_password"])

        response = self.change_password("admin")
        self.assertEqual(response.status_code, 200)
        users = self.client.get("/users")
        self.assertEqual(users.status_code, 200)
        self.assertNotIn("password_hash", users.get_data(as_text=True))

    def test_mutating_requests_require_csrf(self):
        response = self.client.post(
            "/auth/login", json={"username": "admin", "password": "admin"}
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("CSRF", response.get_json()["error"])

    def test_sender_is_limited_to_owned_uploads_and_sender_permissions(self):
        self.login("admin", "admin")
        self.change_password("admin")
        response = self.post_json("/users", {"username": "sender.one", "role": "sender"})
        self.assertEqual(response.status_code, 201)
        response = self.post_json("/users", {"username": "sender.two", "role": "sender"})
        self.assertEqual(response.status_code, 201)
        users = self.client.get("/users").get_json()["users"]
        sender_one = next(user for user in users if user["username"] == "sender.one")
        sender_two = next(user for user in users if user["username"] == "sender.two")

        create_match_pool([self.make_match(90001, "2040-01-01")], created_by=sender_one["user_id"])
        create_match_pool([self.make_match(90002, "2040-01-02")], created_by=sender_two["user_id"])

        self.post_json("/auth/logout", {})
        self.assertEqual(self.login("sender.one", "sender.one").status_code, 200)
        self.assertEqual(self.client.get("/matches").status_code, 403)
        self.assertEqual(self.change_password("sender.one").status_code, 200)
        matches = self.client.get("/matches").get_json()["matches"]
        self.assertEqual([match["id"] for match in matches], [90001])
        self.assertEqual(self.client.get("/users").status_code, 403)
        self.assertEqual(self.client.get("/referees").status_code, 200)

    def test_referee_can_edit_only_allowed_own_fields(self):
        referee_id = self.referee["id"]
        self.assertEqual(self.login(referee_id, referee_id).status_code, 200)
        self.assertEqual(self.client.get("/me/matches").status_code, 403)
        self.assertEqual(self.change_password(referee_id).status_code, 200)
        self.assertEqual(self.client.get("/me/matches").status_code, 200)
        self.assertEqual(self.client.get("/referees").status_code, 403)

        forbidden = self.put_json("/me/referee", {"name": "Másik név"})
        self.assertEqual(forbidden.status_code, 400)
        allowed = self.put_json(
            "/me/referee",
            {"residence": "Tesztváros", "has_car": True, "banned_teams": ["Teszt FC"]},
        )
        self.assertEqual(allowed.status_code, 200, allowed.get_json())
        self.assertEqual(allowed.get_json()["referee"]["residence"], "Tesztváros")

        today = datetime.now(ZoneInfo("Europe/Budapest")).date()
        too_late = (today + timedelta(days=4)).isoformat()
        self.assertEqual(self.put_json("/me/referee", {"unavailable_dates": [too_late]}).status_code, 400)
        eligible = (today + timedelta(days=5)).isoformat()
        self.assertEqual(self.put_json("/me/referee", {"unavailable_dates": [eligible]}).status_code, 200)

    def test_admin_can_create_reset_and_disable_non_referee_accounts(self):
        self.assertEqual(self.login("admin", "admin").status_code, 200)
        self.change_password("admin")
        response = self.post_json("/users", {"username": "new.sender", "role": "sender"})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()["initial_password"], "new.sender")
        user = next(
            item for item in self.client.get("/users").get_json()["users"]
            if item["username"] == "new.sender"
        )
        response = self.post_json(
            f"/users/{user['user_id']}/reset-password",
            {"temporary_password": "Temporary123"},
        )
        self.assertEqual(response.status_code, 200)
        account = authenticate("new.sender", "Temporary123")
        self.assertIsNotNone(account)
        self.assertTrue(account["must_change_password"])
        self.assertEqual(
            self.put_json(f"/users/{user['user_id']}/active", {"active": False}).status_code,
            200,
        )
        self.assertIsNone(authenticate("new.sender", "Temporary123"))

    def test_assignment_draft_is_private_until_finalized(self):
        self.login("admin", "admin")
        self.change_password("admin")
        referee = self.referee
        match = self.make_match(91001, "2040-02-01")
        match["referee"] = {"id": referee["id"], "name": referee["name"]}
        match["assistant"] = []
        upload_id = create_match_pool([self.make_match(91001, "2040-02-01")])

        with patch("services.assigner_service._assign_matches_for_date") as assign_date:
            assign_date.return_value = {
                "success": True,
                "partial": False,
                "capacity_sufficient": True,
                "assignments": [],
                "missing_matches": [],
                "missing_match_ids": [],
                "unused_referees": [],
                "matches": [match],
                "total_travel_distance": 12.5,
            }
            response = self.post_json(f"/uploads/{upload_id}/assign", {})
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(response.get_json()["assignment"]["assigned_count"], 1)

        self.post_json("/auth/logout", {})
        self.assertEqual(self.login(referee["id"], referee["id"]).status_code, 200)
        self.change_password(referee["id"])
        self.assertEqual(self.client.get("/me/matches").get_json()["matches"], [])

        self.post_json("/auth/logout", {})
        self.assertEqual(self.login("admin", "ChangedPass123").status_code, 200)
        self.assertEqual(self.post_json(f"/uploads/{upload_id}/finalize", {}).status_code, 200)

        self.post_json("/auth/logout", {})
        self.assertEqual(self.login(referee["id"], "ChangedPass123").status_code, 200)
        visible = self.client.get("/me/matches").get_json()["matches"]
        self.assertEqual([assigned["id"] for assigned in visible], [91001])
