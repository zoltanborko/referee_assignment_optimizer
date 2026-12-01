"""Tests for route scoring, crew constraints, and persisted assignments."""

from unittest.mock import patch

from services.assigner_service import (
    assign_upload,
    calculate_travel_distance,
    find_possible_crews,
    get_assignment_units,
    shift_paired_crew,
)
from services.match_pool_service import (
    create_match_pool,
    get_upload,
    load_upload_matches,
    set_upload_referee_exclusions,
)
from services.ref_pool_service import set_ref_pool
from services.referee_service import update_referee
from test_support import IsolatedDatabaseTestCase


class AssignerServiceTests(IsolatedDatabaseTestCase):
    def test_same_town_route_has_zero_distance(self):
        distance = calculate_travel_distance(
            "Debrecen",
            self.referee["id"],
            referee_index={self.referee["id"]: self.referee},
        )
        self.assertEqual(distance, 0)

    def test_route_rejects_empty_crew(self):
        with self.assertRaisesRegex(ValueError, "1–3"):
            calculate_travel_distance("Debrecen", referee_index={})

    def test_route_rejects_duplicate_referee_ids(self):
        with self.assertRaisesRegex(ValueError, "különbözőek"):
            calculate_travel_distance(
                "Debrecen",
                self.referee["id"],
                self.referee["id"],
                referee_index={self.referee["id"]: self.referee},
            )

    def test_route_requires_a_known_referee_and_a_car(self):
        with self.assertRaisesRegex(ValueError, "Nem található"):
            calculate_travel_distance("Debrecen", "unknown", referee_index={})
        no_car = dict(self.referee, has_car=False)
        with self.assertRaisesRegex(ValueError, "nincs autóval"):
            calculate_travel_distance(
                "Debrecen", no_car["id"], referee_index={no_car["id"]: no_car}
            )

    def test_paired_matches_form_one_assignment_unit(self):
        first = self.make_match(1, paired_match_id=2)
        second = self.make_match(2, paired_match_id=1)
        third = self.make_match(3)
        units = get_assignment_units([first, second, third])
        self.assertEqual([[match["id"] for match in unit] for unit in units], [[1, 2], [3]])

    def test_equal_size_paired_matches_rotate_lead_role(self):
        first = self.make_match(1, required_referees=2, age_group="felnőtt")
        second = self.make_match(2, required_referees=2, age_group="U-19")
        second["time"] = "12:00"
        referee = self.referee
        assistant = dict(referee, id="REF-2", name="Asszisztens")
        roles = shift_paired_crew(
            [first, second], {"referee": referee, "assistants": [assistant]}
        )
        self.assertEqual(roles[1]["referee"]["id"], "REF-1")
        self.assertEqual(roles[2]["referee"]["id"], "REF-2")

    def test_candidate_crews_exclude_referee_with_banned_team(self):
        banned = dict(self.referee, banned_teams=["Hazai 7"])
        match = self.make_match(7, home_team="hazai 7")
        with patch("services.assigner_service.calculate_travel_distance", return_value=4):
            crews = find_possible_crews(
                [match], [banned], set(), {banned["id"]: banned}
            )
        self.assertEqual(crews, [])

    def test_lower_cadre_referee_is_rejected_for_higher_cadre_match(self):
        lower = dict(self.referee, cadre="megye3")
        match = self.make_match(8, required_cadre="Megye 1")
        with patch("services.assigner_service.calculate_travel_distance", return_value=4):
            crews = find_possible_crews([match], [lower], set(), {lower["id"]: lower})
        self.assertEqual(crews, [])

    def test_assignment_creates_complete_draft_for_feasible_match(self):
        match = self.make_match(20, "2040-03-01")
        upload_id = create_match_pool([match], created_by=1)
        result = assign_upload(upload_id, owner_id=1)
        self.assertTrue(result["success"])
        self.assertEqual(result["assigned_count"], 1)
        self.assertEqual(result["unassigned_count"], 0)
        self.assertEqual(get_upload(upload_id)["draft"]["version_id"], result["version_id"])
        self.assertEqual(load_upload_matches(upload_id)[0]["referee"]["id"], self.referee["id"])

    def test_assignment_returns_partial_result_when_no_referee_is_available(self):
        set_ref_pool([])
        upload_id = create_match_pool([self.make_match(21, "2040-03-02")], created_by=1)
        result = assign_upload(upload_id, owner_id=1)
        self.assertFalse(result["success"])
        self.assertEqual(result["assigned_count"], 0)
        self.assertEqual(result["unassigned_count"], 1)
        self.assertEqual(result["missing_match_ids"], [21])

    def test_upload_exclusion_removes_referee_from_candidate_pool(self):
        upload_id = create_match_pool([self.make_match(22, "2040-03-03")], created_by=1)
        set_upload_referee_exclusions(upload_id, "2040-03-03", [self.referee["id"]])
        result = assign_upload(upload_id, owner_id=1)
        self.assertFalse(result["success"])
        self.assertEqual(result["unassigned_count"], 1)
