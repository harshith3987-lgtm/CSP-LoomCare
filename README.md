# LoomCare — Intelligent Loom Maintenance Platform

LoomCare is a predictive maintenance prototype for industrial weaving looms. It combines machine-learning classifiers with mechanical and thermal thresholds to assess machine condition, explain fault indicators, and recommend maintenance actions.

The web application includes a diagnostic workspace, a simulated fleet dashboard, interactive loom-motion visualizations, and an admin panel for user management.

**Current scope:** LoomCare is deployed online with a Vercel frontend, a FastAPI backend on Render, and permanent PostgreSQL storage on Neon (with SQLite fallback for local runs). It evaluates manually entered or benchmark telemetry; the diagnostic thresholds are prototype values and have not been validated on operating looms.

## Live Links

- **Frontend (Vercel):** https://csp-loomcare-frontend.vercel.app
- **Backend API (Render):** https://csp-loomcare.onrender.com
- **API Health Check:** https://csp-loomcare.onrender.com/health
- **API Docs (Swagger):** https://csp-loomcare.onrender.com/docs

## Contents

- [Features](#features)
- [System architecture](#system-architecture)
- [Machine-learning pipeline](#machine-learning-pipeline)
- [Diagnostic rules](#diagnostic-rules)
- [Deployment](#deployment)
- [Local setup](#local-setup)
- [Google Sign-In](#google-sign-in)
- [Using the application](#using-the-application)
- [API reference](#api-reference)
- [Project structure](#project-structure)
- [Technology stack](#technology-stack)
- [Roadmap](#roadmap)
- [Troubleshooting](#troubleshooting)
- [Institution and contact](#institution-and-contact)

## Features

| Feature | Current behavior |
|---|---|
| Launch and sign-in | Unified landing page with an embedded Sign In / Create Account card supporting email/password and Google Sign-In. |
| Interactive loom view | Plays a brief Shuttle Pass reveal on login, renders a light full-viewport animated loom background with mouse parallax, and provides clickable parameter pins synced to telemetry inputs. |
| Full Loom View | Hides the form panels to show the animated loom full screen with state-reactive visuals (`STANDBY`, `NORMAL`, `WARNING`, `FAILURE`) and a live telemetry bar. |
| Machine diagnostics | Evaluates eight telemetry inputs using Decision Tree and Random Forest classifiers alongside physical thresholds, starting blank with scenario presets until executed. |
| Maintenance guidance | Returns a condition assessment, risk gauge, root-cause breakdown, and recommended actions. |
| Fleet dashboard | Displays simulated loom cards, health summaries, and controls to add or remove units. Fleet changes are not yet persisted. |
| Installable mobile app (PWA) | Ships with a web app manifest, custom LoomCare icons, service worker, and an install prompt for Android/desktop browsers (plus Add to Home Screen guidance on iOS Safari). |
| Authentication and RBAC | Argon2id password hashing, JWT sessions (`HttpOnly` cookie + `Bearer` token), Google ID-token verification, and an allowlisted admin role. |
| Admin users panel | Lets authorized administrators view, search, auto-refresh (every 10 s), and delete registered accounts stored in Neon PostgreSQL. |

## System architecture

The frontend is hosted as a static site on **Vercel** and communicates with the **FastAPI** backend on **Render**. Authentication supports both `HttpOnly` cookies (same-origin/local) and `Authorization: Bearer` tokens (cross-origin Vercel to Render). User accounts are stored permanently in **Neon PostgreSQL**, with automatic fallback to **SQLite** when `DATABASE_URL` is not set.

```mermaid
flowchart LR
    subgraph Frontend["Frontend · Vercel / local :5500"]
        Launch["Launch page and sign-in<br/>(index.html)"]
        Workspace["Animated loom workspace<br/>(app.html)"]
        Admin["Admin users panel<br/>(app.html#users)"]
        PWA["PWA manifest + SW"]
    end

    subgraph Backend["FastAPI backend · Render / local :8000"]
        Auth["Authentication and admin API<br/>(auth.py)"]
        Predict["Prediction API and rules<br/>(main.py)"]
        DBLayer["Dual DB layer<br/>(db.py)"]
    end

    Neon[("Neon PostgreSQL<br/>(SQLite fallback locally)")]
    Google["Google Identity Services"]

    subgraph Models["ML artifacts (scikit-learn 1.9.1)"]
        DT["Decision Tree"]
        RF["Random Forest"]
    end

    Launch --> Auth
    Launch <--> Google
    Google -->|"ID token for verification"| Auth
    Auth <--> DBLayer
    DBLayer <--> Neon
    Workspace -->|"Telemetry + Bearer/Cookie"| Predict
    Admin --> Auth
    Predict --> DT
    Predict --> RF
```

### Diagnostic flow

1. An authenticated operator enters telemetry or selects a benchmark preset.
2. The prediction API validates the input and runs both classifiers.
3. The backend combines model outputs with physical thresholds.
4. The workspace displays the condition assessment, fault indicators, and maintenance guidance.

If model artifacts are unavailable, the backend can use a physics-based synthetic risk fallback. **Fallback scores are not trained-model probabilities.**

## Machine-learning pipeline

### Dataset

Source file: `Data/predictive_maintenance_with_sensors.csv`

| Property | Value |
|---|---:|
| Records | 10,000 |
| Columns | 13 |
| Missing values | 0 |
| Normal records | 9,661 |
| Failure records | 339 |
| Failure rate | 3.39% |
| Train/test split | 80% / 20%, stratified |
| Random seed | 42 |

The dataset is imbalanced. A classifier that always predicts normal would achieve **96.61% accuracy**, so failure recall, precision, and F1-score matter more than accuracy alone.

The dataset also contains product quality categories: 6,000 low, 2,997 medium, and 1,003 high.

| Recorded failure mode | Count |
|---|---:|
| No failure | 9,652 |
| Heat dissipation failure | 112 |
| Power failure | 95 |
| Overstrain failure | 78 |
| Tool wear failure | 45 |
| Random failures | 18 |

The binary target contains 339 failures, while the failure-mode column contains 348 records labeled with a failure mode. These counts are not interchangeable. The relationship between the two labels should be checked before using failure-mode counts for evaluation.

### Model inputs

The classifiers use eight features.

| Feature | Minimum | Mean | Maximum | Unit |
|---|---:|---:|---:|---|
| Air temperature | 295.30 | 300.00 | 304.50 | K |
| Process temperature | 305.70 | 310.01 | 313.80 | K |
| Shaft speed | 1,168 | 1,538.78 | 2,886 | RPM |
| Shaft torque | 3.80 | 39.99 | 76.60 | Nm |
| Tool wear | 0 | 107.95 | 253 | min |
| Motor current | 2.19 | 11.98 | 20.04 | A |
| Motor power | 1,148.44 | 6,279.74 | 10,469.92 | W |
| Frame vibration | 1.24 | 2.02 | 8.88 | mm/s |

### Model configuration and evaluation

Both classifiers use balanced class weights.

| Parameter | Decision Tree | Random Forest |
|---|---:|---:|
| Maximum depth | 6 | 8 |
| Number of trees | 1 | 100 |
| Class weight | `balanced` | `balanced` |
| Random seed | 42 | 42 |

Reported results on the 2,000-record stratified holdout:

| Metric | Decision Tree | Random Forest |
|---|---:|---:|
| Accuracy | 99.85% | 99.80% |
| Precision | 95.77% | 94.44% |
| Recall | 100.00% | 100.00% |
| F1-score | 97.84% | 97.14% |
| ROC-AUC | 99.95% | 99.96% |

The holdout results do not establish performance on unseen industrial looms. The next evaluation step is to test on independently collected machine data and report missed failures, false alarms, and performance by fault type.

### Retrain the models

From the project root, with the virtual environment activated:

```bash
python ML_Pipeline/train_models.py
```

The training script exports both artifacts directly into `ML_Pipeline/` using cross-platform paths:

- `ML_Pipeline/decision_tree_loom.joblib`
- `ML_Pipeline/random_forest_loom.joblib`

Both serialized artifacts match the pinned `scikit-learn==1.9.1` version in `Backend/requirements.txt`.

## Diagnostic rules

The backend evaluates physical thresholds alongside model risk scores. The thresholds below are **prototype benchmarks**, not certified operating limits for industrial equipment.

| Parameter | Normal | Warning | Critical or alert |
|---|---|---|---|
| Frame vibration | < 2.8 mm/s | 2.8 to < 4.5 mm/s | ≥ 4.5 mm/s |
| Thermal divergence, ΔT | < 11.5 K | 11.5 to < 12.8 K | ≥ 12.8 K |
| Shaft torque | < 52 Nm | 52 to < 65 Nm | ≥ 65 Nm |
| Tool wear | < 170 min | 170 to < 210 min | ≥ 210 min |
| Random Forest risk | < 0.28 | 0.28 to < 0.65 | ≥ 0.65 |
| Decision Tree risk | < 0.70 | — | ≥ 0.70 |

The implementation also flags process temperatures at or above 314 K. Tool-wear and temperature alerts may appear as individual fault reasons.

### Benchmark presets

| Input | Normal | Warning | Failure |
|---|---:|---:|---:|
| Air temperature (K) | 298.2 | 300.2 | 302.5 |
| Process temperature (K) | 308.7 | 311.8 | 315.2 |
| ΔT (K) | 10.5 | 11.6 | 12.7 |
| Shaft speed (RPM) | 1,540 | 1,470 | 1,180 |
| Shaft torque (Nm) | 39.5 | 55.0 | 69.5 |
| Tool wear (min) | 35 | 185 | 235 |
| Motor current (A) | 12.1 | 16.5 | 22.8 |
| Motor power (W) | 6,370 | 8,300 | 9,350 |
| Frame vibration (mm/s) | 1.65 | 3.85 | 5.40 |

These presets demonstrate the diagnostic workflow. They are not independent validation cases.

## Deployment

### Frontend (Vercel)

- Import the GitHub repository in Vercel.
- Set **Root Directory** to `Frontend` and **Framework Preset** to `Other` (no build command or environment variables required).
- `Frontend/vercel.json` serves `manifest.webmanifest` with the correct MIME type and prevents stale caching on `sw.js`.
- Production URL: `https://csp-loomcare-frontend.vercel.app`

### Backend (Render)

- **Root Directory:** *(blank)*
- **Build Command:** `pip install -r Backend/requirements.txt`
- **Start Command:** `uvicorn main:app --app-dir Backend --host 0.0.0.0 --port $PORT`
- **Environment Variables:** `JWT_SECRET`, `JWT_EXPIRE_HOURS`, `COOKIE_SECURE=true`, `GOOGLE_CLIENT_ID`, `ADMIN_EMAILS`, `FRONTEND_ORIGINS`, and `DATABASE_URL`.
- FastAPI also mounts `Frontend/` as a fallback static directory and exposes `GET / HEAD /health` returning active database mode (`postgres` or `sqlite`) and loaded ML model flags.
- Production URL: `https://csp-loomcare.onrender.com`

### Database (Neon PostgreSQL)

- Create a PostgreSQL database on Neon and add the pooled `postgresql://...` connection string as `DATABASE_URL` in Render (and optionally in local `Backend/.env`).
- `Backend/db.py` creates the `users` table and case-insensitive `LOWER(email)` unique index automatically on startup.
- When `DATABASE_URL` is omitted, `Backend/db.py` automatically falls back to local SQLite (`Backend/loomcare.db`).

## Local setup

### Prerequisites

- Python 3.11.9 was used for development.
- Git and a modern browser.
- A Google Cloud project is optional and required only for Google Sign-In.

### 1. Clone the repository

Replace the placeholders with the repository owner and name.

```bash
git clone https://github.com/<owner>/<repository>.git
cd <repository>
```

### 2. Create a virtual environment

**Windows PowerShell**

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

**macOS or Linux**

```bash
python3 -m venv venv
source venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r Backend/requirements.txt
```

### 4. Configure the environment

**Windows PowerShell**

```powershell
Copy-Item Backend\.env.example Backend\.env
```

**macOS or Linux**

```bash
cp Backend/.env.example Backend/.env
```

Generate a session-signing secret:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Set the generated value in `Backend/.env`.

| Variable | Default | Purpose |
|---|---|---|
| `JWT_SECRET` | Ephemeral fallback | Persistent session-signing secret. Set this for normal use. |
| `JWT_EXPIRE_HOURS` | `24` | Session lifetime in hours. |
| `COOKIE_SECURE` | `false` | Set to `true` when serving over HTTPS. |
| `GOOGLE_CLIENT_ID` | Empty | Optional Google web client ID. |
| `FRONTEND_ORIGINS` | `http://127.0.0.1:5500,http://localhost:5500` | Allowed frontend origins. |
| `ADMIN_EMAILS` | Empty | Comma-separated administrator email addresses. |
| `DATABASE_URL` | Empty | Optional PostgreSQL connection string (Neon / Supabase / Render). Uses SQLite when empty. |
| `LOOMCARE_DB_PATH` | `Backend/loomcare.db` | SQLite database location when `DATABASE_URL` is not set. |

Example:

```env
JWT_SECRET=<generated-secret>
JWT_EXPIRE_HOURS=24
COOKIE_SECURE=false
GOOGLE_CLIENT_ID=
FRONTEND_ORIGINS=http://127.0.0.1:5500,http://localhost:5500
ADMIN_EMAILS=admin@example.com
```

Keep `Backend/.env` and `Backend/loomcare.db` out of version control. Commit only the placeholder template, `Backend/.env.example`.

### 5. Start the backend

Run from the project root:

```bash
uvicorn main:app --app-dir Backend --host 127.0.0.1 --port 8000 --reload
```

On Windows, if the virtual environment is not activated:

```powershell
.\venv\Scripts\python.exe -m uvicorn main:app --app-dir Backend --host 127.0.0.1 --port 8000 --reload
```

### 6. Start the frontend

Open a second terminal in the project root:

```bash
python -m http.server 5500 --bind 127.0.0.1 --directory Frontend
```

### 7. Open the application

| Page | Local address |
|---|---|
| Launch and sign-in | `http://127.0.0.1:5500` |
| Operations workspace | `http://127.0.0.1:5500/app.html` |
| Predictions | `http://127.0.0.1:5500/app.html#predictions` |
| Fleet dashboard | `http://127.0.0.1:5500/app.html#dashboard` |
| About the loom | `http://127.0.0.1:5500/app.html#about` |
| Help and support | `http://127.0.0.1:5500/app.html#help` |
| Admin users | `http://127.0.0.1:5500/app.html#users` |
| Backend health | `http://127.0.0.1:8000/health` |
| API documentation | `http://127.0.0.1:8000/docs` |

Use the same hostname throughout the session. Mixing `localhost` and `127.0.0.1` can prevent the browser from sending the session cookie.

## Google Sign-In

Email/password authentication works without Google configuration.

To enable Google Sign-In:

1. Open the Google Cloud Console and select or create a project.
2. Configure the app in Google Auth Platform. If the app is in testing mode, add the accounts that will test it.
3. Create a **Web application** OAuth client.
4. Add the following authorized JavaScript origins:
   - `http://127.0.0.1:5500`
   - `http://localhost:5500`
   - `https://csp-loomcare-frontend.vercel.app`
   - `https://csp-loomcare.onrender.com`
5. Leave authorized redirect URIs empty for the popup ID-token flow.
6. Copy the client ID into `GOOGLE_CLIENT_ID` in `Backend/.env`.
7. Restart the backend.

The frontend retrieves the public client ID from `/auth/config`. The backend verifies the Google ID token before creating or linking an account.

## Using the application

### Run a diagnostic

1. Create an account or sign in.
2. Open **Run Predictions**.
3. Select **Normal**, **Warning**, or **Failure**, or enter custom telemetry.
4. For custom inputs, select **Execute Machine Condition Analysis**.
5. Review the condition assessment, risk gauge, fault indicators, and maintenance guidance.

The custom prediction view remains idle until the operator executes an analysis.

### Explore the fleet dashboard

The dashboard displays healthy, warning, and critical unit counts, along with average fleet health. Operators can add or remove simulated loom cards.

The dashboard currently uses simulated telemetry and does not persist fleet changes in SQLite.

### Manage users

Add an administrator’s email address to `ADMIN_EMAILS` and restart the backend. The **Users** tab then becomes available to that account.

The admin panel supports account search, provider summaries, and account deletion. Administrators cannot delete their own active account.

## API reference

The interactive API documentation is available at `http://127.0.0.1:8000/docs`.

### Health and configuration

| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| `GET` / `HEAD` | `/health` | Public | Service status, active database (`postgres` or `sqlite`), auth flags, and loaded model status |
| `GET` | `/auth/config` | Public | Google Sign-In configuration |

### Authentication and administration

| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| `POST` | `/auth/signup` | Public | Create a local account (sets `HttpOnly` cookie and returns `access_token`) |
| `POST` | `/auth/login` | Public | Sign in with email and password (sets `HttpOnly` cookie and returns `access_token`) |
| `POST` | `/auth/google` | Public | Verify a Google ID token and create or link an account |
| `POST` | `/auth/logout` | Public | Clear the session cookie |
| `GET` | `/auth/me` | Signed in | Return the current user and admin status |
| `GET` | `/auth/admin/users?q=` | Admin | Search accounts and return provider counts |
| `DELETE` | `/auth/admin/users/{user_id}` | Admin | Delete an account other than the active admin’s own account |

### Predictions

| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| `POST` | `/predict` | Signed in | Evaluate one telemetry snapshot |
| `POST` | `/predict_fleet` | Signed in | Evaluate an array of snapshots and return fleet summaries |

### Example: `POST /predict`

Request:

```json
{
  "loom_id": "Diagnostic Unit",
  "air_temp": 298.2,
  "process_temp": 308.7,
  "rpm": 1540.0,
  "torque": 39.5,
  "tool_wear": 35.0,
  "current": 12.1,
  "power": 6370.0,
  "vibration": 1.65
}
```

Example response:

```json
{
  "loom_id": "Diagnostic Unit",
  "severity": "HEALTHY",
  "health_score": 99,
  "temp_c": 35.6,
  "decision_tree": {
    "status": "Normal",
    "risk_percentage": 0.0,
    "is_abnormal": false
  },
  "random_forest": {
    "status": "Normal",
    "risk_percentage": 0.1,
    "is_abnormal": false
  },
  "recommendation": "NOMINAL: Operating smoothly within safe mechanical and thermal tolerances.",
  "telemetry": {
    "loom_id": "Diagnostic Unit",
    "air_temp": 298.2,
    "process_temp": 308.7,
    "rpm": 1540.0,
    "torque": 39.5,
    "tool_wear": 35.0,
    "current": 12.1,
    "power": 6370.0,
    "vibration": 1.65
  }
}
```

Actual scores depend on the loaded model artifacts and whether the fallback is active.

## Project structure

```text
CSP/
├── Backend/
│   ├── main.py                 # FastAPI app, /health, prediction routes, static fallback
│   ├── auth.py                 # Authentication, Bearer/cookie JWT, and admin routes
│   ├── db.py                   # Dual PostgreSQL (Neon) / SQLite user store
│   ├── requirements.txt        # Python dependencies (pinned scikit-learn==1.9.1, psycopg)
│   └── .env.example            # Configuration template
├── Frontend/
│   ├── index.html              # Unified launch page and sign-in
│   ├── app.html                # Operations workspace, animated loom, admin panel
│   ├── auth.html               # Legacy sign-in redirect
│   ├── manifest.webmanifest    # PWA manifest for installable mobile app
│   ├── sw.js                   # Service worker (network-first shell caching)
│   ├── pwa-install.js          # Install prompt banner (Android/desktop + iOS hint)
│   ├── vercel.json             # Vercel headers for manifest and service worker
│   └── assets/
│       ├── logo.png
│       ├── icon-192.png
│       ├── icon-512.png
│       ├── icon-maskable-512.png
│       ├── apple-touch-icon.png
│       ├── hero-loom.jpg
│       └── sensor-bearing.jpg
├── ML_Pipeline/
│   ├── train_models.py         # Training, evaluation, and export
│   ├── decision_tree_loom.joblib
│   └── random_forest_loom.joblib
├── Data/
│   └── predictive_maintenance_with_sensors.csv
├── .gitignore
└── README.md
```

Local runtime files such as `.env`, `loomcare.db`, and `venv/` are excluded from version control.

## Technology stack

| Layer | Technologies |
|---|---|
| Frontend | HTML5, CSS3, Vanilla JavaScript, HTML5 Canvas, inline SVG |
| PWA | Web App Manifest, Service Worker, custom install banner |
| Backend | Python, FastAPI, Uvicorn, Pydantic |
| Machine learning | scikit-learn (`1.9.1`), pandas, NumPy, joblib |
| Database | PostgreSQL (Neon) via `psycopg[binary]`, SQLite fallback locally |
| Authentication | Argon2id (`pwdlib`), JWT (`PyJWT`, `HttpOnly` cookie + `Bearer`), Google Identity Services (`google-auth`) |
| Hosting | Vercel (frontend), Render (backend API), Neon (database) |

## Roadmap

### Model evaluation

- [ ] Verify the relationship between binary failure labels and failure-mode labels.
- [ ] Evaluate on independently collected telemetry datasets.
- [ ] Report confusion matrices and false-alarm rates by fault type.

### Application

- [ ] Persist fleet units and diagnostic history in PostgreSQL.
- [ ] Connect the fleet dashboard to `/predict_fleet`.
- [ ] Display Decision Tree and Random Forest outputs side by side.
- [ ] Add diagnostic history charts and exportable reports.

## Troubleshooting

| Symptom | Likely cause | Resolution |
|---|---|---|
| Google reports `origin_mismatch` | The frontend origin is not registered. | Add the exact origin to the OAuth client configuration. |
| Google reports `403: access_denied` | The account is not an authorized test user. | Add the account under the app’s test users. |
| Google button is disabled | `GOOGLE_CLIENT_ID` is missing or the backend has not restarted. | Set the client ID and restart the backend. |
| Sign-in succeeds but the app returns to the launch page | Frontend and backend hostnames differ. | Use `localhost` for both or `127.0.0.1` for both. |
| The Users tab is missing | The account email is not in `ADMIN_EMAILS`. | Update the environment file and restart the backend. |
| `InconsistentVersionWarning` appears | The model artifacts were created with a different scikit-learn version. | Retrain in the active environment. |
| `ModuleNotFoundError: No module named 'auth'` | The backend was started without the application directory. | Start Uvicorn with `--app-dir Backend`. |

## Institution and contact

**Department of Computer Science & Engineering**  
Kalasalingam Academy of Research and Education

- Email: harshith3987@gmail.com
- Phone / WhatsApp: +91 7993772673