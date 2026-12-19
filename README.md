 # 🧣 Blanket Run
### Donate Warmth. Deliver Hope.

**A technology-powered humanitarian platform connecting winter essentials with the people who need them most.**

<p align="center">
  <strong>WeMakeDevs Winter Hacks 2026</strong>
</p>

---

## 🌍 About the Project

Blanket Run is a humanitarian donation and delivery coordination platform designed to make winter relief more accessible, organized, and efficient.

Every winter, many people struggle to access essential supplies such as blankets, jackets, sweaters, socks, and other winter necessities. At the same time, individuals and organizations are willing to donate these resources, but connecting available donations with the right people can be difficult.

**Blanket Run bridges this gap.**

The platform connects three important groups:

- **Donors:** People who want to contribute winter essentials.
- **Shelters:** Organizations that need winter supplies for the communities they support.
- **Volunteers:** Individuals who help collect and deliver donations.

Through automated donation matching, quantity tracking, and volunteer delivery coordination, Blanket Run creates a transparent journey from donation to delivery.

Our mission is simple:

> Make sure warmth reaches the people who need it, when they need it.

---

## ✨ Key Features

### 👤 1. Donor Management

Donors can:

- Create an account and securely log in.
- List available winter essentials.
- Specify item type, quantity, condition, and pickup address.
- Track donation progress.
- View donation history.
- Cancel eligible unmatched donations.

### 🏠 2. Shelter Management

Shelters can:

- Register and create shelter profiles.
- Submit winter supply requests.
- Specify required item types and quantities.
- Set urgency levels.
- View available matching donations.
- Monitor request fulfillment.
- Track completed and pending requests.

### 🚚 3. Volunteer Management

Volunteers can:

- Register and access their dashboard.
- Discover available delivery tasks.
- Claim delivery tasks.
- View pickup and destination information after claiming.
- Update delivery progress.
- Track active and completed deliveries.

### 🤖 4. Intelligent Donation Matching

The platform includes an automated matching mechanism that:

- Matches donations with compatible shelter requests.
- Prioritizes urgent requests.
- Supports partial-quantity matching.
- Tracks remaining donation quantities.
- Prevents over-allocation.
- Creates delivery tasks from successful matches.

**Example:**

A donor contributes 10 blankets, while a shelter requests 6 blankets.

The matching system can allocate 6 blankets to that shelter while keeping the remaining 4 available for another request.

### 🔐 5. Secure Role-Based Access

- Separate donor, shelter, and volunteer experiences.
- JWT-based authentication.
- Password hashing using PBKDF2-SHA256.
- Server-side role and ownership validation.
- Protected API endpoints.
- Privacy-conscious address handling.

### 📍 6. Delivery Tracking

Delivery statuses follow a structured workflow:

`ASSIGNED → PICKED UP → IN TRANSIT → DELIVERED`

Users can monitor progress throughout the delivery process.

### 📊 7. Impact Statistics

The platform provides statistics for:

- Total donations.
- Completed deliveries.
- Shelters served.
- Active volunteers.

Statistics are retrieved from the backend rather than using fabricated demonstration values.

---

## 🛠️ Technology Stack

| Component | Technology |
|---|---|
| Frontend | HTML5 |
| Styling | CSS3 |
| Client-side logic | JavaScript |
| Backend framework | Python Flask |
| Local database | SQLite |
| Production database | PostgreSQL |
| Database hosting | Neon |
| Authentication | JWT |
| Password security | PBKDF2-SHA256 |
| API communication | REST API |
| Production hosting | Vercel |
| Version control | Git and GitHub |
| AWS deployment path | AWS SAM, Lambda, DynamoDB, Cognito |

---

## 🏗️ System Architecture

```text
                    BLANKET RUN
                         |
               Frontend Application
                 HTML / CSS / JS
                         |
                    REST APIs
                         |
                   Flask Backend
                         |
          +--------------+--------------+
          |              |              |
       DONORS         SHELTERS       VOLUNTEERS
          |              |              |
          +--------------+--------------+
                         |
               Donation Matching
                         |
                Delivery Tasks
                         |
                  Database
                         |
             +-----------+-----------+
             |                       |
          SQLite                 PostgreSQL
       Local Development         Production
                                      |
                                    Neon
```

### Production Architecture

```text
             USER / BROWSER
                    |
                   HTTPS
                    |
                  VERCEL
                    |
          +---------+---------+
          |                   |
      Frontend            Flask API
     Static Files       Python Functions
                              |
                         PostgreSQL
                              |
                             NEON
```

---

## 📁 Project Structure

```text
blanket-run/
│
├── api/
│   └── index.py
│
├── frontend/
│   ├── index.html
│   ├── donor.html
│   ├── shelter.html
│   ├── volunteer.html
│   │
│   ├── style.css
│   ├── config.js
│   ├── api.js
│   ├── auth-ui.js
│   ├── common.js
│   ├── donor.js
│   ├── shelter.js
│   ├── volunteer.js
│   └── README.md
│
├── backend/
│   ├── local_server.py
│   ├── API_CONTRACT.md
│   ├── requirements.txt
│   │
│   ├── src/
│   │   ├── app.py
│   │   └── domain.py
│   │
│   ├── tests/
│   │   ├── test_api_views.py
│   │   └── test_domain.py
│   │
│   ├── template.yaml
│   └── README.md
│
├── requirements.txt
├── vercel.json
├── .env.example
├── .gitignore
├── START_LOCAL.bat
├── LOCAL_SETUP.md
└── README.md
```

---

## ⚙️ Installation and Local Setup

### Prerequisites

Install the following:

- Python 3.10 or higher.
- Git.
- A modern web browser.
- Kiro, VS Code, or another code editor.

### Step 1: Clone the Repository

```bash
git clone https://github.com/YOUR_USERNAME/blanket-run.git
```

Navigate into the project:

```bash
cd blanket-run
```

### Step 2: Create a Python Virtual Environment

Windows PowerShell:

```powershell
py -m venv .venv
```

Activate it:

```powershell
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

### Step 3: Install Local Backend Dependencies

```powershell
python -m pip install --upgrade pip
pip install Flask Flask-Cors
```

### Step 4: Start the Backend

Open a terminal:

```powershell
cd backend
python local_server.py
```

Backend address:

```text
http://localhost:5000
```

The SQLite database is initialized automatically by the local backend.

### Step 5: Start the Frontend

Open another terminal from the project root:

```powershell
.\.venv\Scripts\python.exe -m http.server 8000 --directory frontend
```

Open:

```text
http://localhost:8000
```

**Important:** Do not open `frontend/index.html` directly using a `file:///` browser address.

Keep both servers running while testing the application.

### Alternative: One-click Windows Startup

Double-click:

```text
START_LOCAL.bat
```

This launcher prepares the local environment and starts the frontend and backend.

Refer to `LOCAL_SETUP.md` for additional instructions.

---

## 🔌 API Documentation

The application uses REST APIs for communication between the frontend and backend.

### Base URLs

Local development:

```text
http://localhost:5000
```

Production:

```text
https://YOUR_PROJECT.vercel.app/api
```

### Authentication APIs

| Method | Endpoint | Description |
|---|---|---|
| POST | `/api/auth/register` | Register a new user |
| POST | `/api/auth/login` | Authenticate a user |
| GET | `/api/me` | Retrieve current user profile |

### Donation APIs

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/donations` | Retrieve donations |
| POST | `/api/donations` | Create a donation |
| GET | `/api/donations/{id}` | Retrieve a donation |
| PATCH | `/api/donations/{id}/status` | Update permitted donation status |

### Shelter Request APIs

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/requests` | Retrieve shelter requests |
| POST | `/api/requests` | Create a supply request |
| GET | `/api/requests/{id}` | Retrieve a specific request |
| PATCH | `/api/requests/{id}/status` | Update permitted request status |

### Volunteer APIs

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/tasks/available` | Retrieve available tasks |
| GET | `/api/tasks/mine` | Retrieve assigned tasks |
| POST | `/api/tasks/{id}/claim` | Claim a delivery task |
| PATCH | `/api/tasks/{id}/status` | Update delivery status |

### Platform Statistics

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/stats` | Retrieve platform statistics |

### Authentication Header

Protected endpoints require:

```http
Authorization: Bearer YOUR_JWT_TOKEN
```

---

## 🔄 Donation Matching Workflow

```text
DONOR CREATES DONATION
          |
          v
DONATION STORED
          |
          v
SHELTER CREATES REQUEST
          |
          v
MATCHING ENGINE
          |
          v
CHECK ITEM TYPE
          |
          v
CHECK AVAILABLE QUANTITY
          |
          v
PRIORITIZE URGENCY
          |
          v
CREATE DELIVERY TASK
          |
          v
VOLUNTEER CLAIMS TASK
          |
          v
PICKUP AND DELIVERY
          |
          v
DELIVERY COMPLETED
```

The backend manages allocation and quantity updates to maintain consistency.

---

## 🗄️ Database Configuration

### Local Environment

SQLite is used for local development.

Database file:

```text
backend/blanket_run_local.db
```

The local database is generated automatically.

### Production Environment

PostgreSQL is used for production deployment.

Recommended provider:

[Neon PostgreSQL](https://neon.tech)

Create a Neon project and obtain its PostgreSQL connection string.

Configure the following environment variables:

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL connection string |
| `JWT_SECRET` | JWT signing secret |
| `ALLOWED_ORIGIN` | Allowed website origin |

Example configuration:

```env
DATABASE_URL=your_postgresql_connection_string
JWT_SECRET=your_secure_random_secret
ALLOWED_ORIGIN=https://your-project.vercel.app
```

Never upload actual credentials to GitHub.

The production database schema must be initialized before using registration, authentication, or other database-dependent APIs.

---

## ☁️ Deployment on Vercel

Blanket Run includes a `vercel.json` configuration for hosting the frontend and Flask API.

### Step 1: Push the project to GitHub

```bash
git add .
git commit -m "Complete Blanket Run platform"
git push origin main
```

Ensure that environment files and local database files are excluded.

### Step 2: Create a Neon Database

1. Visit [Neon](https://neon.tech).
2. Create a PostgreSQL project.
3. Copy the connection string.
4. Configure the database schema using `api/index.py` and its `init_db()` function.

### Step 3: Connect GitHub to Vercel

1. Visit [Vercel](https://vercel.com).
2. Sign in with GitHub.
3. Import the Blanket Run repository.
4. Select the repository root directory.
5. Use the Other framework preset.
6. Keep the existing Vercel configuration.

### Step 4: Configure Environment Variables

Add:

```text
DATABASE_URL
JWT_SECRET
ALLOWED_ORIGIN
```

Use actual production values.

### Step 5: Configure Production Frontend

In `frontend/config.js`, ensure:

```javascript
var LOCAL_MODE = false;
```

The production API base should be:

```javascript
var PROD_API = "/api";
```

### Step 6: Deploy

Click Deploy.

After deployment, verify:

```text
https://YOUR_PROJECT.vercel.app
```

Backend health check:

```text
https://YOUR_PROJECT.vercel.app/api/
```

Expected health response:

```json
{
  "status": "ok",
  "mode": "vercel",
  "message": "Blanket Run API is running."
}
```

See `LOCAL_SETUP.md` and the deployment configuration for additional details.

---

## 🔐 Security and Privacy

Security is an important part of Blanket Run.

The application incorporates:

- Password hashing.
- JWT-based authentication.
- Server-side authorization.
- Role-based access control.
- User ownership verification.
- Input validation.
- Database transaction handling.
- Duplicate task-claim prevention.
- Protection against donation over-allocation.
- Privacy-conscious pickup and delivery information.

**Address privacy:** Volunteers receive coarse location information before claiming a task. Exact route details are provided only after a successful claim, according to the backend authorization rules.

Production deployment must use HTTPS, secure environment variables, and appropriate database access controls.

---

## 🧪 Testing

The backend includes automated tests for important domain and API-view behavior.

From the project directory:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m unittest discover -s tests -v
```

The included tests cover selected business rules such as:

- Donation status calculations.
- Request status calculations.
- Delivery progress.
- Quantity validation.
- Pickup-area privacy.

Passing these tests does not replace full integration testing against the production database and authentication system.

### Manual Testing Checklist

- [ ] Donor registration.
- [ ] Shelter registration.
- [ ] Volunteer registration.
- [ ] User login.
- [ ] Donation creation.
- [ ] Shelter request creation.
- [ ] Automatic donation matching.
- [ ] Partial-quantity matching.
- [ ] Volunteer task claiming.
- [ ] Duplicate-claim prevention.
- [ ] Delivery status updates.
- [ ] Donation and request tracking.
- [ ] Unauthorized access prevention.
- [ ] Address privacy.
- [ ] Platform statistics.

---

## 🎯 Project Objectives

Blanket Run aims to:

1. Simplify winter-essential donations.
2. Connect donors with organizations that need supplies.
3. Improve coordination between shelters and volunteers.
4. Reduce delays in winter-relief distribution.
5. Increase transparency throughout the donation process.
6. Encourage community participation in humanitarian initiatives.

---

## 🚀 Future Enhancements

Potential future improvements include:

- Live GPS delivery tracking.
- Interactive delivery maps.
- AI-assisted demand forecasting.
- Smart geographical donation matching.
- Email and SMS notifications.
- Volunteer reputation and recognition.
- Multilingual accessibility.
- Advanced impact analytics.
- Donation verification and reporting.
- Mobile application support.

These are proposed enhancements and should not be considered implemented unless added to the application.

---

## 👥 Team

**Team Name:** EDITH

**Project:** Blanket Run

**Competition:** WeMakeDevs Winter Hacks 2026

**Project Category:** Social Impact / Humanitarian Technology

---

## 🤝 Contributing

Contributions and suggestions are welcome.

To contribute:

1. Fork the repository.
2. Create a new feature branch.
3. Make your changes.
4. Test your implementation.
5. Submit a pull request.

Example:

```bash
git checkout -b feature/new-feature
git add .
git commit -m "Add new feature"
git push origin feature/new-feature
```

---

## 📄 License

This project is developed as a hackathon project.

Add an appropriate open-source license before granting public reuse or redistribution rights.

---

## ❤️ Our Vision

We believe technology should do more than make everyday tasks easier.

It should help people help each other.

A blanket donated by one person can become warmth for another. A volunteer's time can become hope for an entire community.

**Blanket Run — Donate Warmth. Deliver Hope.**

*Because nobody should face winter alone.*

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
