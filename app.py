"""Blanket Run API - AWS Lambda handler for API Gateway HTTP API and EventBridge."""
from __future__ import annotations

import base64
import json
import logging
import os
import random
import re
import time
import uuid
from decimal import Decimal
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from boto3.dynamodb.types import TypeSerializer
from botocore.exceptions import ClientError

from domain import (
    CONDITIONS,
    ITEM_TYPES,
    URGENCIES,
    URGENCY_RANK,
    donation_status,
    request_delivery_status,
    request_status,
    safe_pickup_area,
    utc_now,
    parse_quantity,
    validate_text,
)

LOG = logging.getLogger()
LOG.setLevel(logging.INFO)

REGION = os.environ.get("AWS_REGION", "ap-south-1")
USERS_TABLE = os.environ.get("USERS_TABLE", "BlanketRun-Users")
DONATIONS_TABLE = os.environ.get("DONATIONS_TABLE", "BlanketRun-Donations")
REQUESTS_TABLE = os.environ.get("REQUESTS_TABLE", "BlanketRun-Requests")
TASKS_TABLE = os.environ.get("TASKS_TABLE", "BlanketRun-Tasks")
USER_POOL_ID = os.environ.get("USER_POOL_ID", "")
APP_CLIENT_ID = os.environ.get("APP_CLIENT_ID", "")
ALLOWED_ORIGIN = os.environ.get("ALLOWED_ORIGIN", "*")
MAX_SYNC_ALLOCATIONS = 10
MAX_SWEEP_ALLOCATIONS = 30

DDB = boto3.resource("dynamodb", region_name=REGION)
DDB_CLIENT = DDB.meta.client
COGNITO = boto3.client("cognito-idp", region_name=REGION)
SERIALIZER = TypeSerializer()
USERS = DDB.Table(USERS_TABLE)
DONATIONS = DDB.Table(DONATIONS_TABLE)
REQUESTS = DDB.Table(REQUESTS_TABLE)
TASKS = DDB.Table(TASKS_TABLE)


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def _av_map(values: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {key: SERIALIZER.serialize(value) for key, value in values.items()}


def _json_default(value: Any):
    if isinstance(value, Decimal):
        return int(value) if value % 1 == 0 else float(value)
    raise TypeError(f"Cannot JSON-encode {type(value).__name__}")


def _response(status: int, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json; charset=utf-8",
            "Access-Control-Allow-Origin": ALLOWED_ORIGIN,
            "Access-Control-Allow-Headers": "Content-Type,Authorization",
            "Access-Control-Allow-Methods": "GET,POST,PATCH,OPTIONS",
            "Vary": "Origin",
        },
        "body": json.dumps(payload, default=_json_default),
    }


def _error(status: int, code: str, message: str) -> ApiError:
    return ApiError(status, code, message)


def _parse_body(event: dict[str, Any]) -> dict[str, Any]:
    raw = event.get("body")
    if not raw:
        return {}
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode("utf-8")
    try:
        value = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        raise _error(400, "INVALID_JSON", "Request body must be valid JSON.")
    if not isinstance(value, dict):
        raise _error(400, "VALIDATION_ERROR", "Request body must be a JSON object.")
    return value


def _claims(event: dict[str, Any]) -> dict[str, Any]:
    return (
        event.get("requestContext", {})
        .get("authorizer", {})
        .get("jwt", {})
        .get("claims", {})
    ) or {}


def _identity(event: dict[str, Any]) -> tuple[str, str]:
    claims = _claims(event)
    user_id = claims.get("sub")
    role = claims.get("custom:role")
    if not user_id or role not in {"donor", "shelter", "volunteer"}:
        raise _error(401, "UNAUTHENTICATED", "Please log in to continue.")
    return str(user_id), str(role)


def _require_role(actual: str, *allowed: str) -> None:
    if actual not in allowed:
        raise _error(403, "FORBIDDEN_ROLE", "Your account does not have permission to perform this action.")


def _ensure_stats() -> None:
    try:
        USERS.put_item(
            Item={"userId": "STATS", "donations": 0, "delivered": 0, "shelters": 0, "volunteers": 0},
            ConditionExpression="attribute_not_exists(userId)",
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise


def _get_user(user_id: str) -> dict[str, Any] | None:
    return USERS.get_item(Key={"userId": user_id}, ConsistentRead=True).get("Item")


def _get_item(table, key_name: str, item_id: str) -> dict[str, Any] | None:
    return table.get_item(Key={key_name: item_id}, ConsistentRead=True).get("Item")


def _query_all(table, *, index_name: str, key_condition, limit: int = 100, scan_forward: bool = False) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    last_key = None
    while len(items) < limit:
        params: dict[str, Any] = {
            "IndexName": index_name,
            "KeyConditionExpression": key_condition,
            "ScanIndexForward": scan_forward,
            "Limit": min(100, limit - len(items)),
        }
        if last_key:
            params["ExclusiveStartKey"] = last_key
        result = table.query(**params)
        items.extend(result.get("Items", []))
        last_key = result.get("LastEvaluatedKey")
        if not last_key:
            break
    return items[:limit]


def _donation_view(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "donationId": item["donationId"],
        "donorId": item["donorId"],
        "itemType": item["itemType"],
        "quantity": int(item["quantity"]),
        "quantityRemaining": int(item["quantityRemaining"]),
        "quantityDelivered": int(item.get("quantityDelivered", 0)),
        "condition": item["condition"],
        "pickupLocation": item["pickupLocation"],
        "description": item.get("description", ""),
        "status": donation_status(item),
        "createdAt": item["createdAt"],
        "updatedAt": item["updatedAt"],
    }


def _donation_shelter_view(item: dict[str, Any]) -> dict[str, Any]:
    # Intentionally omit donorId and exact street-level pickupLocation.
    return {
        "donationId": item["donationId"],
        "itemType": item["itemType"],
        "quantity": int(item["quantityRemaining"]),
        "condition": item["condition"],
        "pickupArea": item.get("pickupArea") or safe_pickup_area(item.get("pickupLocation", "")),
        "status": donation_status(item),
        "createdAt": item["createdAt"],
    }


def _request_view(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "requestId": item["requestId"],
        "shelterId": item["shelterId"],
        "shelterName": item.get("shelterName", "Shelter"),
        "itemType": item["itemType"],
        "quantity": int(item["quantity"]),
        "quantityRemaining": int(item["quantityRemaining"]),
        "quantityDelivered": int(item.get("quantityDelivered", 0)),
        "urgency": item["urgency"],
        "location": item["location"],
        "status": request_status(item),
        "deliveryStatus": request_delivery_status(item),
        "createdAt": item["createdAt"],
        "updatedAt": item["updatedAt"],
    }


def _task_view(item: dict[str, Any], *, reveal_address: bool) -> dict[str, Any]:
    return {
        "taskId": item["taskId"],
        "donationId": item["donationId"],
        "requestId": item["requestId"],
        "shelterName": item.get("shelterName", "Shelter"),
        "itemType": item["itemType"],
        "quantity": int(item["quantity"]),
        "condition": item["condition"],
        # Donor notes can themselves contain personal information, so reveal them only after claim.
        "description": item.get("description", "") if reveal_address else ("Delivery details available after claiming." if item.get("description") else ""),
        # Before claim both ends are coarse. After claim the volunteer receives the route details.
        "pickupLocation": item["pickupLocation"] if reveal_address else item.get("pickupArea", "Area shared after claim"),
        "destination": item["destination"] if reveal_address else safe_pickup_area(item["destination"]),
        "urgency": item.get("urgency", "medium"),
        "status": item["status"],
        "createdAt": item["createdAt"],
        "claimedAt": item.get("claimedAt"),
        "deliveredAt": item.get("deliveredAt"),
        "updatedAt": item["updatedAt"],
    }


def _valid_item_type(value: Any) -> str:
    if value not in ITEM_TYPES:
        raise _error(400, "VALIDATION_ERROR", "itemType must be one of the supported item types.")
    return str(value)


def _integer(value: Any, maximum: int, field: str = "quantity") -> int:
    try:
        return parse_quantity(value, maximum=maximum, field=field)
    except ValueError as exc:
        raise _error(400, "VALIDATION_ERROR", str(exc))


def _text(value: Any, field: str, *, minimum: int = 1, maximum: int = 200) -> str:
    try:
        return validate_text(value, field, minimum=minimum, maximum=maximum)
    except ValueError as exc:
        raise _error(400, "VALIDATION_ERROR", str(exc))


def _maybe_text(value: Any, field: str, maximum: int) -> str:
    if value is None:
        return ""
    if not isinstance(value, str) or len(value.strip()) > maximum:
        raise _error(400, "VALIDATION_ERROR", f"{field} must be text up to {maximum} characters.")
    return value.strip()


def _register(body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    email = _text(body.get("email"), "email", minimum=6, maximum=254).lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise _error(400, "VALIDATION_ERROR", "Enter a valid email address.")
    password = body.get("password")
    if not isinstance(password, str) or len(password) < 8 or len(password) > 128:
        raise _error(400, "WEAK_PASSWORD", "Password must be between 8 and 128 characters.")
    full_name = _text(body.get("fullName"), "fullName", minimum=2, maximum=80)
    role = body.get("role")
    if role not in {"donor", "shelter", "volunteer"}:
        raise _error(400, "VALIDATION_ERROR", "role must be donor, shelter or volunteer.")

    attributes = [
        {"Name": "email", "Value": email},
        {"Name": "email_verified", "Value": "true"},
        {"Name": "name", "Value": full_name},
        {"Name": "custom:role", "Value": role},
    ]
    shelter_name = ""
    location = ""
    phone = ""
    if role == "shelter":
        shelter_name = _text(body.get("shelterName") or full_name, "shelterName", minimum=2, maximum=100)
        location = _text(body.get("location"), "location", minimum=5, maximum=200)
        phone = _maybe_text(body.get("phone"), "phone", 25)
        if phone:
            attributes.append({"Name": "phone_number", "Value": phone})

    created_cognito_user = False
    user_id = ""
    try:
        created = COGNITO.admin_create_user(
            UserPoolId=USER_POOL_ID,
            Username=email,
            UserAttributes=attributes,
            MessageAction="SUPPRESS",
        )
        created_cognito_user = True
        COGNITO.admin_set_user_password(UserPoolId=USER_POOL_ID, Username=email, Password=password, Permanent=True)
        user_attrs = {a["Name"]: a["Value"] for a in created.get("User", {}).get("Attributes", [])}
        user_id = user_attrs.get("sub")
        if not user_id:
            fetched = COGNITO.admin_get_user(UserPoolId=USER_POOL_ID, Username=email)
            user_id = {a["Name"]: a["Value"] for a in fetched.get("UserAttributes", [])}.get("sub", "")
        if not user_id:
            raise RuntimeError("Cognito did not return a user subject.")

        profile = {
            "userId": user_id,
            "email": email,
            "fullName": full_name,
            "role": role,
            "createdAt": utc_now(),
        }
        if role == "shelter":
            profile.update({"shelterName": shelter_name, "location": location, "phone": phone})

        _ensure_stats()
        register_tx = [
            {"Put": {"TableName": USERS_TABLE, "Item": _av_map(profile), "ConditionExpression": "attribute_not_exists(userId)"}}
        ]
        if role in {"shelter", "volunteer"}:
            counter_name = "shelters" if role == "shelter" else "volunteers"
            register_tx.append({"Update": {
                "TableName": USERS_TABLE,
                "Key": _av_map({"userId": "STATS"}),
                "UpdateExpression": f"ADD {counter_name} :one",
                "ExpressionAttributeValues": _av_map({":one": 1}),
            }})
        DDB_CLIENT.transact_write_items(TransactItems=register_tx)
        return 201, {"userId": user_id, "email": email, "role": role}
    except ApiError:
        raise
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if created_cognito_user:
            try:
                COGNITO.admin_delete_user(UserPoolId=USER_POOL_ID, Username=email)
            except Exception:
                LOG.exception("Could not roll back Cognito user after registration failure")
        if code == "UsernameExistsException":
            raise _error(409, "EMAIL_EXISTS", "An account with this email already exists.")
        if code in {"InvalidPasswordException", "PasswordHistoryPolicyViolationException"}:
            raise _error(400, "WEAK_PASSWORD", "Choose a password that meets the account password policy.")
        LOG.exception("Registration failed")
        raise _error(500, "INTERNAL_ERROR", "Could not create the account. Please try again.")
    except Exception:
        if created_cognito_user:
            try:
                COGNITO.admin_delete_user(UserPoolId=USER_POOL_ID, Username=email)
            except Exception:
                LOG.exception("Could not roll back Cognito user after registration failure")
        LOG.exception("Unexpected registration failure")
        raise _error(500, "INTERNAL_ERROR", "Could not create the account. Please try again.")


def _decode_jwt_payload(token: str) -> dict[str, Any]:
    try:
        middle = token.split(".")[1]
        middle += "=" * (-len(middle) % 4)
        return json.loads(base64.urlsafe_b64decode(middle.encode("ascii")))
    except Exception:
        raise _error(500, "AUTH_RESPONSE_ERROR", "Authentication succeeded but the account response could not be read.")


def _login(body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    email = _text(body.get("email"), "email", minimum=6, maximum=254).lower()
    password = body.get("password")
    if not isinstance(password, str) or not password:
        raise _error(400, "VALIDATION_ERROR", "Password is required.")
    try:
        result = COGNITO.initiate_auth(
            ClientId=APP_CLIENT_ID,
            AuthFlow="USER_PASSWORD_AUTH",
            AuthParameters={"USERNAME": email, "PASSWORD": password},
        )
        auth = result.get("AuthenticationResult", {})
        id_token = auth.get("IdToken")
        if not id_token:
            raise _error(401, "UNAUTHENTICATED", "Login requires an additional authentication step that this demo does not support.")
        claims = _decode_jwt_payload(id_token)
        profile = _get_user(str(claims.get("sub", "")))
        if not profile:
            raise _error(401, "UNAUTHENTICATED", "Account profile was not found. Please contact the project team.")
        return 200, {
            "idToken": id_token,
            "expiresIn": int(auth.get("ExpiresIn", 0)),
            "user": {
                "userId": profile["userId"],
                "email": profile["email"],
                "fullName": profile["fullName"],
                "role": profile["role"],
            },
        }
    except ApiError:
        raise
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code in {"NotAuthorizedException", "UserNotFoundException", "PasswordResetRequiredException", "UserNotConfirmedException"}:
            raise _error(401, "UNAUTHENTICATED", "Incorrect email or password, or the account is not ready to sign in.")
        LOG.exception("Login failed")
        raise _error(500, "INTERNAL_ERROR", "Could not log in right now. Please try again.")


def _get_stats() -> tuple[int, dict[str, Any]]:
    _ensure_stats()
    item = _get_user("STATS") or {}
    return 200, {
        "donations": int(item.get("donations", 0)),
        "delivered": int(item.get("delivered", 0)),
        "shelters": int(item.get("shelters", 0)),
        "volunteers": int(item.get("volunteers", 0)),
    }


def _create_donation(user_id: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    item_type = _valid_item_type(body.get("itemType"))
    quantity = _integer(body.get("quantity"), 500)
    condition = body.get("condition")
    if condition not in CONDITIONS:
        raise _error(400, "VALIDATION_ERROR", "condition must be new, good or fair.")
    pickup = _text(body.get("pickupLocation"), "pickupLocation", minimum=5, maximum=200)
    description = _maybe_text(body.get("description"), "description", 500)
    donation_id = str(uuid.uuid4())
    now = utc_now()
    item = {
        "donationId": donation_id,
        "donorId": user_id,
        "itemType": item_type,
        "quantity": quantity,
        "quantityRemaining": quantity,
        "quantityDelivered": 0,
        "tasksAssigned": 0,
        "tasksPickedUp": 0,
        "tasksInTransit": 0,
        "condition": condition,
        "pickupLocation": pickup,
        "pickupArea": safe_pickup_area(pickup),
        "description": description,
        "openPK": f"OPEN#{item_type}",
        "openSK": f"{now}#{donation_id}",
        "createdAt": now,
        "updatedAt": now,
    }
    _ensure_stats()
    try:
        DDB_CLIENT.transact_write_items(TransactItems=[
            {"Put": {"TableName": DONATIONS_TABLE, "Item": _av_map(item), "ConditionExpression": "attribute_not_exists(donationId)"}},
            {"Update": {
                "TableName": USERS_TABLE,
                "Key": _av_map({"userId": "STATS"}),
                "UpdateExpression": "ADD donations :one",
                "ExpressionAttributeValues": _av_map({":one": 1}),
            }},
        ])
    except ClientError:
        LOG.exception("Could not create donation")
        raise _error(500, "INTERNAL_ERROR", "Could not add this donation. Please try again.")
    try:
        _match_donation(donation_id, MAX_SYNC_ALLOCATIONS)
    except Exception:
        # Creation is durable. EventBridge's sweep retries matching if this invocation fails.
        LOG.exception("Matching after donation creation failed; scheduled sweep will retry")
    latest = _get_item(DONATIONS, "donationId", donation_id) or item
    return 201, _donation_view(latest)


def _list_donations(user_id: str, role: str) -> tuple[int, dict[str, Any]]:
    if role == "donor":
        items = _query_all(
            DONATIONS,
            index_name="byDonor",
            key_condition=Key("donorId").eq(user_id),
            limit=100,
            scan_forward=False,
        )
        return 200, {"items": [_donation_view(item) for item in items]}
    _require_role(role, "shelter")
    items: list[dict[str, Any]] = []
    for item_type in ITEM_TYPES:
        items.extend(_query_all(
            DONATIONS,
            index_name="byOpen",
            key_condition=Key("openPK").eq(f"OPEN#{item_type}"),
            limit=100,
            scan_forward=True,
        ))
    items.sort(key=lambda x: x.get("createdAt", ""), reverse=True)
    return 200, {"items": [_donation_shelter_view(item) for item in items[:100]]}


def _get_donation(user_id: str, role: str, donation_id: str) -> tuple[int, dict[str, Any]]:
    item = _get_item(DONATIONS, "donationId", donation_id)
    if not item:
        raise _error(404, "NOT_FOUND", "Donation was not found.")
    if role == "donor":
        if item.get("donorId") != user_id:
            raise _error(404, "NOT_FOUND", "Donation was not found.")
        return 200, _donation_view(item)
    _require_role(role, "shelter")
    if int(item.get("quantityRemaining", 0)) <= 0 or item.get("cancelled"):
        raise _error(404, "NOT_FOUND", "Donation is no longer available.")
    return 200, _donation_shelter_view(item)


def _cancel_resource(table, table_name: str, key_name: str, resource_id: str, owner_field: str, user_id: str, kind: str) -> dict[str, Any]:
    item = _get_item(table, key_name, resource_id)
    if not item or item.get(owner_field) != user_id:
        raise _error(404, "NOT_FOUND", f"{kind.title()} was not found.")
    if item.get("cancelled"):
        return item
    if int(item.get("quantityRemaining", -1)) != int(item.get("quantity", -2)):
        raise _error(409, "NOT_CANCELLABLE", f"This {kind} cannot be cancelled after any quantity has been matched.")
    try:
        table.update_item(
            Key={key_name: resource_id},
            UpdateExpression="SET cancelled = :yes, updatedAt = :now REMOVE openPK, openSK",
            ConditionExpression="attribute_exists(#id) AND #owner = :owner AND quantityRemaining = quantity AND attribute_not_exists(cancelled)",
            ExpressionAttributeNames={"#id": key_name, "#owner": owner_field},
            ExpressionAttributeValues={":yes": True, ":now": utc_now(), ":owner": user_id},
        )
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            raise _error(409, "NOT_CANCELLABLE", f"This {kind} was matched or changed and cannot be cancelled now.")
        raise
    return _get_item(table, key_name, resource_id) or item


def _create_request(user_id: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    item_type = _valid_item_type(body.get("itemType"))
    quantity = _integer(body.get("quantity"), 1000)
    urgency = body.get("urgency")
    if urgency not in URGENCIES:
        raise _error(400, "VALIDATION_ERROR", "urgency must be low, medium, high or critical.")
    location = _text(body.get("location"), "location", minimum=5, maximum=200)
    profile = _get_user(user_id)
    if not profile:
        raise _error(404, "NOT_FOUND", "User profile was not found.")
    request_id = str(uuid.uuid4())
    now = utc_now()
    item = {
        "requestId": request_id,
        "shelterId": user_id,
        "shelterName": profile.get("shelterName") or profile.get("fullName", "Shelter"),
        "itemType": item_type,
        "quantity": quantity,
        "quantityRemaining": quantity,
        "quantityDelivered": 0,
        "tasksAssigned": 0,
        "tasksPickedUp": 0,
        "tasksInTransit": 0,
        "urgency": urgency,
        "location": location,
        "openPK": f"OPEN#{item_type}",
        "openSK": f"{URGENCY_RANK[urgency]}#{now}#{request_id}",
        "createdAt": now,
        "updatedAt": now,
    }
    try:
        REQUESTS.put_item(Item=item, ConditionExpression="attribute_not_exists(requestId)")
    except ClientError:
        LOG.exception("Could not create shelter request")
        raise _error(500, "INTERNAL_ERROR", "Could not create this request. Please try again.")
    try:
        _match_request(request_id, MAX_SYNC_ALLOCATIONS)
    except Exception:
        LOG.exception("Matching after request creation failed; scheduled sweep will retry")
    latest = _get_item(REQUESTS, "requestId", request_id) or item
    return 201, _request_view(latest)


def _list_requests(user_id: str) -> tuple[int, dict[str, Any]]:
    items = _query_all(
        REQUESTS,
        index_name="byShelter",
        key_condition=Key("shelterId").eq(user_id),
        limit=100,
        scan_forward=False,
    )
    return 200, {"items": [_request_view(item) for item in items]}


def _get_request(user_id: str, request_id: str) -> tuple[int, dict[str, Any]]:
    item = _get_item(REQUESTS, "requestId", request_id)
    if not item or item.get("shelterId") != user_id:
        raise _error(404, "NOT_FOUND", "Request was not found.")
    return 200, _request_view(item)


def _try_allocate(donation_id: str, request_id: str) -> bool:
    """Atomically reserve a quantity on both resources and create one task."""
    for attempt in range(5):
        donation = _get_item(DONATIONS, "donationId", donation_id)
        request = _get_item(REQUESTS, "requestId", request_id)
        if not donation or not request or donation.get("cancelled") or request.get("cancelled"):
            return False
        if donation.get("itemType") != request.get("itemType"):
            return False
        d_remaining = int(donation.get("quantityRemaining", 0))
        r_remaining = int(request.get("quantityRemaining", 0))
        amount = min(d_remaining, r_remaining)
        if amount <= 0:
            return False

        now = utc_now()
        task_id = str(uuid.uuid4())
        urgency = request.get("urgency", "medium")
        task = {
            "taskId": task_id,
            "donationId": donation_id,
            "requestId": request_id,
            "shelterName": request.get("shelterName", "Shelter"),
            "itemType": donation["itemType"],
            "quantity": amount,
            "condition": donation["condition"],
            "description": donation.get("description", ""),
            "pickupLocation": donation["pickupLocation"],
            "pickupArea": donation.get("pickupArea") or safe_pickup_area(donation["pickupLocation"]),
            "destination": request["location"],
            "urgency": urgency,
            "status": "available",
            "availablePK": "AVAILABLE",
            "availableSK": f"{URGENCY_RANK.get(urgency, 2)}#{now}#{task_id}",
            "createdAt": now,
            "updatedAt": now,
        }
        d_values = {":amount": amount, ":seen": d_remaining, ":now": now}
        r_values = {":amount": amount, ":seen": r_remaining, ":now": now}
        d_expr = "SET quantityRemaining = quantityRemaining - :amount, updatedAt = :now"
        r_expr = "SET quantityRemaining = quantityRemaining - :amount, updatedAt = :now"
        if d_remaining == amount:
            d_expr += " REMOVE openPK, openSK"
        if r_remaining == amount:
            r_expr += " REMOVE openPK, openSK"
        tx = [
            {"Update": {
                "TableName": DONATIONS_TABLE,
                "Key": _av_map({"donationId": donation_id}),
                "UpdateExpression": d_expr,
                "ConditionExpression": "quantityRemaining = :seen AND attribute_not_exists(cancelled)",
                "ExpressionAttributeValues": _av_map(d_values),
            }},
            {"Update": {
                "TableName": REQUESTS_TABLE,
                "Key": _av_map({"requestId": request_id}),
                "UpdateExpression": r_expr,
                "ConditionExpression": "quantityRemaining = :seen AND attribute_not_exists(cancelled)",
                "ExpressionAttributeValues": _av_map(r_values),
            }},
            {"Put": {
                "TableName": TASKS_TABLE,
                "Item": _av_map(task),
                "ConditionExpression": "attribute_not_exists(taskId)",
            }},
        ]
        try:
            DDB_CLIENT.transact_write_items(TransactItems=tx, ClientRequestToken=task_id)
            LOG.info("Matched donation=%s request=%s qty=%s task=%s", donation_id, request_id, amount, task_id)
            return True
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code not in {"TransactionCanceledException", "TransactionConflictException", "ConditionalCheckFailedException"}:
                raise
            # Re-read both records and retry only if both still have remaining quantity.
            time.sleep(min(0.025 * (2 ** attempt) + random.random() * 0.025, 0.25))
    return False


def _match_donation(donation_id: str, max_allocations: int) -> int:
    donation = _get_item(DONATIONS, "donationId", donation_id)
    if not donation or donation.get("cancelled") or int(donation.get("quantityRemaining", 0)) <= 0:
        return 0
    candidates = _query_all(
        REQUESTS,
        index_name="byOpen",
        key_condition=Key("openPK").eq(f"OPEN#{donation['itemType']}"),
        limit=100,
        scan_forward=True,
    )
    allocated = 0
    for candidate in candidates:
        if allocated >= max_allocations:
            break
        if _try_allocate(donation_id, candidate["requestId"]):
            allocated += 1
        latest = _get_item(DONATIONS, "donationId", donation_id)
        if not latest or int(latest.get("quantityRemaining", 0)) <= 0:
            break
    return allocated


def _match_request(request_id: str, max_allocations: int) -> int:
    request = _get_item(REQUESTS, "requestId", request_id)
    if not request or request.get("cancelled") or int(request.get("quantityRemaining", 0)) <= 0:
        return 0
    candidates = _query_all(
        DONATIONS,
        index_name="byOpen",
        key_condition=Key("openPK").eq(f"OPEN#{request['itemType']}"),
        limit=100,
        scan_forward=True,
    )
    allocated = 0
    for candidate in candidates:
        if allocated >= max_allocations:
            break
        if _try_allocate(candidate["donationId"], request_id):
            allocated += 1
        latest = _get_item(REQUESTS, "requestId", request_id)
        if not latest or int(latest.get("quantityRemaining", 0)) <= 0:
            break
    return allocated


def _matching_sweep() -> dict[str, int]:
    total = 0
    for item_type in ITEM_TYPES:
        if total >= MAX_SWEEP_ALLOCATIONS:
            break
        requests = _query_all(
            REQUESTS,
            index_name="byOpen",
            key_condition=Key("openPK").eq(f"OPEN#{item_type}"),
            limit=100,
            scan_forward=True,
        )
        for request in requests:
            if total >= MAX_SWEEP_ALLOCATIONS:
                break
            total += _match_request(request["requestId"], MAX_SWEEP_ALLOCATIONS - total)
    LOG.info("Matching sweep completed allocations=%s", total)
    return {"allocations": total}


def _available_tasks() -> tuple[int, dict[str, Any]]:
    items = _query_all(
        TASKS,
        index_name="byAvailable",
        key_condition=Key("availablePK").eq("AVAILABLE"),
        limit=100,
        scan_forward=True,
    )
    # GSI updates are eventually consistent. Re-read each candidate from the base
    # table so a task that was just claimed is not shown as available from a stale index.
    fresh_items = []
    for candidate in items:
        fresh = _get_item(TASKS, "taskId", candidate["taskId"])
        if fresh and fresh.get("status") == "available" and not fresh.get("volunteerId"):
            fresh_items.append(fresh)
    return 200, {"items": [_task_view(item, reveal_address=False) for item in fresh_items]}


def _my_tasks(user_id: str) -> tuple[int, dict[str, Any]]:
    items = _query_all(
        TASKS,
        index_name="byVolunteer",
        key_condition=Key("volunteerId").eq(user_id),
        limit=100,
        scan_forward=False,
    )
    return 200, {"items": [_task_view(item, reveal_address=True) for item in items]}


def _claim_task(user_id: str, task_id: str) -> tuple[int, dict[str, Any]]:
    task = _get_item(TASKS, "taskId", task_id)
    if not task:
        raise _error(404, "NOT_FOUND", "Delivery task was not found.")
    if task.get("volunteerId") == user_id and task.get("status") in {"assigned", "picked_up", "in_transit", "delivered"}:
        # Make a retry after a lost HTTP response safe for the same volunteer.
        return 200, _task_view(task, reveal_address=True)
    if task.get("status") != "available" or task.get("volunteerId"):
        raise _error(409, "TASK_ALREADY_CLAIMED", "Another volunteer has already claimed this task.")
    _ensure_stats()
    now = utc_now()
    tx = [
        {"Update": {
            "TableName": TASKS_TABLE,
            "Key": _av_map({"taskId": task_id}),
            "UpdateExpression": "SET #status = :assigned, volunteerId = :volunteer, claimedAt = :now, updatedAt = :now REMOVE availablePK, availableSK",
            "ConditionExpression": "#status = :available AND attribute_not_exists(volunteerId)",
            "ExpressionAttributeNames": {"#status": "status"},
            "ExpressionAttributeValues": _av_map({":assigned": "assigned", ":available": "available", ":volunteer": user_id, ":now": now}),
        }},
        {"Update": {
            "TableName": DONATIONS_TABLE,
            "Key": _av_map({"donationId": task["donationId"]}),
            "UpdateExpression": "SET updatedAt = :now ADD tasksAssigned :one",
            "ConditionExpression": "attribute_exists(donationId)",
            "ExpressionAttributeValues": _av_map({":now": now, ":one": 1}),
        }},
        {"Update": {
            "TableName": REQUESTS_TABLE,
            "Key": _av_map({"requestId": task["requestId"]}),
            "UpdateExpression": "SET updatedAt = :now ADD tasksAssigned :one",
            "ConditionExpression": "attribute_exists(requestId)",
            "ExpressionAttributeValues": _av_map({":now": now, ":one": 1}),
        }},
    ]
    try:
        DDB_CLIENT.transact_write_items(TransactItems=tx, ClientRequestToken=str(uuid.uuid4()))
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code in {"TransactionCanceledException", "TransactionConflictException", "ConditionalCheckFailedException"}:
            fresh = _get_item(TASKS, "taskId", task_id)
            if fresh and fresh.get("volunteerId") == user_id and fresh.get("status") in {"assigned", "picked_up", "in_transit", "delivered"}:
                return 200, _task_view(fresh, reveal_address=True)
            raise _error(409, "TASK_ALREADY_CLAIMED", "Another volunteer has already claimed this task.")
        LOG.exception("Task claim failed")
        raise _error(500, "INTERNAL_ERROR", "Could not claim this task. Please try again.")
    claimed = _get_item(TASKS, "taskId", task_id) or task
    return 200, _task_view(claimed, reveal_address=True)


def _set_task_status(user_id: str, task_id: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    new_status = body.get("status")
    allowed = {"picked_up": "assigned", "in_transit": "picked_up", "delivered": "in_transit"}
    if new_status not in allowed:
        raise _error(400, "VALIDATION_ERROR", "status must be picked_up, in_transit or delivered.")
    task = _get_item(TASKS, "taskId", task_id)
    if not task or task.get("volunteerId") != user_id:
        raise _error(404, "NOT_FOUND", "Delivery task was not found.")
    current = task.get("status")
    if current == new_status:
        return 200, _task_view(task, reveal_address=True)
    expected = allowed[new_status]
    if current != expected:
        raise _error(409, "INVALID_TRANSITION", f"Task status must move from {expected} to {new_status}.")

    _ensure_stats()
    now = utc_now()
    task_update = {
        "Update": {
            "TableName": TASKS_TABLE,
            "Key": _av_map({"taskId": task_id}),
            "UpdateExpression": "SET #status = :newStatus, updatedAt = :now" + (", deliveredAt = :now" if new_status == "delivered" else ""),
            "ConditionExpression": "#status = :oldStatus AND volunteerId = :volunteer",
            "ExpressionAttributeNames": {"#status": "status"},
            "ExpressionAttributeValues": _av_map({":newStatus": new_status, ":oldStatus": current, ":volunteer": user_id, ":now": now}),
        }
    }

    counter_updates = {
        "picked_up": ("tasksAssigned", "tasksPickedUp"),
        "in_transit": ("tasksPickedUp", "tasksInTransit"),
        "delivered": ("tasksInTransit", None),
    }
    decrement, increment = counter_updates[new_status]
    def counter_update(table_name: str, key_name: str, key_value: str) -> dict[str, Any]:
        if new_status == "delivered":
            expression = "SET updatedAt = :now, quantityDelivered = quantityDelivered + :quantity, tasksInTransit = tasksInTransit - :one"
            condition = "attribute_exists(donationId) AND tasksInTransit >= :one AND quantityDelivered <= quantity - :quantity" if key_name == "donationId" else "attribute_exists(requestId) AND tasksInTransit >= :one AND quantityDelivered <= quantity - :quantity"
            values = {":now": now, ":quantity": int(task["quantity"]), ":one": 1}
        else:
            expression = f"SET updatedAt = :now, {decrement} = {decrement} - :one, {increment} = {increment} + :one"
            id_attribute = "donationId" if key_name == "donationId" else "requestId"
            condition = f"attribute_exists({id_attribute}) AND {decrement} >= :one"
            values = {":now": now, ":one": 1}
        return {
            "Update": {
                "TableName": table_name,
                "Key": _av_map({key_name: key_value}),
                "UpdateExpression": expression,
                "ConditionExpression": condition,
                "ExpressionAttributeValues": _av_map(values),
            }
        }

    tx = [
        task_update,
        counter_update(DONATIONS_TABLE, "donationId", task["donationId"]),
        counter_update(REQUESTS_TABLE, "requestId", task["requestId"]),
    ]
    if new_status == "delivered":
        tx.append({"Update": {
            "TableName": USERS_TABLE,
            "Key": _av_map({"userId": "STATS"}),
            "UpdateExpression": "ADD delivered :one",
            "ExpressionAttributeValues": _av_map({":one": 1}),
        }})
    try:
        DDB_CLIENT.transact_write_items(TransactItems=tx, ClientRequestToken=str(uuid.uuid4()))
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code in {"TransactionCanceledException", "TransactionConflictException", "ConditionalCheckFailedException"}:
            fresh = _get_item(TASKS, "taskId", task_id)
            if fresh and fresh.get("status") == new_status and fresh.get("volunteerId") == user_id:
                return 200, _task_view(fresh, reveal_address=True)
            raise _error(409, "INVALID_TRANSITION", "The task changed before this update could be saved. Refresh and try again.")
        LOG.exception("Task status update failed")
        raise _error(500, "INTERNAL_ERROR", "Could not update delivery status. Please try again.")
    updated = _get_item(TASKS, "taskId", task_id) or task
    return 200, _task_view(updated, reveal_address=True)


def _dispatch(event: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    route = event.get("requestContext", {}).get("routeKey", "")
    method, _, _path = route.partition(" ")
    path_params = event.get("pathParameters") or {}
    body = _parse_body(event)

    if route == "POST /auth/register":
        return _register(body)
    if route == "POST /auth/login":
        return _login(body)
    if route == "GET /stats":
        return _get_stats()

    user_id, role = _identity(event)
    if route == "GET /me":
        profile = _get_user(user_id)
        if not profile:
            raise _error(404, "NOT_FOUND", "User profile was not found.")
        profile.pop("password", None)
        return 200, profile

    if route == "GET /donations":
        return _list_donations(user_id, role)
    if route == "POST /donations":
        _require_role(role, "donor")
        return _create_donation(user_id, body)
    if route == "GET /donations/{id}":
        return _get_donation(user_id, role, str(path_params.get("id", "")))
    if route == "PATCH /donations/{id}/status":
        _require_role(role, "donor")
        if body.get("status") != "cancelled":
            raise _error(400, "STATUS_NOT_SETTABLE", "Donors can only cancel an unmatched donation.")
        item = _cancel_resource(DONATIONS, DONATIONS_TABLE, "donationId", str(path_params.get("id", "")), "donorId", user_id, "donation")
        return 200, _donation_view(item)

    if route == "GET /requests":
        _require_role(role, "shelter")
        return _list_requests(user_id)
    if route == "POST /requests":
        _require_role(role, "shelter")
        return _create_request(user_id, body)
    if route == "GET /requests/{id}":
        _require_role(role, "shelter")
        return _get_request(user_id, str(path_params.get("id", "")))
    if route == "PATCH /requests/{id}/status":
        _require_role(role, "shelter")
        if body.get("status") != "cancelled":
            raise _error(400, "STATUS_NOT_SETTABLE", "Shelters can only cancel an unmatched request.")
        item = _cancel_resource(REQUESTS, REQUESTS_TABLE, "requestId", str(path_params.get("id", "")), "shelterId", user_id, "request")
        return 200, _request_view(item)

    if route == "GET /tasks/available":
        _require_role(role, "volunteer")
        return _available_tasks()
    if route == "GET /tasks/mine":
        _require_role(role, "volunteer")
        return _my_tasks(user_id)
    if route == "POST /tasks/{id}/claim":
        _require_role(role, "volunteer")
        return _claim_task(user_id, str(path_params.get("id", "")))
    if route == "PATCH /tasks/{id}/status":
        _require_role(role, "volunteer")
        return _set_task_status(user_id, str(path_params.get("id", "")), body)

    raise _error(404, "NOT_FOUND", f"Route not found: {method} {event.get('rawPath', '')}")


def lambda_handler(event: dict[str, Any], context) -> dict[str, Any]:
    # EventBridge invokes this same Lambda every five minutes to recover any
    # unmatched inventory left by a timeout or a contention retry limit.
    if event.get("source") == "blanket-run.matching-sweep":
        return {"status": "ok", **_matching_sweep()}
    try:
        status, payload = _dispatch(event)
        return _response(status, payload)
    except ApiError as exc:
        return _response(exc.status, {"message": exc.message, "code": exc.code})
    except Exception:
        LOG.exception("Unhandled API error")
        return _response(500, {"message": "An unexpected error occurred. Please try again.", "code": "INTERNAL_ERROR"})


handler = lambda_handler
