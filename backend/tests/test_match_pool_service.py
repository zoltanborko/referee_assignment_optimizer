"""Tests for upload persistence, assignment versions, and notifications."""

from services.database import connect
from services.match_pool_service import (
    create_assignment_draft,
    create_match_pool,
    delete_upload,
    finalize_upload,
    get_upload,
    list_notifications,
    load_upload_matches,
    load_referee_matches,
)
from services.referee_service import update_own_referee
from test_support import IsolatedDatabaseTestCase


class MatchPoolServiceTests(IsolatedDatabaseTestCase):
    def create_upload(self, match_date="2040-01-01", owner_id=1):
        match = self.make_match(100, match_date)
        upload_id = create_match_pool(
            [match],
            created_by=owner_id,
            source_filename="matches.xlsx",
            source_file=b"workbook bytes",
        )
        return upload_id, match

    def assigned_match(self, match):
        assigned = dict(match)
        assigned["referee"] = {"id": self.referee["id"], "name": self.referee["name"]}
        assigned["assistant"] = []
        return assigned

    def save_draft(self, upload_id, match, distance=12.5):
        date_matches = {match["date"]: [self.assigned_match(match)]}
        summary = {
            "success": True,
            "partial": False,
            "capacity_sufficient": True,
            "total_travel_distance": distance,
        }
        return create_assignment_draft(upload_id, date_matches, summary)

    def test_upload_stores_source_file_owner_and_matches(self):
        upload_id, _ = self.create_upload()
        upload = get_upload(upload_id)
        self.assertEqual(upload["source_filename"], "matches.xlsx")
        self.assertTrue(upload["has_source_file"])
        self.assertEqual(upload["created_by"], 1)

    def test_upload_lookup_can_be_limited_to_owner(self):
        upload_id, _ = self.create_upload(owner_id=1)
        self.assertIsNone(get_upload(upload_id, owner_id=999))
        self.assertIsNotNone(get_upload(upload_id, owner_id=1))

    def test_duplicate_date_rejects_the_whole_second_upload(self):
        self.create_upload("2040-01-01")
        with self.assertRaisesRegex(ValueError, "Már van feltöltés"):
            self.create_upload("2040-01-01", owner_id=2)
        with connect() as connection:
            count = connection.execute("SELECT COUNT(*) FROM uploads").fetchone()[0]
        self.assertEqual(count, 1)

    def test_upload_requires_iso_date(self):
        with self.assertRaisesRegex(ValueError, "YYYY-MM-DD"):
            self.create_upload("01.01.2040")

    def test_draft_is_persisted_and_read_before_base_match(self):
        upload_id, match = self.create_upload()
        version_id = self.save_draft(upload_id, match)
        upload = get_upload(upload_id)
        self.assertEqual(upload["draft"]["version_id"], version_id)
        visible_match = load_upload_matches(upload_id)[0]
        self.assertEqual(visible_match["referee"]["id"], self.referee["id"])

    def test_new_draft_supersedes_previous_draft(self):
        upload_id, match = self.create_upload()
        first = self.save_draft(upload_id, match, distance=10)
        second = self.save_draft(upload_id, match, distance=8)
        with connect() as connection:
            statuses = {
                row["version_id"]: row["status"]
                for row in connection.execute(
                    "SELECT version_id, status FROM assignment_versions WHERE upload_id = ?",
                    (upload_id,),
                )
            }
        self.assertEqual(statuses[first], "superseded")
        self.assertEqual(statuses[second], "draft")

    def test_finalized_assignment_is_visible_to_assigned_referee(self):
        upload_id, match = self.create_upload()
        self.save_draft(upload_id, match)
        upload, error = finalize_upload(upload_id)
        self.assertIsNone(error)
        self.assertEqual(upload["status"], "finalized")
        self.assertEqual(len(load_referee_matches(self.referee["id"])), 1)

    def test_unpublished_draft_is_not_visible_to_referee(self):
        upload_id, match = self.create_upload()
        self.save_draft(upload_id, match)
        self.assertEqual(load_referee_matches(self.referee["id"]), [])

    def test_finalize_rejects_missing_draft_and_empty_assignment(self):
        upload_id, match = self.create_upload()
        self.assertEqual(finalize_upload(upload_id)[1], "no_draft")
        empty = dict(match, referee=None, assistant=[])
        create_assignment_draft(
            upload_id,
            {match["date"]: [empty]},
            {"success": False, "partial": False, "capacity_sufficient": False, "total_travel_distance": 0},
        )
        self.assertEqual(finalize_upload(upload_id)[1], "no_assignments")

    def test_delete_upload_cascades_to_matches(self):
        upload_id, _ = self.create_upload()
        self.assertTrue(delete_upload(upload_id))
        self.assertIsNone(get_upload(upload_id))
        self.assertFalse(delete_upload(upload_id))

    def test_cancellation_notifies_owner_for_published_assigned_match(self):
        upload_id, match = self.create_upload(owner_id=1)
        self.save_draft(upload_id, match)
        finalize_upload(upload_id)
        update_own_referee(self.referee["id"], {"unavailable_dates": [match["date"]]})
        notices = list_notifications(owner_id=1)
        self.assertEqual(len(notices), 1)
        self.assertIn(self.referee["name"], notices[0]["message"])

    def test_cancellation_does_not_notify_when_referee_not_assigned(self):
        upload_id, match = self.create_upload(owner_id=1)
        unassigned = dict(match, referee=None, assistant=[])
        create_assignment_draft(
            upload_id,
            {match["date"]: [unassigned]},
            {"success": False, "partial": False, "capacity_sufficient": False, "total_travel_distance": 0},
        )
        finalize_upload(upload_id)
        update_own_referee(self.referee["id"], {"unavailable_dates": [match["date"]]})
        self.assertEqual(list_notifications(owner_id=1), [])
