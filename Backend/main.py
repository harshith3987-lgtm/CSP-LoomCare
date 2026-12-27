import os
import warnings
from typing import List, Optional
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import numpy as np
import pandas as pd
import joblib

warnings.filterwarnings("ignore")

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(CURRENT_DIR, ".env"))

from auth import get_current_user, get_google_client_id, router as auth_router
from db import get_db_backend_name

app = FastAPI(title="Loom Health Monitor API", version="4.5.0")

# Explicit origins are required when allow_credentials=True (HttpOnly session cookies)
raw_origins = os.environ.get(
    "FRONTEND_ORIGINS", "http://127.0.0.1:5500,http://localhost:5500"
)
allowed_origins = [o.strip() for o in raw_origins.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)

# Potential relative paths for model discovery
DT_CANDIDATE_PATHS = [
    os.path.join(CURRENT_DIR, "decision_tree_loom.joblib"),
    os.path.join(CURRENT_DIR, "..", "ML_Pipeline", "decision_tree_loom.joblib"),
    os.path.join(CURRENT_DIR, "..", "decision_tree_loom.joblib"),
]
RF_CANDIDATE_PATHS = [
    os.path.join(CURRENT_DIR, "random_forest_loom.joblib"),
    os.path.join(CURRENT_DIR, "..", "ML_Pipeline", "random_forest_loom.joblib"),
    os.path.join(CURRENT_DIR, "..", "random_forest_loom.joblib"),
]

dt_path = next((p for p in DT_CANDIDATE_PATHS if os.path.exists(p)), None)
rf_path = next((p for p in RF_CANDIDATE_PATHS if os.path.exists(p)), None)

dt_model = None
rf_model = None

if dt_path:
    try:
        dt_model = joblib.load(dt_path)
        print(f"Loaded Decision Tree from: {dt_path}")
    except Exception as e:
        print(f"Error loading Decision Tree: {e}")

if rf_path:
    try:
        rf_model = joblib.load(rf_path)
        print(f"Loaded Random Forest from: {rf_path}")
    except Exception as e:
        print(f"Error loading Random Forest: {e}")

FEATURES = [
    "Air temperature [K]",
    "Process temperature [K]",
    "Rotational speed [rpm]",
    "Torque [Nm]",
    "Tool wear [min]",
    "Current [A]",
    "Power [W]",
    "Vibration [mm/s]",
]

class LoomTelemetry(BaseModel):
    loom_id: str = "Diagnostic Unit"
    air_temp: float = Field(298.2, example=298.2)
    process_temp: float = Field(308.7, example=308.7)
    rpm: float = Field(1540.0, example=1540.0)
    torque: float = Field(39.5, example=39.5)
    tool_wear: float = Field(35.0, example=35.0)
    current: float = Field(12.1, example=12.1)
    power: float = Field(6370.0, example=6370.0)
    vibration: float = Field(1.65, example=1.65)

def evaluate_telemetry(payload: LoomTelemetry):
    delta_t = payload.process_temp - payload.air_temp
    fault_reasons = []

    # 1. Physics-based boundaries and mechanical thresholds
    if payload.vibration >= 4.5:
        fault_reasons.append(f"Severe mechanical vibration ({payload.vibration} mm/s)")
    elif payload.vibration >= 2.8:
        fault_reasons.append(f"Bearing wear harmonic alert ({payload.vibration} mm/s)")

    if payload.torque >= 65.0:
        fault_reasons.append(f"Excessive shaft torque overload ({payload.torque} Nm)")
    elif payload.torque >= 52.0:
        fault_reasons.append(f"High warp yarn tension ({payload.torque} Nm)")

    if delta_t >= 12.8 or payload.process_temp >= 314.0:
        fault_reasons.append("Heat dissipation breakdown (thermal saturation)")
    elif delta_t >= 11.5:
        fault_reasons.append("Thermal divergence warning")

    if payload.tool_wear >= 210:
        fault_reasons.append(f"Severe reed/heddle wear ({payload.tool_wear} min)")

    # 2. Machine Learning Predictions
    df_sample = pd.DataFrame([[
        payload.air_temp,
        payload.process_temp,
        payload.rpm,
        payload.torque,
        payload.tool_wear,
        payload.current,
        payload.power,
        payload.vibration
    ]], columns=FEATURES)

    dt_prob = None
    rf_prob = None

    if dt_model is not None:
        try:
            dt_prob = float(dt_model.predict_proba(df_sample)[0][1])
        except Exception:
            pass

    if rf_model is not None:
        try:
            rf_prob = float(rf_model.predict_proba(df_sample)[0][1])
        except Exception:
            pass

    # High-fidelity fallback probability based on normalized physics indicators
    if rf_prob is None or dt_prob is None:
        vib_score = np.clip((payload.vibration - 1.5) / 3.0, 0, 1)
        trq_score = np.clip((payload.torque - 40.0) / 28.0, 0, 1)
        temp_score = np.clip((delta_t - 9.5) / 3.0, 0, 1)
        wear_score = np.clip((payload.tool_wear - 150.0) / 90.0, 0, 1)
        synthetic_risk = float(np.clip(0.45 * vib_score + 0.30 * trq_score + 0.15 * temp_score + 0.10 * wear_score, 0.02, 0.98))
        if rf_prob is None:
            rf_prob = synthetic_risk
        if dt_prob is None:
            dt_prob = 0.92 if synthetic_risk >= 0.5 else 0.04

    # 3. Final Severity Determination
    is_crit = (
        payload.vibration >= 4.5 or 
        payload.torque >= 65.0 or 
        delta_t >= 12.8 or 
        rf_prob >= 0.65 or 
        dt_prob >= 0.70
    )
    is_warn = (
        (2.8 <= payload.vibration < 4.5) or 
        (52.0 <= payload.torque < 65.0) or 
        (11.5 <= delta_t < 12.8) or 
        (170 <= payload.tool_wear < 210) or 
        rf_prob >= 0.28
    )

    if is_crit:
        severity = "FAILURE"
        health_score = max(12, int((1.0 - max(rf_prob, 0.85)) * 100))
        rec = f"EMERGENCY HALT: {' | '.join(fault_reasons) if fault_reasons else 'Critical threshold breached.'}"
    elif is_warn:
        severity = "WARNING"
        health_score = int(np.clip((1.0 - max(rf_prob, 0.45)) * 100, 45, 75))
        rec = f"SCHEDULE INSPECTION: {' | '.join(fault_reasons) if fault_reasons else 'Incipient mechanical fatigue detected.'}"
    else:
        severity = "HEALTHY"
        health_score = int(np.clip((1.0 - rf_prob) * 100, 88, 99))
        rec = "NOMINAL: Operating smoothly within safe mechanical and thermal tolerances."

    return {
        "loom_id": payload.loom_id,
        "severity": severity,
        "health_score": health_score,
        "temp_c": round(payload.process_temp - 273.15, 1),
        "decision_tree": {
            "status": "Fault" if dt_prob >= 0.5 else "Normal",
            "risk_percentage": round(dt_prob * 100, 1),
            "is_abnormal": bool(dt_prob >= 0.5)
        },
        "random_forest": {
            "status": "Fault" if rf_prob >= 0.5 else "Normal",
            "risk_percentage": round(rf_prob * 100, 1),
            "is_abnormal": bool(rf_prob >= 0.5)
        },
        "recommendation": rec,
        "telemetry": payload.dict()
    }

@app.get("/health")
@app.head("/health")
def health():
    return {
        "system": "Loom Health Monitor API",
        "status": "online",
        "database": get_db_backend_name(),
        "auth_enabled": True,
        "google_enabled": bool(get_google_client_id()),
        "models_active": {
            "DecisionTree": dt_model is not None,
            "RandomForest": rf_model is not None
        }
    }

@app.post("/predict")
def predict_single(payload: LoomTelemetry, current_user: dict = Depends(get_current_user)):
    return evaluate_telemetry(payload)

@app.post("/predict_fleet")
def predict_fleet(looms: List[LoomTelemetry], current_user: dict = Depends(get_current_user)):
    results = [evaluate_telemetry(l) for l in looms]
    healthy_cnt = sum(1 for r in results if r["severity"] == "HEALTHY")
    warning_cnt = sum(1 for r in results if r["severity"] == "WARNING")
    failure_cnt = sum(1 for r in results if r["severity"] == "FAILURE")
    avg_health = int(np.mean([r["health_score"] for r in results])) if results else 0

    return {
        "summary": {
            "healthy": healthy_cnt,
            "warnings": warning_cnt,
            "failures": failure_cnt,
            "avg_fleet_health": avg_health,
            "total": len(results)
        },
        "fleet": results
    }

# Serve Frontend static site (same-origin on Render & unified local mode)
FRONTEND_DIR = os.path.normpath(os.path.join(CURRENT_DIR, "..", "Frontend"))
if os.path.isdir(FRONTEND_DIR):
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
else:
    @app.get("/")
    @app.head("/")
    def root_fallback():
        return health()