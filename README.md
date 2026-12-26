# LoomCare — Intelligent Loom Maintenance Platform

LoomCare is a predictive maintenance prototype for industrial weaving looms. It combines machine-learning classifiers with mechanical and thermal thresholds to assess machine condition, explain fault indicators, and recommend maintenance actions.

The web application includes a diagnostic workspace, a simulated fleet dashboard, interactive loom-motion visualizations, and an admin panel for user management.

**Current scope:** The application evaluates manually entered or preset telemetry. Live sensor ingestion, persistent fleet management, and production deployment are planned. The diagnostic thresholds have not been validated on operating looms.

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
- [Hardware integration plan](#hardware-integration-plan)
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
| Machine diagnostics | Evaluates eight telemetry inputs using Decision Tree and Random Forest classifiers alongside physical thresholds. |
| Maintenance guidance | Returns a condition assessment, fault indicators, and recommended actions. |
| Loom visualization | Animates shedding, picking, beat-up, and the main drive rotor based on shaft speed and fault severity. |
| Fleet dashboard | Displays simulated loom cards, health summaries, and controls to add or remove units. Fleet changes are not yet persisted. |
| Operator workspace | Provides prediction presets, an interactive loom reference, and operator procedures. |
| Authentication | Supports email/password and optional Google Sign-In. |
| Admin panel | Lets authorized administrators search and manage registered accounts. |

## System architecture

The browser loads a static frontend and sends requests to a FastAPI backend. The backend handles authentication, runs model inference, and applies diagnostic rules. SQLite stores user accounts.

```mermaid
flowchart LR
    subgraph Frontend["Browser frontend · port 5500"]
        Launch["Launch page and sign-in"]
        Workspace["Operations workspace"]
        Admin["Admin panel"]
    end

    subgraph Backend["FastAPI backend · port 8000"]
        Auth["Authentication and user management"]
        Predict["Prediction API"]
        Rules["Diagnostic rules"]
        DB[("SQLite user database")]
    end

    Google["Google Identity Services"]

    subgraph Models["ML artifacts"]
        DT["Decision Tree"]
        RF["Random Forest"]
    end

    Launch --> Auth
    Launch <--> Google
    Google -->|"ID token for verification"| Auth
    Auth <--> DB
    Workspace -->|"Telemetry and session cookie"| Predict
    Admin --> Auth
    Predict --> Rules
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
| ROC-AUC | 99.95% | 99.97% |

The holdout results do not establish performance on unseen industrial looms. The next evaluation step is to test on independently collected machine data and report missed failures, false alarms, and performance by fault type.

### Retrain the models

From the project root, with the virtual environment activated:

```bash
python ML_Pipeline/train_models.py
```

The training script is intended to export:

- `ML_Pipeline/decision_tree_loom.joblib`
- `ML_Pipeline/random_forest_loom.joblib`

The current script may use lowercase directory names. On case-sensitive filesystems, make its paths match `Data/` and `ML_Pipeline/` before running it.

The existing artifacts were serialized with scikit-learn 1.6.1. Retrain them in the target environment to resolve version-mismatch warnings.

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

## Hardware integration plan

The proposed edge layer uses an ESP32 or similar controller to collect sensor readings and forward telemetry to the backend.

| Measurement | Proposed sensor | Interface | Proposed location |
|---|---|---|---|
| Frame vibration | MPU6050 accelerometer | I²C | Mainshaft bearing housing or frame |
| Process temperature | DS18B20 probe | 1-Wire | Motor shell or gearbox |
| Shaft speed | IR optocoupler tachometer | Digital pulse input | Main drive flywheel |
| Motor current and power | INA219 monitor | I²C | Compatible low-voltage measurement circuit |

The current application does not ingest live hardware readings. The integration still needs a measurement design for air temperature, torque, and tool wear, plus calibration for vibration velocity and motor power.

Sensor selection, electrical isolation, and measurement ranges must be verified against the actual loom before installation.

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
| `LOOMCARE_DB_PATH` | `Backend/loomcare.db` | SQLite database location. |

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
| Backend health | `http://127.0.0.1:8000` |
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
| `GET` | `/` | Public | Service status and active model information |
| `GET` | `/auth/config` | Public | Google Sign-In configuration |

### Authentication and administration

| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| `POST` | `/auth/signup` | Public | Create a local account |
| `POST` | `/auth/login` | Public | Sign in with email and password |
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
│   ├── main.py                 # FastAPI app and prediction routes
│   ├── auth.py                 # Authentication and admin routes
│   ├── db.py                   # SQLite schema and account operations
│   ├── requirements.txt
│   └── .env.example            # Configuration template
├── Frontend/
│   ├── index.html              # Launch page and sign-in
│   ├── app.html                # Operations workspace
│   ├── auth.html               # Legacy sign-in redirect
│   └── assets/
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
| Frontend | HTML5, CSS3, JavaScript, inline SVG |
| Backend | Python, FastAPI, Uvicorn, Pydantic |
| Machine learning | scikit-learn, pandas, NumPy, joblib |
| Database | SQLite |
| Authentication | Argon2id, JWT session cookies, Google Identity Services |
| Proposed edge layer | ESP32, MPU6050, DS18B20, IR tachometer, INA219 |

## Roadmap

### Model evaluation

- [ ] Retrain and export models with the project’s pinned dependency versions.
- [ ] Verify the relationship between binary failure labels and failure-mode labels.
- [ ] Evaluate on independently collected loom telemetry.
- [ ] Report confusion matrices and false-alarm rates by fault type.

### Application

- [ ] Persist fleet units and diagnostic history.
- [ ] Connect the fleet dashboard to `/predict_fleet`.
- [ ] Display Decision Tree and Random Forest outputs side by side.
- [ ] Preserve valid zero-valued telemetry inputs in the frontend.
- [ ] Update training paths for case-sensitive filesystems.

### IoT and deployment

- [ ] Connect calibrated sensors through an edge controller.
- [ ] Add live telemetry ingestion, historical trends, and alert logs.
- [ ] Deploy over HTTPS with production session settings.
- [ ] Evaluate a managed database for multi-user deployment.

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