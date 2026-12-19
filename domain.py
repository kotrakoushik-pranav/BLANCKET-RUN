"""Pure domain rules for Blanket Run. No AWS calls live in this module."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

ITEM_TYPES = (
    "Blanket",
    "Jacket",
    "Sweater",
    "Socks",
    "Gloves and hats",
    "Other",
)
CONDITIONS = ("new", "good", "fair")
URGENCIES = ("low", "medium", "high", "critical")
URGENCY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def utc_now() -> str:
    """Return a fixed-width UTC timestamp for lexicographic sorting."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def safe_pickup_area(address: str) -> str:
    """Return only the last comma-separated locality component.

    This intentionally prefers privacy over precision. It is not a geocoder;
    if the donor enters a one-part address, the backend shows a generic label
    rather than echoing a possible street address to every volunteer.
    """
    pieces = [part.strip() for part in str(address or "").split(",") if part.strip()]
    if len(pieces) >= 2:
        return pieces[-1][:100]
    return "Area shared after claim"


def donation_status(item: dict[str, Any]) -> str:
    if item.get("cancelled"):
        return "cancelled"
    quantity = int(item.get("quantity", 0))
    delivered = int(item.get("quantityDelivered", 0))
    if quantity > 0 and delivered >= quantity:
        return "delivered"
    if int(item.get("tasksPickedUp", 0)) > 0 or int(item.get("tasksInTransit", 0)) > 0:
        return "in_transit"
    if int(item.get("quantityRemaining", quantity)) < quantity:
        return "claimed"
    return "available"


def request_status(item: dict[str, Any]) -> str:
    if item.get("cancelled"):
        return "cancelled"
    quantity = int(item.get("quantity", 0))
    delivered = int(item.get("quantityDelivered", 0))
    if quantity > 0 and delivered >= quantity:
        return "fulfilled"
    if int(item.get("tasksPickedUp", 0)) > 0 or int(item.get("tasksInTransit", 0)) > 0:
        return "in_transit"
    if int(item.get("quantityRemaining", quantity)) < quantity:
        return "matched"
    return "pending"


def request_delivery_status(item: dict[str, Any]) -> str | None:
    status = request_status(item)
    if status == "fulfilled":
        return "delivered"
    if int(item.get("tasksInTransit", 0)) > 0:
        return "in_transit"
    if int(item.get("tasksPickedUp", 0)) > 0:
        return "picked_up"
    if int(item.get("tasksAssigned", 0)) > 0:
        return "assigned"
    return None


def parse_quantity(value: Any, *, maximum: int, field: str = "quantity") -> int:
    # bool is a subclass of int in Python, so reject it explicitly.
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field} must be a whole number.")
    if value < 1 or value > maximum:
        raise ValueError(f"{field} must be between 1 and {maximum}.")
    return value


def validate_text(value: Any, field: str, *, minimum: int = 1, maximum: int = 200) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be text.")
    cleaned = value.strip()
    if len(cleaned) < minimum or len(cleaned) > maximum:
        raise ValueError(f"{field} must be between {minimum} and {maximum} characters.")
    return cleaned
