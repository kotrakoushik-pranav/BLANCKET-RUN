import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from app import ApiError, _claim_task, _task_view
from unittest.mock import patch


class TaskPrivacyTests(unittest.TestCase):
    def setUp(self):
        self.task = {
            "taskId": "task-1",
            "donationId": "donation-1",
            "requestId": "request-1",
            "shelterName": "Hope Shelter",
            "itemType": "Blanket",
            "quantity": 3,
            "condition": "good",
            "description": "Call me at 9999999999, gate is at 12 Park Road",
            "pickupLocation": "12 Park Road, Koratla",
            "pickupArea": "Koratla",
            "destination": "Building 7, Main Street, Hyderabad",
            "urgency": "high",
            "status": "available",
            "createdAt": "2026-12-18T10:00:00.000Z",
            "updatedAt": "2026-12-18T10:00:00.000Z",
        }

    def test_available_task_does_not_expose_exact_route_or_notes(self):
        view = _task_view(self.task, reveal_address=False)
        self.assertEqual(view["pickupLocation"], "Koratla")
        self.assertEqual(view["destination"], "Hyderabad")
        self.assertNotIn("9999999999", view["description"])
        self.assertNotIn("12 Park Road", view["pickupLocation"])

    def test_claimed_task_reveals_route_details(self):
        view = _task_view(self.task, reveal_address=True)
        self.assertEqual(view["pickupLocation"], "12 Park Road, Koratla")
        self.assertEqual(view["destination"], "Building 7, Main Street, Hyderabad")
        self.assertIn("9999999999", view["description"])

    def test_same_volunteer_claim_retry_is_idempotent(self):
        claimed = {**self.task, "status": "assigned", "volunteerId": "volunteer-1"}
        with patch("app._get_item", return_value=claimed), patch("app.DDB_CLIENT.transact_write_items") as transaction:
            status, view = _claim_task("volunteer-1", "task-1")
        self.assertEqual(status, 200)
        self.assertEqual(view["status"], "assigned")
        transaction.assert_not_called()

    def test_other_volunteer_cannot_claim_assigned_task(self):
        claimed = {**self.task, "status": "assigned", "volunteerId": "volunteer-1"}
        with patch("app._get_item", return_value=claimed):
            with self.assertRaises(ApiError) as raised:
                _claim_task("volunteer-2", "task-1")
        self.assertEqual(raised.exception.status, 409)
        self.assertEqual(raised.exception.code, "TASK_ALREADY_CLAIMED")


if __name__ == "__main__":
    unittest.main()
