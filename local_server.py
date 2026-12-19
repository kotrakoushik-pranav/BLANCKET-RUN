"""
Blanket Run – Local development server.

Runs a Flask HTTP server backed by SQLite. Implements the same API contract
as the AWS Lambda + DynamoDB production backend so the frontend works
identically in both environments.

Usage (from the backend/ directory):
    python local_server.py

The server listens on http://localhost:5000 by default.
Set the environment variable PORT to override.

Authentication is handled via HS256 JWT tokens signed with a local secret
stored in the SQLite database on first startup. This deliberately mirrors
Cognito's opaque-token contract: the frontend never trusts a role embedded
in its own storage; every protected call re-validates the token server-side.

This file intentionally does NOT import boto3 or any AWS SDK, so it starts
without AWS credentials.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import sqlite3
import threading
import time
import uuid
from functools import wraps
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Optionally import Flask. We only need it at runtime, not for unit tests.
# ---------------------------------------------------------------------------
try:
    from flask import Flask, g, jsonify, request
    from flask_cors import CORS
except ImportError:
    raise SystemExit(
        "\n[ERROR] Flask or flask-cors is not installed.\n"
        "Run:  pip install flask flask-cors\n"
    )

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "blanket_run_local.db"
PORT = int(os.environ.get("PORT", 5000))
JWT_ALGORITHM = "HS256"
TOKEN_TTL_SECONDS = 8 * 3600  # 8 hours

app = Flask(__name__)
CORS(app, resources={r"/*": {"origins": "*"}}, supports_credentials=True)

_db_lock = threading.Lock()

# ---------------------------------------------------------------------------
# Domain constants (mirror domain.py)
# ---------------------------------------------------------------------------
ITEM_TYPES = ("Blanket", "Jacket", "Sweater", "Socks", "Gloves and hats", "Other")
CONDITIONS = ("new", "good", "fair")
URGENCIES = ("low", "medium", "high", "critical")
URGENCY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def utc_now() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def safe_pickup_area(address: str) -> str:
    pieces = [p.strip() for p in str(address or "").split(",") if p.strip()]
    if len(pieces) >= 2:
        return pieces[-1][:100]
    return "Area shared after claim"


def donation_status(item: dict) -> str:
    if item.get("cancelled"):
        return "cancelled"
    quantity = int(item.get("quantity", 0))
    delivered = int(item.get("quantity_delivered", 0))
    if quantity > 0 and delivered >= quantity:
        return "delivered"
    if int(item.get("tasks_picked_up", 0)) > 0 or int(item.get("tasks_in_transit", 0)) > 0:
        return "in_transit"
    if int(item.get("quantity_remaining", quantity)) < quantity:
        return "claimed"
    return "available"


def request_status(item: dict) -> str:
    if item.get("cancelled"):
        return "cancelled"
    quantity = int(item.get("quantity", 0))
    delivered = int(item.get("quantity_delivered", 0))
    if quantity > 0 and delivered >= quantity:
        return "fulfilled"
    if int(item.get("tasks_picked_up", 0)) > 0 or int(item.get("tasks_in_transit", 0)) > 0:
        return "in_transit"
    if int(item.get("quantity_remaining", quantity)) < quantity:
        return "matched"
    return "pending"


def request_delivery_status(item: dict) -> str | None:
    s = request_status(item)
    if s == "fulfilled":
        return "delivered"
    if int(item.get("tasks_in_transit", 0)) > 0:
        return "in_transit"
    if int(item.get("tasks_picked_up", 0)) > 0:
        return "picked_up"
    if int(item.get("tasks_assigned", 0)) > 0:
        return "assigned"
    return None


# ---------------------------------------------------------------------------
# Minimal JWT implementation (no external library needed)
# ---------------------------------------------------------------------------
import base64 as _b64

def _b64url_encode(data: bytes) -> str:
    return _b64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _b64url_decode(s: str) -> bytes:
    s += "=" * (-len(s) % 4)
    return _b64.urlsafe_b64decode(s)


def _jwt_sign(payload: dict, secret: str) -> str:
    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    body = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode())
    sig_input = f"{header}.{body}".encode()
    sig = hmac.new(secret.encode(), sig_input, hashlib.sha256).digest()
    return f"{header}.{body}.{_b64url_encode(sig)}"


def _jwt_verify(token: str, secret: str) -> dict:
    try:
        header_b64, body_b64, sig_b64 = token.split(".")
    except ValueError:
        return {}
    sig_input = f"{header_b64}.{body_b64}".encode()
    expected = hmac.new(secret.encode(), sig_input, hashlib.sha256).digest()
    given = _jwt_decode_bytes(sig_b64)
    if not hmac.compare_digest(expected, given):
        return {}
    try:
        payload = json.loads(_b64url_decode(body_b64))
    except Exception:
        return {}
    if payload.get("exp", 0) < time.time():
        return {}
    return payload


def _jwt_decode_bytes(s: str) -> bytes:
    s += "=" * (-len(s) % 4)
    return _b64.urlsafe_b64decode(s)


# ---------------------------------------------------------------------------
# Password hashing (PBKDF2-HMAC-SHA256, no external library)
# ---------------------------------------------------------------------------
import hashlib as _hashlib
import secrets as _secrets


def hash_password(password: str) -> str:
    salt = _secrets.token_hex(16)
    dk = _hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 260_000)
    return f"pbkdf2:sha256:260000:{salt}:{dk.hex()}"


def verify_password(stored: str, candidate: str) -> bool:
    try:
        _, alg, iters_str, salt, dk_hex = stored.split(":")
        dk = _hashlib.pbkdf2_hmac(alg, candidate.encode(), salt.encode(), int(iters_str))
        return hmac.compare_digest(dk.hex(), dk_hex)
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------
def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = sqlite3.connect(str(DB_PATH), check_same_thread=False, timeout=30)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA journal_mode=WAL")
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db


@app.teardown_appcontext
def close_db(exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    """Create all tables and seed the JWT secret on first run."""
    with sqlite3.connect(str(DB_PATH), check_same_thread=False) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS config (
                key   TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS users (
                user_id      TEXT PRIMARY KEY,
                email        TEXT UNIQUE NOT NULL,
                full_name    TEXT NOT NULL,
                role         TEXT NOT NULL,
                password     TEXT NOT NULL,
                shelter_name TEXT,
                location     TEXT,
                phone        TEXT,
                created_at   TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS donations (
                donation_id        TEXT PRIMARY KEY,
                donor_id           TEXT NOT NULL,
                item_type          TEXT NOT NULL,
                quantity           INTEGER NOT NULL,
                quantity_remaining INTEGER NOT NULL,
                quantity_delivered INTEGER NOT NULL DEFAULT 0,
                tasks_assigned     INTEGER NOT NULL DEFAULT 0,
                tasks_picked_up    INTEGER NOT NULL DEFAULT 0,
                tasks_in_transit   INTEGER NOT NULL DEFAULT 0,
                condition          TEXT NOT NULL,
                pickup_location    TEXT NOT NULL,
                pickup_area        TEXT NOT NULL,
                description        TEXT NOT NULL DEFAULT '',
                cancelled          INTEGER NOT NULL DEFAULT 0,
                created_at         TEXT NOT NULL,
                updated_at         TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_donations_donor ON donations(donor_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_donations_open  ON donations(item_type, created_at)
                WHERE cancelled = 0 AND quantity_remaining > 0;

            CREATE TABLE IF NOT EXISTS requests (
                request_id         TEXT PRIMARY KEY,
                shelter_id         TEXT NOT NULL,
                shelter_name       TEXT NOT NULL,
                item_type          TEXT NOT NULL,
                quantity           INTEGER NOT NULL,
                quantity_remaining INTEGER NOT NULL,
                quantity_delivered INTEGER NOT NULL DEFAULT 0,
                tasks_assigned     INTEGER NOT NULL DEFAULT 0,
                tasks_picked_up    INTEGER NOT NULL DEFAULT 0,
                tasks_in_transit   INTEGER NOT NULL DEFAULT 0,
                urgency            TEXT NOT NULL,
                location           TEXT NOT NULL,
                cancelled          INTEGER NOT NULL DEFAULT 0,
                created_at         TEXT NOT NULL,
                updated_at         TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_requests_shelter ON requests(shelter_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_requests_open    ON requests(item_type, urgency, created_at)
                WHERE cancelled = 0 AND quantity_remaining > 0;

            CREATE TABLE IF NOT EXISTS tasks (
                task_id          TEXT PRIMARY KEY,
                donation_id      TEXT NOT NULL,
                request_id       TEXT NOT NULL,
                shelter_name     TEXT NOT NULL,
                item_type        TEXT NOT NULL,
                quantity         INTEGER NOT NULL,
                condition        TEXT NOT NULL,
                description      TEXT NOT NULL DEFAULT '',
                pickup_location  TEXT NOT NULL,
                pickup_area      TEXT NOT NULL,
                destination      TEXT NOT NULL,
                urgency          TEXT NOT NULL,
                status           TEXT NOT NULL DEFAULT 'available',
                volunteer_id     TEXT,
                claimed_at       TEXT,
                delivered_at     TEXT,
                created_at       TEXT NOT NULL,
                updated_at       TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_tasks_available  ON tasks(urgency, created_at) WHERE status = 'available' AND volunteer_id IS NULL;
            CREATE INDEX IF NOT EXISTS idx_tasks_volunteer  ON tasks(volunteer_id, updated_at DESC);

            CREATE TABLE IF NOT EXISTS stats (
                id        INTEGER PRIMARY KEY CHECK (id = 1),
                donations INTEGER NOT NULL DEFAULT 0,
                delivered INTEGER NOT NULL DEFAULT 0,
                shelters  INTEGER NOT NULL DEFAULT 0,
                volunteers INTEGER NOT NULL DEFAULT 0
            );
            INSERT OR IGNORE INTO stats (id) VALUES (1);
        """)
        # Generate and persist a JWT signing secret if not already present.
        row = conn.execute("SELECT value FROM config WHERE key='jwt_secret'").fetchone()
        if not row:
            secret = _secrets.token_hex(32)
            conn.execute("INSERT INTO config (key, value) VALUES ('jwt_secret', ?)", (secret,))
        conn.commit()


def get_jwt_secret() -> str:
    db = get_db()
    row = db.execute("SELECT value FROM config WHERE key='jwt_secret'").fetchone()
    return row["value"]


def row_to_dict(row) -> dict:
    if row is None:
        return {}
    return dict(row)


# ---------------------------------------------------------------------------
# API error helper
# ---------------------------------------------------------------------------
class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def api_error(status: int, code: str, message: str) -> ApiError:
    return ApiError(status, code, message)


def err_response(exc: ApiError):
    return jsonify({"code": exc.code, "message": exc.message}), exc.status


# ---------------------------------------------------------------------------
# Auth helpers
# ---------------------------------------------------------------------------
def require_auth(allowed_roles: tuple | None = None):
    """Decorator: validates JWT, injects (user_id, role) into the view function."""
    def decorator(f):
        @wraps(f)
        def wrapped(*args, **kwargs):
            auth_header = request.headers.get("Authorization", "")
            if not auth_header.startswith("Bearer "):
                raise ApiError(401, "UNAUTHENTICATED", "Please log in to continue.")
            token = auth_header[7:]
            claims = _jwt_verify(token, get_jwt_secret())
            if not claims:
                raise ApiError(401, "UNAUTHENTICATED", "Session expired or invalid. Please log in again.")
            user_id = claims.get("sub")
            role = claims.get("role")
            if not user_id or role not in {"donor", "shelter", "volunteer"}:
                raise ApiError(401, "UNAUTHENTICATED", "Please log in to continue.")
            if allowed_roles and role not in allowed_roles:
                raise ApiError(403, "FORBIDDEN_ROLE", "Your account does not have permission to perform this action.")
            return f(user_id, role, *args, **kwargs)
        return wrapped
    return decorator


# ---------------------------------------------------------------------------
# View helpers
# ---------------------------------------------------------------------------
def donation_view(item: dict) -> dict:
    return {
        "donationId": item["donation_id"],
        "donorId": item["donor_id"],
        "itemType": item["item_type"],
        "quantity": int(item["quantity"]),
        "quantityRemaining": int(item["quantity_remaining"]),
        "quantityDelivered": int(item.get("quantity_delivered", 0)),
        "condition": item["condition"],
        "pickupLocation": item["pickup_location"],
        "description": item.get("description", ""),
        "status": donation_status(item),
        "createdAt": item["created_at"],
        "updatedAt": item["updated_at"],
    }


def donation_shelter_view(item: dict) -> dict:
    return {
        "donationId": item["donation_id"],
        "itemType": item["item_type"],
        "quantity": int(item["quantity_remaining"]),
        "condition": item["condition"],
        "pickupArea": item.get("pickup_area") or safe_pickup_area(item.get("pickup_location", "")),
        "status": donation_status(item),
        "createdAt": item["created_at"],
    }


def request_view(item: dict) -> dict:
    return {
        "requestId": item["request_id"],
        "shelterId": item["shelter_id"],
        "shelterName": item.get("shelter_name", "Shelter"),
        "itemType": item["item_type"],
        "quantity": int(item["quantity"]),
        "quantityRemaining": int(item["quantity_remaining"]),
        "quantityDelivered": int(item.get("quantity_delivered", 0)),
        "urgency": item["urgency"],
        "location": item["location"],
        "status": request_status(item),
        "deliveryStatus": request_delivery_status(item),
        "createdAt": item["created_at"],
        "updatedAt": item["updated_at"],
    }


def task_view(item: dict, *, reveal_address: bool) -> dict:
    return {
        "taskId": item["task_id"],
        "donationId": item["donation_id"],
        "requestId": item["request_id"],
        "shelterName": item.get("shelter_name", "Shelter"),
        "itemType": item["item_type"],
        "quantity": int(item["quantity"]),
        "condition": item["condition"],
        "description": item.get("description", "") if reveal_address else (
            "Delivery details available after claiming." if item.get("description") else ""
        ),
        "pickupLocation": item["pickup_location"] if reveal_address else item.get("pickup_area", "Area shared after claim"),
        "destination": item["destination"] if reveal_address else safe_pickup_area(item["destination"]),
        "urgency": item.get("urgency", "medium"),
        "status": item["status"],
        "volunteerId": item.get("volunteer_id"),
        "createdAt": item["created_at"],
        "claimedAt": item.get("claimed_at"),
        "deliveredAt": item.get("delivered_at"),
        "updatedAt": item["updated_at"],
    }


# ---------------------------------------------------------------------------
# Matching engine
# ---------------------------------------------------------------------------
def _try_allocate(db: sqlite3.Connection, donation_id: str, request_id: str) -> bool:
    """Atomically reserve quantity on both sides and create a task. Returns True on success."""
    for _attempt in range(5):
        d = row_to_dict(db.execute("SELECT * FROM donations WHERE donation_id=?", (donation_id,)).fetchone())
        r = row_to_dict(db.execute("SELECT * FROM requests  WHERE request_id=?",  (request_id,)).fetchone())
        if not d or not r:
            return False
        if d.get("cancelled") or r.get("cancelled"):
            return False
        if d.get("item_type") != r.get("item_type"):
            return False
        d_rem = int(d.get("quantity_remaining", 0))
        r_rem = int(r.get("quantity_remaining", 0))
        amount = min(d_rem, r_rem)
        if amount <= 0:
            return False

        now = utc_now()
        task_id = str(uuid.uuid4())
        urgency = r.get("urgency", "medium")
        try:
            db.execute("""
                UPDATE donations
                SET quantity_remaining = quantity_remaining - ?,
                    updated_at = ?
                WHERE donation_id = ? AND quantity_remaining = ? AND cancelled = 0
            """, (amount, now, donation_id, d_rem))
            if db.execute("SELECT changes()").fetchone()[0] != 1:
                db.execute("ROLLBACK")
                time.sleep(0.01)
                continue
            db.execute("""
                UPDATE requests
                SET quantity_remaining = quantity_remaining - ?,
                    updated_at = ?
                WHERE request_id = ? AND quantity_remaining = ? AND cancelled = 0
            """, (amount, now, request_id, r_rem))
            if db.execute("SELECT changes()").fetchone()[0] != 1:
                db.execute("ROLLBACK")
                time.sleep(0.01)
                continue
            db.execute("""
                INSERT INTO tasks (task_id, donation_id, request_id, shelter_name, item_type,
                    quantity, condition, description, pickup_location, pickup_area,
                    destination, urgency, status, created_at, updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                task_id, donation_id, request_id,
                r.get("shelter_name", "Shelter"),
                d["item_type"], amount, d["condition"],
                d.get("description", ""),
                d["pickup_location"],
                d.get("pickup_area") or safe_pickup_area(d["pickup_location"]),
                r["location"], urgency, "available", now, now,
            ))
            db.commit()
            return True
        except sqlite3.Error:
            try:
                db.execute("ROLLBACK")
            except Exception:
                pass
            time.sleep(0.01)
    return False


def _match_donation(db: sqlite3.Connection, donation_id: str, max_alloc: int = 10) -> int:
    d = row_to_dict(db.execute("SELECT * FROM donations WHERE donation_id=?", (donation_id,)).fetchone())
    if not d or d.get("cancelled") or int(d.get("quantity_remaining", 0)) <= 0:
        return 0
    candidates = db.execute("""
        SELECT * FROM requests
        WHERE item_type = ? AND cancelled = 0 AND quantity_remaining > 0
        ORDER BY
            CASE urgency WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END,
            created_at
        LIMIT 100
    """, (d["item_type"],)).fetchall()
    allocated = 0
    for cand in candidates:
        if allocated >= max_alloc:
            break
        if _try_allocate(db, donation_id, cand["request_id"]):
            allocated += 1
        d = row_to_dict(db.execute("SELECT * FROM donations WHERE donation_id=?", (donation_id,)).fetchone())
        if not d or int(d.get("quantity_remaining", 0)) <= 0:
            break
    return allocated


def _match_request(db: sqlite3.Connection, request_id: str, max_alloc: int = 10) -> int:
    r = row_to_dict(db.execute("SELECT * FROM requests WHERE request_id=?", (request_id,)).fetchone())
    if not r or r.get("cancelled") or int(r.get("quantity_remaining", 0)) <= 0:
        return 0
    candidates = db.execute("""
        SELECT * FROM donations
        WHERE item_type = ? AND cancelled = 0 AND quantity_remaining > 0
        ORDER BY created_at
        LIMIT 100
    """, (r["item_type"],)).fetchall()
    allocated = 0
    for cand in candidates:
        if allocated >= max_alloc:
            break
        if _try_allocate(db, cand["donation_id"], request_id):
            allocated += 1
        r = row_to_dict(db.execute("SELECT * FROM requests WHERE request_id=?", (request_id,)).fetchone())
        if not r or int(r.get("quantity_remaining", 0)) <= 0:
            break
    return allocated


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------
def require_text(value, field, *, minimum=1, maximum=200):
    if not isinstance(value, str):
        raise ApiError(400, "VALIDATION_ERROR", f"{field} must be text.")
    cleaned = value.strip()
    if len(cleaned) < minimum or len(cleaned) > maximum:
        raise ApiError(400, "VALIDATION_ERROR", f"{field} must be between {minimum} and {maximum} characters.")
    return cleaned


def require_int(value, field, *, max_value):
    if isinstance(value, bool) or not isinstance(value, int):
        raise ApiError(400, "VALIDATION_ERROR", f"{field} must be a whole number.")
    if value < 1 or value > max_value:
        raise ApiError(400, "VALIDATION_ERROR", f"{field} must be between 1 and {max_value}.")
    return value


def optional_text(value, field, *, maximum=500):
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ApiError(400, "VALIDATION_ERROR", f"{field} must be text.")
    return value.strip()[:maximum]


# ---------------------------------------------------------------------------
# Error handler
# ---------------------------------------------------------------------------
@app.errorhandler(ApiError)
def handle_api_error(exc: ApiError):
    return jsonify({"code": exc.code, "message": exc.message}), exc.status


@app.errorhandler(Exception)
def handle_unexpected(exc):
    app.logger.exception("Unhandled error")
    return jsonify({"code": "INTERNAL_ERROR", "message": "An unexpected error occurred."}), 500


# ---------------------------------------------------------------------------
# Routes – Auth
# ---------------------------------------------------------------------------
@app.route("/auth/register", methods=["POST"])
def register():
    body = request.get_json(force=True, silent=True) or {}
    email = require_text(body.get("email"), "email", minimum=6, maximum=254).lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise ApiError(400, "VALIDATION_ERROR", "Enter a valid email address.")
    password = body.get("password")
    if not isinstance(password, str) or len(password) < 8 or len(password) > 128:
        raise ApiError(400, "WEAK_PASSWORD", "Password must be between 8 and 128 characters.")
    full_name = require_text(body.get("fullName"), "fullName", minimum=2, maximum=80)
    role = body.get("role")
    if role not in {"donor", "shelter", "volunteer"}:
        raise ApiError(400, "VALIDATION_ERROR", "role must be donor, shelter or volunteer.")

    shelter_name = ""
    location = ""
    phone = ""
    if role == "shelter":
        shelter_name = require_text(body.get("shelterName") or full_name, "shelterName", minimum=2, maximum=100)
        location = require_text(body.get("location"), "location", minimum=5, maximum=200)
        phone = optional_text(body.get("phone"), "phone", maximum=25)

    db = get_db()
    existing = db.execute("SELECT user_id FROM users WHERE email=?", (email,)).fetchone()
    if existing:
        raise ApiError(409, "EMAIL_EXISTS", "An account with this email already exists.")

    user_id = str(uuid.uuid4())
    now = utc_now()
    pw_hash = hash_password(password)

    db.execute("""
        INSERT INTO users (user_id, email, full_name, role, password, shelter_name, location, phone, created_at)
        VALUES (?,?,?,?,?,?,?,?,?)
    """, (user_id, email, full_name, role, pw_hash, shelter_name, location, phone, now))

    if role == "shelter":
        db.execute("UPDATE stats SET shelters = shelters + 1 WHERE id = 1")
    elif role == "volunteer":
        db.execute("UPDATE stats SET volunteers = volunteers + 1 WHERE id = 1")

    db.commit()
    return jsonify({"userId": user_id, "email": email, "role": role}), 201


@app.route("/auth/login", methods=["POST"])
def login():
    body = request.get_json(force=True, silent=True) or {}
    email = require_text(body.get("email"), "email", minimum=6, maximum=254).lower()
    password = body.get("password")
    if not isinstance(password, str) or not password:
        raise ApiError(400, "VALIDATION_ERROR", "Password is required.")

    db = get_db()
    row = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    if not row or not verify_password(row["password"], password):
        raise ApiError(401, "UNAUTHENTICATED", "Incorrect email or password.")

    user = row_to_dict(row)
    secret = get_jwt_secret()
    now_ts = int(time.time())
    payload = {
        "sub": user["user_id"],
        "email": email,
        "role": user["role"],
        "iat": now_ts,
        "exp": now_ts + TOKEN_TTL_SECONDS,
    }
    id_token = _jwt_sign(payload, secret)
    return jsonify({
        "idToken": id_token,
        "expiresIn": TOKEN_TTL_SECONDS,
        "user": {
            "userId": user["user_id"],
            "email": user["email"],
            "fullName": user["full_name"],
            "role": user["role"],
        },
    })


@app.route("/me", methods=["GET"])
@require_auth()
def me(user_id, role):
    db = get_db()
    row = db.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
    if not row:
        raise ApiError(404, "NOT_FOUND", "User profile was not found.")
    u = row_to_dict(row)
    return jsonify({
        "userId": u["user_id"],
        "email": u["email"],
        "fullName": u["full_name"],
        "role": u["role"],
        "shelterName": u.get("shelter_name") or "",
        "location": u.get("location") or "",
        "phone": u.get("phone") or "",
        "createdAt": u["created_at"],
    })


# ---------------------------------------------------------------------------
# Routes – Stats
# ---------------------------------------------------------------------------
@app.route("/stats", methods=["GET"])
def stats():
    db = get_db()
    row = db.execute("SELECT * FROM stats WHERE id=1").fetchone()
    if not row:
        return jsonify({"donations": 0, "delivered": 0, "shelters": 0, "volunteers": 0})
    s = row_to_dict(row)
    return jsonify({
        "donations": s.get("donations", 0),
        "delivered": s.get("delivered", 0),
        "shelters": s.get("shelters", 0),
        "volunteers": s.get("volunteers", 0),
    })


# ---------------------------------------------------------------------------
# Routes – Donations
# ---------------------------------------------------------------------------
@app.route("/donations", methods=["GET"])
@require_auth()
def list_donations(user_id, role):
    db = get_db()
    if role == "donor":
        rows = db.execute(
            "SELECT * FROM donations WHERE donor_id=? ORDER BY created_at DESC LIMIT 100",
            (user_id,)
        ).fetchall()
        items = [donation_view(row_to_dict(r)) for r in rows]
        return jsonify({"items": items})
    # Shelter and volunteer see available (unmatched) donations
    rows = db.execute("""
        SELECT * FROM donations
        WHERE cancelled = 0 AND quantity_remaining > 0
        ORDER BY created_at DESC LIMIT 100
    """).fetchall()
    items = [donation_shelter_view(row_to_dict(r)) for r in rows]
    return jsonify({"items": items})


@app.route("/donations", methods=["POST"])
@require_auth(allowed_roles=("donor",))
def create_donation(user_id, role):
    body = request.get_json(force=True, silent=True) or {}
    item_type = body.get("itemType")
    if item_type not in ITEM_TYPES:
        raise ApiError(400, "VALIDATION_ERROR", "itemType must be one of the supported item types.")
    quantity = require_int(body.get("quantity"), "quantity", max_value=500)
    condition = body.get("condition")
    if condition not in CONDITIONS:
        raise ApiError(400, "VALIDATION_ERROR", "condition must be new, good or fair.")
    pickup = require_text(body.get("pickupLocation"), "pickupLocation", minimum=5, maximum=200)
    description = optional_text(body.get("description"), "description", maximum=500)

    donation_id = str(uuid.uuid4())
    now = utc_now()
    db = get_db()
    db.execute("""
        INSERT INTO donations (donation_id, donor_id, item_type, quantity, quantity_remaining,
            condition, pickup_location, pickup_area, description, created_at, updated_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)
    """, (
        donation_id, user_id, item_type, quantity, quantity,
        condition, pickup, safe_pickup_area(pickup), description, now, now,
    ))
    db.execute("UPDATE stats SET donations = donations + 1 WHERE id = 1")
    db.commit()

    # Run matching engine synchronously (small dataset locally)
    with _db_lock:
        with sqlite3.connect(str(DB_PATH), check_same_thread=False, timeout=30) as match_db:
            match_db.row_factory = sqlite3.Row
            match_db.execute("PRAGMA journal_mode=WAL")
            _match_donation(match_db, donation_id)

    latest = row_to_dict(db.execute("SELECT * FROM donations WHERE donation_id=?", (donation_id,)).fetchone())
    return jsonify(donation_view(latest)), 201


@app.route("/donations/<donation_id>", methods=["GET"])
@require_auth()
def get_donation(user_id, role, donation_id):
    db = get_db()
    row = db.execute("SELECT * FROM donations WHERE donation_id=?", (donation_id,)).fetchone()
    if not row:
        raise ApiError(404, "NOT_FOUND", "Donation was not found.")
    item = row_to_dict(row)
    if role == "donor":
        if item["donor_id"] != user_id:
            raise ApiError(404, "NOT_FOUND", "Donation was not found.")
        return jsonify(donation_view(item))
    if int(item.get("quantity_remaining", 0)) <= 0 or item.get("cancelled"):
        raise ApiError(404, "NOT_FOUND", "Donation is no longer available.")
    return jsonify(donation_shelter_view(item))


@app.route("/donations/<donation_id>/status", methods=["PATCH"])
@require_auth(allowed_roles=("donor",))
def update_donation_status(user_id, role, donation_id):
    body = request.get_json(force=True, silent=True) or {}
    if body.get("status") != "cancelled":
        raise ApiError(400, "STATUS_NOT_SETTABLE", "Donors can only cancel an unmatched donation.")
    db = get_db()
    row = db.execute("SELECT * FROM donations WHERE donation_id=?", (donation_id,)).fetchone()
    if not row or row["donor_id"] != user_id:
        raise ApiError(404, "NOT_FOUND", "Donation was not found.")
    item = row_to_dict(row)
    if item.get("cancelled"):
        return jsonify(donation_view(item))
    if int(item["quantity_remaining"]) != int(item["quantity"]):
        raise ApiError(409, "NOT_CANCELLABLE", "This donation cannot be cancelled after any quantity has been matched.")
    db.execute(
        "UPDATE donations SET cancelled=1, updated_at=? WHERE donation_id=? AND donor_id=?",
        (utc_now(), donation_id, user_id)
    )
    db.commit()
    updated = row_to_dict(db.execute("SELECT * FROM donations WHERE donation_id=?", (donation_id,)).fetchone())
    return jsonify(donation_view(updated))


# ---------------------------------------------------------------------------
# Routes – Requests
# ---------------------------------------------------------------------------
@app.route("/requests", methods=["GET"])
@require_auth(allowed_roles=("shelter",))
def list_requests(user_id, role):
    db = get_db()
    rows = db.execute(
        "SELECT * FROM requests WHERE shelter_id=? ORDER BY created_at DESC LIMIT 100",
        (user_id,)
    ).fetchall()
    return jsonify({"items": [request_view(row_to_dict(r)) for r in rows]})


@app.route("/requests", methods=["POST"])
@require_auth(allowed_roles=("shelter",))
def create_request(user_id, role):
    body = request.get_json(force=True, silent=True) or {}
    item_type = body.get("itemType")
    if item_type not in ITEM_TYPES:
        raise ApiError(400, "VALIDATION_ERROR", "itemType must be one of the supported item types.")
    quantity = require_int(body.get("quantity"), "quantity", max_value=1000)
    urgency = body.get("urgency")
    if urgency not in URGENCIES:
        raise ApiError(400, "VALIDATION_ERROR", "urgency must be low, medium, high or critical.")
    location = require_text(body.get("location"), "location", minimum=5, maximum=200)

    db = get_db()
    user_row = db.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
    if not user_row:
        raise ApiError(404, "NOT_FOUND", "User profile was not found.")
    u = row_to_dict(user_row)
    shelter_name = u.get("shelter_name") or u.get("full_name", "Shelter")

    request_id = str(uuid.uuid4())
    now = utc_now()
    db.execute("""
        INSERT INTO requests (request_id, shelter_id, shelter_name, item_type, quantity,
            quantity_remaining, urgency, location, created_at, updated_at)
        VALUES (?,?,?,?,?,?,?,?,?,?)
    """, (request_id, user_id, shelter_name, item_type, quantity, quantity, urgency, location, now, now))
    db.commit()

    with _db_lock:
        with sqlite3.connect(str(DB_PATH), check_same_thread=False, timeout=30) as match_db:
            match_db.row_factory = sqlite3.Row
            match_db.execute("PRAGMA journal_mode=WAL")
            _match_request(match_db, request_id)

    latest = row_to_dict(db.execute("SELECT * FROM requests WHERE request_id=?", (request_id,)).fetchone())
    return jsonify(request_view(latest)), 201


@app.route("/requests/<request_id>", methods=["GET"])
@require_auth(allowed_roles=("shelter",))
def get_request(user_id, role, request_id):
    db = get_db()
    row = db.execute("SELECT * FROM requests WHERE request_id=?", (request_id,)).fetchone()
    if not row or row["shelter_id"] != user_id:
        raise ApiError(404, "NOT_FOUND", "Request was not found.")
    return jsonify(request_view(row_to_dict(row)))


@app.route("/requests/<request_id>/status", methods=["PATCH"])
@require_auth(allowed_roles=("shelter",))
def update_request_status(user_id, role, request_id):
    body = request.get_json(force=True, silent=True) or {}
    if body.get("status") != "cancelled":
        raise ApiError(400, "STATUS_NOT_SETTABLE", "Shelters can only cancel an unmatched request.")
    db = get_db()
    row = db.execute("SELECT * FROM requests WHERE request_id=?", (request_id,)).fetchone()
    if not row or row["shelter_id"] != user_id:
        raise ApiError(404, "NOT_FOUND", "Request was not found.")
    item = row_to_dict(row)
    if item.get("cancelled"):
        return jsonify(request_view(item))
    if int(item["quantity_remaining"]) != int(item["quantity"]):
        raise ApiError(409, "NOT_CANCELLABLE", "This request cannot be cancelled after any quantity has been matched.")
    db.execute(
        "UPDATE requests SET cancelled=1, updated_at=? WHERE request_id=? AND shelter_id=?",
        (utc_now(), request_id, user_id)
    )
    db.commit()
    updated = row_to_dict(db.execute("SELECT * FROM requests WHERE request_id=?", (request_id,)).fetchone())
    return jsonify(request_view(updated))


# ---------------------------------------------------------------------------
# Routes – Tasks
# ---------------------------------------------------------------------------
@app.route("/tasks/available", methods=["GET"])
@require_auth(allowed_roles=("volunteer",))
def available_tasks(user_id, role):
    db = get_db()
    rows = db.execute("""
        SELECT * FROM tasks
        WHERE status = 'available' AND volunteer_id IS NULL
        ORDER BY
            CASE urgency WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END,
            created_at
        LIMIT 100
    """).fetchall()
    items = [task_view(row_to_dict(r), reveal_address=False) for r in rows]
    return jsonify({"items": items})


@app.route("/tasks/mine", methods=["GET"])
@require_auth(allowed_roles=("volunteer",))
def my_tasks(user_id, role):
    db = get_db()
    rows = db.execute(
        "SELECT * FROM tasks WHERE volunteer_id=? ORDER BY updated_at DESC LIMIT 100",
        (user_id,)
    ).fetchall()
    items = [task_view(row_to_dict(r), reveal_address=True) for r in rows]
    return jsonify({"items": items})


@app.route("/tasks/<task_id>/claim", methods=["POST"])
@require_auth(allowed_roles=("volunteer",))
def claim_task(user_id, role, task_id):
    db = get_db()
    with _db_lock:
        row = db.execute("SELECT * FROM tasks WHERE task_id=?", (task_id,)).fetchone()
        if not row:
            raise ApiError(404, "NOT_FOUND", "Delivery task was not found.")
        task = row_to_dict(row)
        # Idempotent retry: same volunteer, task already assigned
        if task.get("volunteer_id") == user_id and task["status"] in ("assigned", "picked_up", "in_transit", "delivered"):
            return jsonify(task_view(task, reveal_address=True))
        # Already claimed by someone else
        if task["status"] != "available" or task.get("volunteer_id"):
            raise ApiError(409, "TASK_ALREADY_CLAIMED", "Another volunteer has already claimed this task.")

        now = utc_now()
        db.execute("""
            UPDATE tasks
            SET status='assigned', volunteer_id=?, claimed_at=?, updated_at=?
            WHERE task_id=? AND status='available' AND volunteer_id IS NULL
        """, (user_id, now, now, task_id))
        if db.execute("SELECT changes()").fetchone()[0] != 1:
            db.commit()
            # Race condition: another request won
            raise ApiError(409, "TASK_ALREADY_CLAIMED", "Another volunteer claimed this task at the same time.")
        db.execute("UPDATE donations SET tasks_assigned=tasks_assigned+1, updated_at=? WHERE donation_id=?",
                   (now, task["donation_id"]))
        db.execute("UPDATE requests SET tasks_assigned=tasks_assigned+1, updated_at=? WHERE request_id=?",
                   (now, task["request_id"]))
        db.commit()

    updated = row_to_dict(db.execute("SELECT * FROM tasks WHERE task_id=?", (task_id,)).fetchone())
    return jsonify(task_view(updated, reveal_address=True))


@app.route("/tasks/<task_id>/status", methods=["PATCH"])
@require_auth(allowed_roles=("volunteer",))
def update_task_status(user_id, role, task_id):
    body = request.get_json(force=True, silent=True) or {}
    new_status = body.get("status")
    allowed = {"picked_up": "assigned", "in_transit": "picked_up", "delivered": "in_transit"}
    if new_status not in allowed:
        raise ApiError(400, "VALIDATION_ERROR", "status must be picked_up, in_transit or delivered.")

    db = get_db()
    row = db.execute("SELECT * FROM tasks WHERE task_id=?", (task_id,)).fetchone()
    if not row or row["volunteer_id"] != user_id:
        raise ApiError(404, "NOT_FOUND", "Delivery task was not found.")
    task = row_to_dict(row)
    current = task["status"]
    if current == new_status:
        return jsonify(task_view(task, reveal_address=True))
    expected = allowed[new_status]
    if current != expected:
        raise ApiError(409, "INVALID_TRANSITION", f"Task status must move from {expected} to {new_status}.")

    now = utc_now()
    if new_status == "delivered":
        db.execute(
            "UPDATE tasks SET status=?, updated_at=?, delivered_at=? WHERE task_id=? AND status=? AND volunteer_id=?",
            [new_status, now, now, task_id, current, user_id]
        )
    else:
        db.execute(
            "UPDATE tasks SET status=?, updated_at=? WHERE task_id=? AND status=? AND volunteer_id=?",
            [new_status, now, task_id, current, user_id]
        )

    qty = int(task["quantity"])
    if new_status == "picked_up":
        db.execute("UPDATE donations SET tasks_assigned=MAX(0,tasks_assigned-1), tasks_picked_up=tasks_picked_up+1, updated_at=? WHERE donation_id=?",
                   (now, task["donation_id"]))
        db.execute("UPDATE requests SET tasks_assigned=MAX(0,tasks_assigned-1), tasks_picked_up=tasks_picked_up+1, updated_at=? WHERE request_id=?",
                   (now, task["request_id"]))
    elif new_status == "in_transit":
        db.execute("UPDATE donations SET tasks_picked_up=MAX(0,tasks_picked_up-1), tasks_in_transit=tasks_in_transit+1, updated_at=? WHERE donation_id=?",
                   (now, task["donation_id"]))
        db.execute("UPDATE requests SET tasks_picked_up=MAX(0,tasks_picked_up-1), tasks_in_transit=tasks_in_transit+1, updated_at=? WHERE request_id=?",
                   (now, task["request_id"]))
    elif new_status == "delivered":
        db.execute("""UPDATE donations
            SET tasks_in_transit=MAX(0,tasks_in_transit-1),
                quantity_delivered=quantity_delivered+?,
                updated_at=?
            WHERE donation_id=?""", (qty, now, task["donation_id"]))
        db.execute("""UPDATE requests
            SET tasks_in_transit=MAX(0,tasks_in_transit-1),
                quantity_delivered=quantity_delivered+?,
                updated_at=?
            WHERE request_id=?""", (qty, now, task["request_id"]))
        db.execute("UPDATE stats SET delivered=delivered+1 WHERE id=1")

    db.commit()
    updated = row_to_dict(db.execute("SELECT * FROM tasks WHERE task_id=?", (task_id,)).fetchone())
    return jsonify(task_view(updated, reveal_address=True))


# ---------------------------------------------------------------------------
# CORS preflight
# ---------------------------------------------------------------------------
@app.route("/<path:path>", methods=["OPTIONS"])
def preflight(path):
    return "", 204


@app.route("/", methods=["GET"])
def health():
    return jsonify({"status": "ok", "mode": "local", "message": "Blanket Run local dev server is running."})


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    init_db()
    print(f"\n✅  Blanket Run local server starting on http://localhost:{PORT}")
    print("   Database:", DB_PATH)
    print("   Press Ctrl+C to stop.\n")
    app.run(host="0.0.0.0", port=PORT, debug=False)
