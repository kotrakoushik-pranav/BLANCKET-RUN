"""
Blanket Run — Vercel Python Function entrypoint.

Vercel detects the Flask instance named `app` in this file and runs it as a
serverless function. Every request to /api/* is routed here by vercel.json.

Database  : PostgreSQL via Neon (DATABASE_URL environment variable)
Auth      : HS256 JWT (JWT_SECRET environment variable)
Local dev : python backend/local_server.py  (SQLite, no env vars needed)

Environment variables required in production (set in Vercel dashboard):
  DATABASE_URL   postgresql://user:pass@host/dbname?sslmode=require
  JWT_SECRET     a long random string  (openssl rand -hex 32)
  ALLOWED_ORIGIN https://your-vercel-domain.vercel.app
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import time
import uuid
import base64 as _b64
import secrets as _secrets
from functools import wraps
from typing import Any

try:
    from flask import Flask, jsonify, request
    from flask_cors import CORS
except ImportError:
    raise SystemExit("Run: pip install flask flask-cors")

try:
    import psycopg2
    import psycopg2.extras
    DB_DRIVER = "postgres"
except ImportError:
    raise SystemExit("Run: pip install psycopg2-binary")

# ---------------------------------------------------------------------------
# App + CORS
# ---------------------------------------------------------------------------
app = Flask(__name__)

ALLOWED_ORIGIN = os.environ.get("ALLOWED_ORIGIN", "*")
CORS(app, resources={r"/*": {"origins": ALLOWED_ORIGIN}}, supports_credentials=True)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
DATABASE_URL    = os.environ.get("DATABASE_URL", "")
JWT_SECRET_ENV  = os.environ.get("JWT_SECRET", "")
TOKEN_TTL       = 8 * 3600  # 8 hours

# ---------------------------------------------------------------------------
# Domain constants
# ---------------------------------------------------------------------------
ITEM_TYPES = ("Blanket", "Jacket", "Sweater", "Socks", "Gloves and hats", "Other")
CONDITIONS = ("new", "good", "fair")
URGENCIES  = ("low", "medium", "high", "critical")
URGENCY_RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3}


def utc_now() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def safe_pickup_area(address: str) -> str:
    pieces = [p.strip() for p in str(address or "").split(",") if p.strip()]
    return pieces[-1][:100] if len(pieces) >= 2 else "Area shared after claim"


def donation_status(item: dict) -> str:
    if item.get("cancelled"):
        return "cancelled"
    qty = int(item.get("quantity", 0))
    delivered = int(item.get("quantity_delivered", 0))
    if qty > 0 and delivered >= qty:
        return "delivered"
    if int(item.get("tasks_picked_up", 0)) > 0 or int(item.get("tasks_in_transit", 0)) > 0:
        return "in_transit"
    if int(item.get("quantity_remaining", qty)) < qty:
        return "claimed"
    return "available"


def request_status(item: dict) -> str:
    if item.get("cancelled"):
        return "cancelled"
    qty = int(item.get("quantity", 0))
    delivered = int(item.get("quantity_delivered", 0))
    if qty > 0 and delivered >= qty:
        return "fulfilled"
    if int(item.get("tasks_picked_up", 0)) > 0 or int(item.get("tasks_in_transit", 0)) > 0:
        return "in_transit"
    if int(item.get("quantity_remaining", qty)) < qty:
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
# Database connection
# ---------------------------------------------------------------------------
def get_db():
    """Return a psycopg2 connection. Each request gets its own connection."""
    if not DATABASE_URL:
        raise ApiError(503, "DB_NOT_CONFIGURED",
                       "DATABASE_URL is not set. Add it in Vercel environment variables.")
    conn = psycopg2.connect(DATABASE_URL, cursor_factory=psycopg2.extras.RealDictCursor)
    conn.autocommit = False
    return conn


def init_db():
    """
    Create all tables if they do not exist.
    Call once from the Vercel build step or manually via:
        DATABASE_URL=... python -c "from api.index import init_db; init_db()"
    """
    conn = get_db()
    cur  = conn.cursor()
    cur.execute("""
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
            cancelled          BOOLEAN NOT NULL DEFAULT FALSE,
            created_at         TEXT NOT NULL,
            updated_at         TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_donations_donor ON donations(donor_id, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_donations_open  ON donations(item_type, created_at)
            WHERE cancelled = FALSE AND quantity_remaining > 0;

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
            cancelled          BOOLEAN NOT NULL DEFAULT FALSE,
            created_at         TEXT NOT NULL,
            updated_at         TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_requests_shelter ON requests(shelter_id, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_requests_open    ON requests(item_type, urgency, created_at)
            WHERE cancelled = FALSE AND quantity_remaining > 0;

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

        CREATE INDEX IF NOT EXISTS idx_tasks_available ON tasks(urgency, created_at)
            WHERE status = 'available' AND volunteer_id IS NULL;
        CREATE INDEX IF NOT EXISTS idx_tasks_volunteer ON tasks(volunteer_id, updated_at DESC);

        CREATE TABLE IF NOT EXISTS stats (
            id         INTEGER PRIMARY KEY DEFAULT 1 CHECK (id = 1),
            donations  INTEGER NOT NULL DEFAULT 0,
            delivered  INTEGER NOT NULL DEFAULT 0,
            shelters   INTEGER NOT NULL DEFAULT 0,
            volunteers INTEGER NOT NULL DEFAULT 0
        );
        INSERT INTO stats (id) VALUES (1) ON CONFLICT DO NOTHING;
    """)
    conn.commit()
    cur.close()
    conn.close()


# ---------------------------------------------------------------------------
# JWT (HS256, no external library)
# ---------------------------------------------------------------------------
def _b64url_encode(data: bytes) -> str:
    return _b64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _b64url_decode(s: str) -> bytes:
    s += "=" * (-len(s) % 4)
    return _b64.urlsafe_b64decode(s)


def _get_secret() -> str:
    if not JWT_SECRET_ENV:
        raise ApiError(503, "JWT_NOT_CONFIGURED",
                       "JWT_SECRET is not set. Add it in Vercel environment variables.")
    return JWT_SECRET_ENV


def jwt_sign(payload: dict) -> str:
    secret = _get_secret()
    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    body   = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode())
    sig    = hmac.new(secret.encode(), f"{header}.{body}".encode(), hashlib.sha256).digest()
    return f"{header}.{body}.{_b64url_encode(sig)}"


def jwt_verify(token: str) -> dict:
    try:
        secret = _get_secret()
        h, b, s = token.split(".")
        expected = hmac.new(secret.encode(), f"{h}.{b}".encode(), hashlib.sha256).digest()
        given    = _b64url_decode(s)
        if not hmac.compare_digest(expected, given):
            return {}
        payload = json.loads(_b64url_decode(b))
        if payload.get("exp", 0) < time.time():
            return {}
        return payload
    except Exception:
        return {}


# ---------------------------------------------------------------------------
# Password hashing (PBKDF2-HMAC-SHA256)
# ---------------------------------------------------------------------------
def hash_password(password: str) -> str:
    salt = _secrets.token_hex(16)
    dk   = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 260_000)
    return f"pbkdf2:sha256:260000:{salt}:{dk.hex()}"


def verify_password(stored: str, candidate: str) -> bool:
    try:
        _, alg, iters, salt, dk_hex = stored.split(":")
        dk = hashlib.pbkdf2_hmac(alg, candidate.encode(), salt.encode(), int(iters))
        return hmac.compare_digest(dk.hex(), dk_hex)
    except Exception:
        return False


# ---------------------------------------------------------------------------
# API error
# ---------------------------------------------------------------------------
class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status  = status
        self.code    = code
        self.message = message


@app.errorhandler(ApiError)
def handle_api_error(exc: ApiError):
    return jsonify({"code": exc.code, "message": exc.message}), exc.status


@app.errorhandler(Exception)
def handle_unexpected(exc):
    app.logger.exception("Unhandled error")
    return jsonify({"code": "INTERNAL_ERROR", "message": "An unexpected error occurred."}), 500


# ---------------------------------------------------------------------------
# Auth decorator
# ---------------------------------------------------------------------------
def require_auth(allowed_roles: tuple | None = None):
    def decorator(f):
        @wraps(f)
        def wrapped(*args, **kwargs):
            auth = request.headers.get("Authorization", "")
            if not auth.startswith("Bearer "):
                raise ApiError(401, "UNAUTHENTICATED", "Please log in to continue.")
            claims = jwt_verify(auth[7:])
            if not claims:
                raise ApiError(401, "UNAUTHENTICATED", "Session expired. Please log in again.")
            uid  = claims.get("sub")
            role = claims.get("role")
            if not uid or role not in {"donor", "shelter", "volunteer"}:
                raise ApiError(401, "UNAUTHENTICATED", "Please log in to continue.")
            if allowed_roles and role not in allowed_roles:
                raise ApiError(403, "FORBIDDEN_ROLE",
                               "Your account does not have permission to perform this action.")
            return f(uid, role, *args, **kwargs)
        return wrapped
    return decorator


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------
def require_text(value: Any, field: str, *, minimum: int = 1, maximum: int = 200) -> str:
    if not isinstance(value, str):
        raise ApiError(400, "VALIDATION_ERROR", f"{field} must be text.")
    cleaned = value.strip()
    if len(cleaned) < minimum or len(cleaned) > maximum:
        raise ApiError(400, "VALIDATION_ERROR",
                       f"{field} must be between {minimum} and {maximum} characters.")
    return cleaned


def require_int(value: Any, field: str, *, max_value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ApiError(400, "VALIDATION_ERROR", f"{field} must be a whole number.")
    if value < 1 or value > max_value:
        raise ApiError(400, "VALIDATION_ERROR",
                       f"{field} must be between 1 and {max_value}.")
    return value


def optional_text(value: Any, field: str, *, maximum: int = 500) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ApiError(400, "VALIDATION_ERROR", f"{field} must be text.")
    return value.strip()[:maximum]


# ---------------------------------------------------------------------------
# View helpers
# ---------------------------------------------------------------------------
def donation_view(item: dict) -> dict:
    return {
        "donationId":        item["donation_id"],
        "donorId":           item["donor_id"],
        "itemType":          item["item_type"],
        "quantity":          int(item["quantity"]),
        "quantityRemaining": int(item["quantity_remaining"]),
        "quantityDelivered": int(item.get("quantity_delivered") or 0),
        "condition":         item["condition"],
        "pickupLocation":    item["pickup_location"],
        "description":       item.get("description", ""),
        "status":            donation_status(item),
        "createdAt":         item["created_at"],
        "updatedAt":         item["updated_at"],
    }


def donation_shelter_view(item: dict) -> dict:
    return {
        "donationId": item["donation_id"],
        "itemType":   item["item_type"],
        "quantity":   int(item["quantity_remaining"]),
        "condition":  item["condition"],
        "pickupArea": item.get("pickup_area") or safe_pickup_area(item.get("pickup_location", "")),
        "status":     donation_status(item),
        "createdAt":  item["created_at"],
    }


def request_view(item: dict) -> dict:
    return {
        "requestId":         item["request_id"],
        "shelterId":         item["shelter_id"],
        "shelterName":       item.get("shelter_name", "Shelter"),
        "itemType":          item["item_type"],
        "quantity":          int(item["quantity"]),
        "quantityRemaining": int(item["quantity_remaining"]),
        "quantityDelivered": int(item.get("quantity_delivered") or 0),
        "urgency":           item["urgency"],
        "location":          item["location"],
        "status":            request_status(item),
        "deliveryStatus":    request_delivery_status(item),
        "createdAt":         item["created_at"],
        "updatedAt":         item["updated_at"],
    }


def task_view(item: dict, *, reveal_address: bool) -> dict:
    return {
        "taskId":        item["task_id"],
        "donationId":    item["donation_id"],
        "requestId":     item["request_id"],
        "shelterName":   item.get("shelter_name", "Shelter"),
        "itemType":      item["item_type"],
        "quantity":      int(item["quantity"]),
        "condition":     item["condition"],
        "description":   item.get("description", "") if reveal_address else (
            "Delivery details available after claiming." if item.get("description") else ""
        ),
        "pickupLocation": item["pickup_location"] if reveal_address
                          else item.get("pickup_area", "Area shared after claim"),
        "destination":   item["destination"] if reveal_address
                         else safe_pickup_area(item["destination"]),
        "urgency":       item.get("urgency", "medium"),
        "status":        item["status"],
        "volunteerId":   item.get("volunteer_id"),
        "createdAt":     item["created_at"],
        "claimedAt":     item.get("claimed_at"),
        "deliveredAt":   item.get("delivered_at"),
        "updatedAt":     item["updated_at"],
    }


# ---------------------------------------------------------------------------
# Matching engine
# ---------------------------------------------------------------------------
def _try_allocate(cur, donation_id: str, request_id: str) -> bool:
    """Atomically reserve quantity on both sides and create a task."""
    cur.execute("SELECT * FROM donations WHERE donation_id=%s FOR UPDATE", (donation_id,))
    d = cur.fetchone()
    cur.execute("SELECT * FROM requests WHERE request_id=%s FOR UPDATE", (request_id,))
    r = cur.fetchone()
    if not d or not r:
        return False
    if d["cancelled"] or r["cancelled"]:
        return False
    if d["item_type"] != r["item_type"]:
        return False
    amount = min(int(d["quantity_remaining"]), int(r["quantity_remaining"]))
    if amount <= 0:
        return False

    now     = utc_now()
    task_id = str(uuid.uuid4())
    cur.execute("""
        UPDATE donations SET quantity_remaining = quantity_remaining - %s, updated_at = %s
        WHERE donation_id = %s AND quantity_remaining = %s AND cancelled = FALSE
    """, (amount, now, donation_id, int(d["quantity_remaining"])))
    if cur.rowcount != 1:
        return False
    cur.execute("""
        UPDATE requests SET quantity_remaining = quantity_remaining - %s, updated_at = %s
        WHERE request_id = %s AND quantity_remaining = %s AND cancelled = FALSE
    """, (amount, now, request_id, int(r["quantity_remaining"])))
    if cur.rowcount != 1:
        return False
    cur.execute("""
        INSERT INTO tasks (task_id, donation_id, request_id, shelter_name, item_type,
            quantity, condition, description, pickup_location, pickup_area,
            destination, urgency, status, created_at, updated_at)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'available',%s,%s)
    """, (
        task_id, donation_id, request_id,
        r["shelter_name"], d["item_type"], amount, d["condition"],
        d.get("description", ""), d["pickup_location"],
        d.get("pickup_area") or safe_pickup_area(d["pickup_location"]),
        r["location"], r["urgency"], now, now,
    ))
    return True


def _match_donation(cur, donation_id: str, max_alloc: int = 10) -> int:
    cur.execute("SELECT * FROM donations WHERE donation_id=%s", (donation_id,))
    d = cur.fetchone()
    if not d or d["cancelled"] or int(d["quantity_remaining"]) <= 0:
        return 0
    cur.execute("""
        SELECT * FROM requests
        WHERE item_type=%s AND cancelled=FALSE AND quantity_remaining>0
        ORDER BY CASE urgency WHEN 'critical' THEN 0 WHEN 'high' THEN 1
                              WHEN 'medium'   THEN 2 ELSE 3 END, created_at
        LIMIT 100
    """, (d["item_type"],))
    allocated = 0
    for cand in cur.fetchall():
        if allocated >= max_alloc:
            break
        if _try_allocate(cur, donation_id, cand["request_id"]):
            allocated += 1
        cur.execute("SELECT quantity_remaining FROM donations WHERE donation_id=%s", (donation_id,))
        row = cur.fetchone()
        if not row or int(row["quantity_remaining"]) <= 0:
            break
    return allocated


def _match_request(cur, request_id: str, max_alloc: int = 10) -> int:
    cur.execute("SELECT * FROM requests WHERE request_id=%s", (request_id,))
    r = cur.fetchone()
    if not r or r["cancelled"] or int(r["quantity_remaining"]) <= 0:
        return 0
    cur.execute("""
        SELECT * FROM donations
        WHERE item_type=%s AND cancelled=FALSE AND quantity_remaining>0
        ORDER BY created_at LIMIT 100
    """, (r["item_type"],))
    allocated = 0
    for cand in cur.fetchall():
        if allocated >= max_alloc:
            break
        if _try_allocate(cur, cand["donation_id"], request_id):
            allocated += 1
        cur.execute("SELECT quantity_remaining FROM requests WHERE request_id=%s", (request_id,))
        row = cur.fetchone()
        if not row or int(row["quantity_remaining"]) <= 0:
            break
    return allocated


# ---------------------------------------------------------------------------
# Routes — health
# ---------------------------------------------------------------------------
@app.route("/api/", methods=["GET"])
@app.route("/api", methods=["GET"])
def health():
    return jsonify({"status": "ok", "mode": "vercel", "message": "Blanket Run API is running."})


# ---------------------------------------------------------------------------
# Routes — Auth
# ---------------------------------------------------------------------------
@app.route("/api/auth/register", methods=["POST"])
def register():
    body     = request.get_json(force=True, silent=True) or {}
    email    = require_text(body.get("email"), "email", minimum=6, maximum=254).lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise ApiError(400, "VALIDATION_ERROR", "Enter a valid email address.")
    password = body.get("password")
    if not isinstance(password, str) or len(password) < 8 or len(password) > 128:
        raise ApiError(400, "WEAK_PASSWORD", "Password must be between 8 and 128 characters.")
    full_name    = require_text(body.get("fullName"), "fullName", minimum=2, maximum=80)
    role         = body.get("role")
    if role not in {"donor", "shelter", "volunteer"}:
        raise ApiError(400, "VALIDATION_ERROR", "role must be donor, shelter or volunteer.")
    shelter_name = ""
    location     = ""
    phone        = ""
    if role == "shelter":
        shelter_name = require_text(body.get("shelterName") or full_name,
                                    "shelterName", minimum=2, maximum=100)
        location     = require_text(body.get("location"), "location", minimum=5, maximum=200)
        phone        = optional_text(body.get("phone"), "phone", maximum=25)

    conn = get_db()
    cur  = conn.cursor()
    try:
        cur.execute("SELECT user_id FROM users WHERE email=%s", (email,))
        if cur.fetchone():
            raise ApiError(409, "EMAIL_EXISTS", "An account with this email already exists.")
        user_id = str(uuid.uuid4())
        now     = utc_now()
        cur.execute("""
            INSERT INTO users (user_id, email, full_name, role, password,
                               shelter_name, location, phone, created_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
        """, (user_id, email, full_name, role, hash_password(password),
              shelter_name, location, phone, now))
        if role == "shelter":
            cur.execute("UPDATE stats SET shelters=shelters+1 WHERE id=1")
        elif role == "volunteer":
            cur.execute("UPDATE stats SET volunteers=volunteers+1 WHERE id=1")
        conn.commit()
        return jsonify({"userId": user_id, "email": email, "role": role}), 201
    except ApiError:
        conn.rollback()
        raise
    except Exception:
        conn.rollback()
        app.logger.exception("register failed")
        raise ApiError(500, "INTERNAL_ERROR", "Could not create the account. Please try again.")
    finally:
        cur.close(); conn.close()


@app.route("/api/auth/login", methods=["POST"])
def login():
    body     = request.get_json(force=True, silent=True) or {}
    email    = require_text(body.get("email"), "email", minimum=6, maximum=254).lower()
    password = body.get("password")
    if not isinstance(password, str) or not password:
        raise ApiError(400, "VALIDATION_ERROR", "Password is required.")
    conn = get_db()
    cur  = conn.cursor()
    try:
        cur.execute("SELECT * FROM users WHERE email=%s", (email,))
        row = cur.fetchone()
        if not row or not verify_password(row["password"], password):
            raise ApiError(401, "UNAUTHENTICATED", "Incorrect email or password.")
        now_ts  = int(time.time())
        payload = {"sub": row["user_id"], "email": email, "role": row["role"],
                   "iat": now_ts, "exp": now_ts + TOKEN_TTL}
        token   = jwt_sign(payload)
        return jsonify({
            "idToken":   token,
            "expiresIn": TOKEN_TTL,
            "user": {
                "userId":   row["user_id"],
                "email":    row["email"],
                "fullName": row["full_name"],
                "role":     row["role"],
            },
        })
    finally:
        cur.close(); conn.close()


@app.route("/api/me", methods=["GET"])
@require_auth()
def me(user_id, role):
    conn = get_db()
    cur  = conn.cursor()
    try:
        cur.execute("SELECT * FROM users WHERE user_id=%s", (user_id,))
        row = cur.fetchone()
        if not row:
            raise ApiError(404, "NOT_FOUND", "User profile was not found.")
        return jsonify({
            "userId":      row["user_id"],
            "email":       row["email"],
            "fullName":    row["full_name"],
            "role":        row["role"],
            "shelterName": row.get("shelter_name") or "",
            "location":    row.get("location") or "",
            "phone":       row.get("phone") or "",
            "createdAt":   row["created_at"],
        })
    finally:
        cur.close(); conn.close()


# ---------------------------------------------------------------------------
# Routes — Stats
# ---------------------------------------------------------------------------
@app.route("/api/stats", methods=["GET"])
def stats():
    conn = get_db()
    cur  = conn.cursor()
    try:
        cur.execute("SELECT * FROM stats WHERE id=1")
        row = cur.fetchone() or {}
        return jsonify({
            "donations": int(row.get("donations") or 0),
            "delivered": int(row.get("delivered") or 0),
            "shelters":  int(row.get("shelters")  or 0),
            "volunteers":int(row.get("volunteers") or 0),
        })
    finally:
        cur.close(); conn.close()


# ---------------------------------------------------------------------------
# Routes — Donations
# ---------------------------------------------------------------------------
@app.route("/api/donations", methods=["GET"])
@require_auth()
def list_donations(user_id, role):
    conn = get_db()
    cur  = conn.cursor()
    try:
        if role == "donor":
            cur.execute(
                "SELECT * FROM donations WHERE donor_id=%s ORDER BY created_at DESC LIMIT 100",
                (user_id,))
            return jsonify({"items": [donation_view(dict(r)) for r in cur.fetchall()]})
        # shelter / volunteer see available supply
        cur.execute("""
            SELECT * FROM donations
            WHERE cancelled=FALSE AND quantity_remaining>0
            ORDER BY created_at DESC LIMIT 100
        """)
        return jsonify({"items": [donation_shelter_view(dict(r)) for r in cur.fetchall()]})
    finally:
        cur.close(); conn.close()


@app.route("/api/donations", methods=["POST"])
@require_auth(allowed_roles=("donor",))
def create_donation(user_id, role):
    body      = request.get_json(force=True, silent=True) or {}
    item_type = body.get("itemType")
    if item_type not in ITEM_TYPES:
        raise ApiError(400, "VALIDATION_ERROR", "itemType must be one of the supported item types.")
    quantity  = require_int(body.get("quantity"), "quantity", max_value=500)
    condition = body.get("condition")
    if condition not in CONDITIONS:
        raise ApiError(400, "VALIDATION_ERROR", "condition must be new, good or fair.")
    pickup      = require_text(body.get("pickupLocation"), "pickupLocation", minimum=5, maximum=200)
    description = optional_text(body.get("description"), "description", maximum=500)

    conn = get_db()
    cur  = conn.cursor()
    try:
        did = str(uuid.uuid4())
        now = utc_now()
        cur.execute("""
            INSERT INTO donations (donation_id, donor_id, item_type, quantity, quantity_remaining,
                condition, pickup_location, pickup_area, description, created_at, updated_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        """, (did, user_id, item_type, quantity, quantity, condition,
              pickup, safe_pickup_area(pickup), description, now, now))
        cur.execute("UPDATE stats SET donations=donations+1 WHERE id=1")
        # run matching inside the same transaction
        _match_donation(cur, did)
        conn.commit()
        cur.execute("SELECT * FROM donations WHERE donation_id=%s", (did,))
        return jsonify(donation_view(dict(cur.fetchone()))), 201
    except ApiError:
        conn.rollback(); raise
    except Exception:
        conn.rollback()
        app.logger.exception("create_donation failed")
        raise ApiError(500, "INTERNAL_ERROR", "Could not add this donation. Please try again.")
    finally:
        cur.close(); conn.close()


@app.route("/api/donations/<donation_id>", methods=["GET"])
@require_auth()
def get_donation(user_id, role, donation_id):
    conn = get_db()
    cur  = conn.cursor()
    try:
        cur.execute("SELECT * FROM donations WHERE donation_id=%s", (donation_id,))
        row = cur.fetchone()
        if not row:
            raise ApiError(404, "NOT_FOUND", "Donation was not found.")
        item = dict(row)
        if role == "donor":
            if item["donor_id"] != user_id:
                raise ApiError(404, "NOT_FOUND", "Donation was not found.")
            return jsonify(donation_view(item))
        if int(item["quantity_remaining"]) <= 0 or item["cancelled"]:
            raise ApiError(404, "NOT_FOUND", "Donation is no longer available.")
        return jsonify(donation_shelter_view(item))
    finally:
        cur.close(); conn.close()


@app.route("/api/donations/<donation_id>/status", methods=["PATCH"])
@require_auth(allowed_roles=("donor",))
def update_donation_status(user_id, role, donation_id):
    body = request.get_json(force=True, silent=True) or {}
    if body.get("status") != "cancelled":
        raise ApiError(400, "STATUS_NOT_SETTABLE", "Donors can only cancel an unmatched donation.")
    conn = get_db()
    cur  = conn.cursor()
    try:
        cur.execute("SELECT * FROM donations WHERE donation_id=%s FOR UPDATE", (donation_id,))
        row = cur.fetchone()
        if not row or row["donor_id"] != user_id:
            raise ApiError(404, "NOT_FOUND", "Donation was not found.")
        item = dict(row)
        if item["cancelled"]:
            return jsonify(donation_view(item))
        if int(item["quantity_remaining"]) != int(item["quantity"]):
            raise ApiError(409, "NOT_CANCELLABLE",
                           "This donation cannot be cancelled after any quantity has been matched.")
        cur.execute(
            "UPDATE donations SET cancelled=TRUE, updated_at=%s WHERE donation_id=%s AND donor_id=%s",
            (utc_now(), donation_id, user_id))
        conn.commit()
        cur.execute("SELECT * FROM donations WHERE donation_id=%s", (donation_id,))
        return jsonify(donation_view(dict(cur.fetchone())))
    except ApiError:
        conn.rollback(); raise
    except Exception:
        conn.rollback(); raise
    finally:
        cur.close(); conn.close()


# ---------------------------------------------------------------------------
# Routes — Requests
# ---------------------------------------------------------------------------
@app.route("/api/requests", methods=["GET"])
@require_auth(allowed_roles=("shelter",))
def list_requests(user_id, role):
    conn = get_db()
    cur  = conn.cursor()
    try:
        cur.execute(
            "SELECT * FROM requests WHERE shelter_id=%s ORDER BY created_at DESC LIMIT 100",
            (user_id,))
        return jsonify({"items": [request_view(dict(r)) for r in cur.fetchall()]})
    finally:
        cur.close(); conn.close()


@app.route("/api/requests", methods=["POST"])
@require_auth(allowed_roles=("shelter",))
def create_request(user_id, role):
    body      = request.get_json(force=True, silent=True) or {}
    item_type = body.get("itemType")
    if item_type not in ITEM_TYPES:
        raise ApiError(400, "VALIDATION_ERROR", "itemType must be one of the supported item types.")
    quantity = require_int(body.get("quantity"), "quantity", max_value=1000)
    urgency  = body.get("urgency")
    if urgency not in URGENCIES:
        raise ApiError(400, "VALIDATION_ERROR", "urgency must be low, medium, high or critical.")
    location = require_text(body.get("location"), "location", minimum=5, maximum=200)

    conn = get_db()
    cur  = conn.cursor()
    try:
        cur.execute("SELECT full_name, shelter_name FROM users WHERE user_id=%s", (user_id,))
        u = cur.fetchone()
        if not u:
            raise ApiError(404, "NOT_FOUND", "User profile was not found.")
        shelter_name = u["shelter_name"] or u["full_name"] or "Shelter"
        rid = str(uuid.uuid4())
        now = utc_now()
        cur.execute("""
            INSERT INTO requests (request_id, shelter_id, shelter_name, item_type, quantity,
                quantity_remaining, urgency, location, created_at, updated_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        """, (rid, user_id, shelter_name, item_type, quantity, quantity, urgency, location, now, now))
        _match_request(cur, rid)
        conn.commit()
        cur.execute("SELECT * FROM requests WHERE request_id=%s", (rid,))
        return jsonify(request_view(dict(cur.fetchone()))), 201
    except ApiError:
        conn.rollback(); raise
    except Exception:
        conn.rollback()
        app.logger.exception("create_request failed")
        raise ApiError(500, "INTERNAL_ERROR", "Could not create this request. Please try again.")
    finally:
        cur.close(); conn.close()


@app.route("/api/requests/<request_id>", methods=["GET"])
@require_auth(allowed_roles=("shelter",))
def get_request(user_id, role, request_id):
    conn = get_db()
    cur  = conn.cursor()
    try:
        cur.execute("SELECT * FROM requests WHERE request_id=%s", (request_id,))
        row = cur.fetchone()
        if not row or row["shelter_id"] != user_id:
            raise ApiError(404, "NOT_FOUND", "Request was not found.")
        return jsonify(request_view(dict(row)))
    finally:
        cur.close(); conn.close()


@app.route("/api/requests/<request_id>/status", methods=["PATCH"])
@require_auth(allowed_roles=("shelter",))
def update_request_status(user_id, role, request_id):
    body = request.get_json(force=True, silent=True) or {}
    if body.get("status") != "cancelled":
        raise ApiError(400, "STATUS_NOT_SETTABLE", "Shelters can only cancel an unmatched request.")
    conn = get_db()
    cur  = conn.cursor()
    try:
        cur.execute("SELECT * FROM requests WHERE request_id=%s FOR UPDATE", (request_id,))
        row = cur.fetchone()
        if not row or row["shelter_id"] != user_id:
            raise ApiError(404, "NOT_FOUND", "Request was not found.")
        item = dict(row)
        if item["cancelled"]:
            return jsonify(request_view(item))
        if int(item["quantity_remaining"]) != int(item["quantity"]):
            raise ApiError(409, "NOT_CANCELLABLE",
                           "This request cannot be cancelled after any quantity has been matched.")
        cur.execute(
            "UPDATE requests SET cancelled=TRUE, updated_at=%s WHERE request_id=%s AND shelter_id=%s",
            (utc_now(), request_id, user_id))
        conn.commit()
        cur.execute("SELECT * FROM requests WHERE request_id=%s", (request_id,))
        return jsonify(request_view(dict(cur.fetchone())))
    except ApiError:
        conn.rollback(); raise
    except Exception:
        conn.rollback(); raise
    finally:
        cur.close(); conn.close()


# ---------------------------------------------------------------------------
# Routes — Tasks
# ---------------------------------------------------------------------------
@app.route("/api/tasks/available", methods=["GET"])
@require_auth(allowed_roles=("volunteer",))
def available_tasks(user_id, role):
    conn = get_db()
    cur  = conn.cursor()
    try:
        cur.execute("""
            SELECT * FROM tasks
            WHERE status='available' AND volunteer_id IS NULL
            ORDER BY CASE urgency WHEN 'critical' THEN 0 WHEN 'high' THEN 1
                                  WHEN 'medium' THEN 2 ELSE 3 END, created_at
            LIMIT 100
        """)
        return jsonify({"items": [task_view(dict(r), reveal_address=False)
                                  for r in cur.fetchall()]})
    finally:
        cur.close(); conn.close()


@app.route("/api/tasks/mine", methods=["GET"])
@require_auth(allowed_roles=("volunteer",))
def my_tasks(user_id, role):
    conn = get_db()
    cur  = conn.cursor()
    try:
        cur.execute(
            "SELECT * FROM tasks WHERE volunteer_id=%s ORDER BY updated_at DESC LIMIT 100",
            (user_id,))
        return jsonify({"items": [task_view(dict(r), reveal_address=True)
                                  for r in cur.fetchall()]})
    finally:
        cur.close(); conn.close()


@app.route("/api/tasks/<task_id>/claim", methods=["POST"])
@require_auth(allowed_roles=("volunteer",))
def claim_task(user_id, role, task_id):
    conn = get_db()
    cur  = conn.cursor()
    try:
        # Serializable isolation prevents two concurrent claims on the same row
        conn.set_isolation_level(psycopg2.extensions.ISOLATION_LEVEL_SERIALIZABLE)
        cur.execute("SELECT * FROM tasks WHERE task_id=%s FOR UPDATE", (task_id,))
        row = cur.fetchone()
        if not row:
            raise ApiError(404, "NOT_FOUND", "Delivery task was not found.")
        task = dict(row)
        # Idempotent retry by the same volunteer
        if (task.get("volunteer_id") == user_id and
                task["status"] in ("assigned", "picked_up", "in_transit", "delivered")):
            return jsonify(task_view(task, reveal_address=True))
        if task["status"] != "available" or task.get("volunteer_id"):
            raise ApiError(409, "TASK_ALREADY_CLAIMED",
                           "Another volunteer has already claimed this task.")
        now = utc_now()
        cur.execute("""
            UPDATE tasks SET status='assigned', volunteer_id=%s, claimed_at=%s, updated_at=%s
            WHERE task_id=%s AND status='available' AND volunteer_id IS NULL
        """, (user_id, now, now, task_id))
        if cur.rowcount != 1:
            raise ApiError(409, "TASK_ALREADY_CLAIMED",
                           "Another volunteer claimed this task at the same time.")
        cur.execute(
            "UPDATE donations SET tasks_assigned=tasks_assigned+1, updated_at=%s WHERE donation_id=%s",
            (now, task["donation_id"]))
        cur.execute(
            "UPDATE requests SET tasks_assigned=tasks_assigned+1, updated_at=%s WHERE request_id=%s",
            (now, task["request_id"]))
        conn.commit()
        cur.execute("SELECT * FROM tasks WHERE task_id=%s", (task_id,))
        return jsonify(task_view(dict(cur.fetchone()), reveal_address=True))
    except ApiError:
        conn.rollback(); raise
    except Exception:
        conn.rollback()
        app.logger.exception("claim_task failed")
        raise ApiError(500, "INTERNAL_ERROR", "Could not claim this task. Please try again.")
    finally:
        cur.close(); conn.close()


@app.route("/api/tasks/<task_id>/status", methods=["PATCH"])
@require_auth(allowed_roles=("volunteer",))
def update_task_status(user_id, role, task_id):
    body       = request.get_json(force=True, silent=True) or {}
    new_status = body.get("status")
    allowed    = {"picked_up": "assigned", "in_transit": "picked_up", "delivered": "in_transit"}
    if new_status not in allowed:
        raise ApiError(400, "VALIDATION_ERROR",
                       "status must be picked_up, in_transit or delivered.")
    conn = get_db()
    cur  = conn.cursor()
    try:
        cur.execute("SELECT * FROM tasks WHERE task_id=%s FOR UPDATE", (task_id,))
        row = cur.fetchone()
        if not row or row["volunteer_id"] != user_id:
            raise ApiError(404, "NOT_FOUND", "Delivery task was not found.")
        task    = dict(row)
        current = task["status"]
        if current == new_status:
            return jsonify(task_view(task, reveal_address=True))
        if current != allowed[new_status]:
            raise ApiError(409, "INVALID_TRANSITION",
                           f"Task status must move from {allowed[new_status]} to {new_status}.")
        now = utc_now()
        if new_status == "delivered":
            cur.execute(
                "UPDATE tasks SET status=%s, updated_at=%s, delivered_at=%s WHERE task_id=%s",
                (new_status, now, now, task_id))
        else:
            cur.execute("UPDATE tasks SET status=%s, updated_at=%s WHERE task_id=%s",
                        (new_status, now, task_id))
        qty = int(task["quantity"])
        if new_status == "picked_up":
            cur.execute("""UPDATE donations SET
                tasks_assigned=GREATEST(0,tasks_assigned-1),
                tasks_picked_up=tasks_picked_up+1, updated_at=%s WHERE donation_id=%s""",
                        (now, task["donation_id"]))
            cur.execute("""UPDATE requests SET
                tasks_assigned=GREATEST(0,tasks_assigned-1),
                tasks_picked_up=tasks_picked_up+1, updated_at=%s WHERE request_id=%s""",
                        (now, task["request_id"]))
        elif new_status == "in_transit":
            cur.execute("""UPDATE donations SET
                tasks_picked_up=GREATEST(0,tasks_picked_up-1),
                tasks_in_transit=tasks_in_transit+1, updated_at=%s WHERE donation_id=%s""",
                        (now, task["donation_id"]))
            cur.execute("""UPDATE requests SET
                tasks_picked_up=GREATEST(0,tasks_picked_up-1),
                tasks_in_transit=tasks_in_transit+1, updated_at=%s WHERE request_id=%s""",
                        (now, task["request_id"]))
        elif new_status == "delivered":
            cur.execute("""UPDATE donations SET
                tasks_in_transit=GREATEST(0,tasks_in_transit-1),
                quantity_delivered=quantity_delivered+%s, updated_at=%s WHERE donation_id=%s""",
                        (qty, now, task["donation_id"]))
            cur.execute("""UPDATE requests SET
                tasks_in_transit=GREATEST(0,tasks_in_transit-1),
                quantity_delivered=quantity_delivered+%s, updated_at=%s WHERE request_id=%s""",
                        (qty, now, task["request_id"]))
            cur.execute("UPDATE stats SET delivered=delivered+1 WHERE id=1")
        conn.commit()
        cur.execute("SELECT * FROM tasks WHERE task_id=%s", (task_id,))
        return jsonify(task_view(dict(cur.fetchone()), reveal_address=True))
    except ApiError:
        conn.rollback(); raise
    except Exception:
        conn.rollback()
        app.logger.exception("update_task_status failed")
        raise ApiError(500, "INTERNAL_ERROR", "Could not update delivery status. Please try again.")
    finally:
        cur.close(); conn.close()


# ---------------------------------------------------------------------------
# CORS preflight catch-all
# ---------------------------------------------------------------------------
@app.route("/api/<path:path>", methods=["OPTIONS"])
def preflight(path):
    return "", 204


# ---------------------------------------------------------------------------
# Local dev entry point (not used by Vercel)
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5001))
    print(f"\n✅  Blanket Run Vercel API (dev mode) on http://localhost:{port}")
    print("   Set DATABASE_URL and JWT_SECRET in your environment.\n")
    app.run(host="0.0.0.0", port=port, debug=True)
