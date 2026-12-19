import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from domain import (
    donation_status,
    request_status,
    request_delivery_status,
    parse_quantity,
    safe_pickup_area,
)


class DomainRulesTests(unittest.TestCase):
    def test_donation_status_transitions(self):
        base = {"quantity": 10, "quantityRemaining": 10, "quantityDelivered": 0}
        self.assertEqual(donation_status(base), "available")
        self.assertEqual(donation_status({**base, "quantityRemaining": 4}), "claimed")
        self.assertEqual(donation_status({**base, "tasksPickedUp": 1}), "in_transit")
        self.assertEqual(donation_status({**base, "quantityDelivered": 10}), "delivered")
        self.assertEqual(donation_status({**base, "cancelled": True}), "cancelled")

    def test_request_status_and_delivery_status_are_distinct(self):
        base = {"quantity": 10, "quantityRemaining": 10, "quantityDelivered": 0}
        picked_up = {**base, "quantityRemaining": 0, "tasksPickedUp": 1}
        self.assertEqual(request_status(picked_up), "in_transit")
        self.assertEqual(request_delivery_status(picked_up), "picked_up")
        in_transit = {**base, "quantityRemaining": 0, "tasksInTransit": 1}
        self.assertEqual(request_delivery_status(in_transit), "in_transit")
        assigned = {**base, "quantityRemaining": 0, "tasksAssigned": 1}
        self.assertEqual(request_delivery_status(assigned), "assigned")
        delivered = {**base, "quantityRemaining": 0, "quantityDelivered": 10}
        self.assertEqual(request_delivery_status(delivered), "delivered")

    def test_quantity_rejects_bool_float_and_out_of_range(self):
        for value in (True, 2.0, "2", 0, 501):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    parse_quantity(value, maximum=500)
        self.assertEqual(parse_quantity(5, maximum=500), 5)

    def test_pickup_area_does_not_return_street_address(self):
        self.assertEqual(safe_pickup_area("4 Park Road, Koratla, Telangana"), "Telangana")
        self.assertEqual(safe_pickup_area("4 Park Road, Koratla"), "Koratla")
        self.assertEqual(safe_pickup_area("4 Park Road"), "Area shared after claim")


if __name__ == "__main__":
    unittest.main()
