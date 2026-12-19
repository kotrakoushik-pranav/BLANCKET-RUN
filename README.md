# Blanket Run

**Donate warmth. Deliver hope.**

Blanket Run connects winter-supply donors, shelters and delivery volunteers on one shared platform. A donor lists items, a shelter posts a request, the system matches them automatically, and a volunteer claims and completes the delivery — with every status update visible in real time.

Built for **WeMakeDevs Winter Hacks 2026**.

---

## Features

| Role | Capabilities |
|---|---|
| **Donor** | Register, list donations with pickup address, track status through to delivery, cancel unmatched donations |
| **Shelter** | Register with shelter profile, post supply requests with urgency, view available donations, track fulfilment progress |
| **Volunteer** | View available delivery tasks, claim a task (atomic — only one volunteer wins), update status through Picked Up → In Transit → Delivered |

**Platform features**

- Automatic donation ↔ request matching by item type and urgency priority
- Partial-quantity matching (donation of 10 can fill a request of 5, leaving 5 available)
- Duplicate-claim prevention enforced server-side with `SELECT FOR UPDATE` + serializable isolation
- Role-based access control on every API route
- Address privacy: volunteers see only a coarse area before claiming; exact address revealed only after a successful claim

---

## Technology stack

| Layer | Local development | Production (Vercel) |
|---|---|---|
| Frontend | Plain HTML / CSS / JS (no build step) | Vercel static hosting |
| API | Flask + SQLite (`backend/local_server.py`) | Flask on Vercel Python Functions (`api/index.py`) |
| Database | SQLite (local file) | PostgreSQL on [Neon](https://neon.tech) (free tier) |
| Auth | HS256 JWT, PBKDF2-SHA256 passwords | Same — secret from `JWT_SECRET` env var |
| AWS path | Preserved in `backend/` | SAM deploy when ready (`backend/template.yaml`) |

---

## Repository structure

```
blanket-run/
│
├── api/
│   └── index.py              ← Vercel Python Function (Flask, PostgreSQL)
│
├── frontend/                 ← All HTML/CSS/JS — no build step
│   ├── index.html            Landing page + auth modal
│   ├── donor.html / .js      Donor dashboard
│   ├── shelter.html / .js    Shelter dashboard
│   ├── volunteer.html / .js  Volunteer dashboard
│   ├── style.css             Design system (winter theme)
│   ├── config.js             API_BASE switch (local ↔ Vercel)
│   ├── api.js                Fetch wrapper — all backend calls
│   ├── auth-ui.js            Landing page auth modal + live stats
│   └── common.js             Shared UI helpers
│
├── backend/                  ← AWS production path (preserved)
│   ├── local_server.py       Flask + SQLite local dev server
│   ├── src/
│   │   ├── app.py            AWS Lambda handler
│   │   └── domain.py         Pure domain logic (shared)
│   ├── tests/                8 unit tests (all pass)
│   ├── template.yaml         AWS SAM / CloudFormation
│   └── requirements.txt      boto3 (AWS runtime)
│
├── requirements.txt          ← Vercel reads this (flask, flask-cors, psycopg2-binary)
├── vercel.json               Routing: /api/* → Flask function, /* → frontend/
├── .env.example              Every required env var documented
├── .gitignore
└── README.md
```

---

## Local development (SQLite, no cloud needed)

### 1. Set up Python environment

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install flask flask-cors boto3
```

If PowerShell blocks activation:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

### 2. Start the local server

```powershell
# From backend/ with venv active
python local_server.py
```

Server starts on `http://localhost:5000`. The SQLite database is created automatically.

### 3. Open the frontend

In `frontend/config.js`, confirm `LOCAL_MODE = true`. Then open `frontend/index.html` with VS Code Live Server or double-click it.

### 4. Run the tests

```powershell
cd backend
python -m unittest discover -s tests -v
# Expected: 8 tests, 0 failures
```

---

## Vercel deployment (PostgreSQL on Neon)

### Step 1 — Create a Neon database

1. Go to [neon.tech](https://neon.tech) and create a free account.
2. Create a new project (any region).
3. On the dashboard, copy the **Connection string**. It looks like:
   ```
   postgresql://user:password@ep-xxx.us-east-2.aws.neon.tech/neondb?sslmode=require
   ```
4. Initialise the schema once — run this from your local machine with the venv active:
   ```powershell
   $env:DATABASE_URL = "postgresql://user:password@ep-xxx..."
   $env:JWT_SECRET   = "any-temporary-secret"
   cd "C:\path\to\blanket-run"
   .venv\Scripts\python -c "import sys; sys.path.insert(0,'api'); from index import init_db; init_db(); print('Schema created.')"
   ```

### Step 2 — Generate a JWT secret

```powershell
# PowerShell
-join ((1..32) | ForEach-Object { '{0:x}' -f (Get-Random -Max 256) })
```

Or on any terminal:
```bash
openssl rand -hex 32
```

Save the output — you will paste it into Vercel next.

### Step 3 — Import the repo into Vercel

1. Go to [vercel.com/new](https://vercel.com/new).
2. Click **Import Git Repository** → select `dogiparthianiruth/blanket-run`.
3. On the configuration screen:
   - **Framework Preset**: `Other`
   - **Root Directory**: `.` (repo root — leave as default)
   - **Build Command**: leave blank
   - **Output Directory**: leave blank
4. Before clicking Deploy, open **Environment Variables** and add:

   | Name | Value | Environments |
   |---|---|---|
   | `DATABASE_URL` | `postgresql://...` (your Neon string) | Production, Preview, Development |
   | `JWT_SECRET` | (your 32-char hex string) | Production, Preview, Development |
   | `ALLOWED_ORIGIN` | `*` (tighten to your domain after first deploy) | Production, Preview, Development |

5. Click **Deploy**.

### Step 4 — Verify the deployment

After deploy completes, open:

```
https://your-project.vercel.app/api/
```

Expected response:
```json
{"message": "Blanket Run API is running.", "mode": "vercel", "status": "ok"}
```

Then open `https://your-project.vercel.app` — you should see the landing page with live stats.

### Step 5 — Tighten CORS (optional but recommended)

Once your Vercel domain is confirmed, update `ALLOWED_ORIGIN` in Vercel environment variables to your exact domain, e.g. `https://blanket-run.vercel.app`, and redeploy.

---

## Environment variables reference

| Variable | Required | Description |
|---|---|---|
| `DATABASE_URL` | Yes (Vercel) | PostgreSQL connection string from Neon |
| `JWT_SECRET` | Yes (Vercel) | HS256 signing secret — min 32 random chars |
| `ALLOWED_ORIGIN` | Recommended | CORS allowed origin — set to your Vercel domain |
| `PORT` | Local only | Override port for `local_server.py` (default 5000) |

All production variables are set in the **Vercel dashboard**, never in source code.

---

## API reference

All endpoints are served at `/api/*` on Vercel and at `http://localhost:5000` locally.

### Public

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/auth/register` | Create account (`donor`, `shelter`, `volunteer`) |
| `POST` | `/api/auth/login` | Log in → returns `idToken` + user object |
| `GET` | `/api/stats` | Live platform statistics |

### Authenticated (`Authorization: Bearer <token>`)

| Method | Path | Roles | Description |
|---|---|---|---|
| `GET` | `/api/me` | all | Current user profile |
| `GET` | `/api/donations` | donor, shelter | Donor: own donations. Shelter/volunteer: available supply |
| `POST` | `/api/donations` | donor | Create a donation |
| `GET` | `/api/donations/{id}` | donor, shelter | Get one donation |
| `PATCH` | `/api/donations/{id}/status` | donor | Cancel unmatched donation |
| `GET` | `/api/requests` | shelter | List own requests |
| `POST` | `/api/requests` | shelter | Create a supply request |
| `GET` | `/api/requests/{id}` | shelter | Get one request |
| `PATCH` | `/api/requests/{id}/status` | shelter | Cancel unmatched request |
| `GET` | `/api/tasks/available` | volunteer | List unclaimed tasks (coarse locations) |
| `GET` | `/api/tasks/mine` | volunteer | List own tasks (full addresses) |
| `POST` | `/api/tasks/{id}/claim` | volunteer | Atomically claim a task |
| `PATCH` | `/api/tasks/{id}/status` | volunteer | Advance: `picked_up` → `in_transit` → `delivered` |

### Status progressions

```
Donation:  available → claimed → in_transit → delivered  (or cancelled)
Request:   pending   → matched → in_transit → fulfilled  (or cancelled)
Task:      available → assigned → picked_up → in_transit → delivered
```

---

## Architecture overview

### Vercel (production)

```
Browser
  │  HTTPS  (same domain)
  ├── GET /             → Vercel CDN → frontend/index.html
  ├── GET /style.css    → Vercel CDN → frontend/style.css
  └── POST /api/...     → Vercel Python Function → api/index.py
                                │
                                └── psycopg2 → Neon PostgreSQL
```

Authentication flows entirely through the Flask function — the browser stores an HS256 JWT in `sessionStorage` and sends it as a `Bearer` token on every protected request. The function validates the signature and expiry before touching the database.

### Local development

```
Browser (file:// or Live Server)
  │  fetch()
  └── http://localhost:5000/...  → Flask (backend/local_server.py)
                                        │
                                        └── sqlite3 → blanket_run_local.db
```

### AWS path (preserved for future use)

```
Browser
  │  HTTPS  │  Cognito JWT
  └── API Gateway → Lambda (backend/src/app.py) → DynamoDB
```

The AWS Lambda handler and the Vercel Flask function implement the same API contract defined in `backend/API_CONTRACT.md`. Switching between them requires only updating `API_BASE` in `frontend/config.js`.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `API_BASE is not set` in browser | Check `frontend/config.js` — `API_BASE` must not be empty |
| Vercel function returns 503 `DB_NOT_CONFIGURED` | `DATABASE_URL` not set in Vercel environment variables |
| Vercel function returns 503 `JWT_NOT_CONFIGURED` | `JWT_SECRET` not set in Vercel environment variables |
| `Cannot reach the server` locally | Start backend: `cd backend && python local_server.py` |
| Stats show info banner on landing page | Backend not running or `DATABASE_URL` not set |
| PowerShell blocks `.ps1` activation | `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` |
| Port 5000 in use locally | `$env:PORT=5001; python local_server.py` and set `LOCAL_API` in `config.js` |
| Schema errors on Neon after first deploy | Re-run `init_db()` — it uses `CREATE TABLE IF NOT EXISTS` and is safe to run repeatedly |
