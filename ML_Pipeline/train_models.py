import os
import joblib
import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.tree import DecisionTreeClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import classification_report, accuracy_score, precision_score, recall_score, f1_score, roc_auc_score

# Cross-platform dataset location finder
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
search_paths = [
    "predictive_maintenance_with_sensors.csv",
    os.path.join(SCRIPT_DIR, "..", "Data", "predictive_maintenance_with_sensors.csv"),
    os.path.join(SCRIPT_DIR, "..", "data", "predictive_maintenance_with_sensors.csv"),
    os.path.join("Data", "predictive_maintenance_with_sensors.csv"),
    os.path.join("data", "predictive_maintenance_with_sensors.csv"),
    "/content/predictive_maintenance_with_sensors.csv",
]

data_path = next((path for path in search_paths if os.path.exists(path)), None)
if not data_path:
    raise FileNotFoundError("Could not find 'predictive_maintenance_with_sensors.csv'. Please upload it to your session.")

print(f"Loading data from: {data_path}")
df = pd.read_csv(data_path)

# Features matching LoomCare sensor inputs
features = [
    'Air temperature [K]', 
    'Process temperature [K]', 
    'Rotational speed [rpm]', 
    'Torque [Nm]', 
    'Tool wear [min]', 
    'Current [A]', 
    'Power [W]', 
    'Vibration [mm/s]'
]
X = df[features]
y = df['Target']

# Stratified split to maintain failure ratio
X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.2, random_state=42, stratify=y
)

print("--------------------------------------------------")
print("1. Training Decision Tree Classifier...")
dt_model = DecisionTreeClassifier(
    max_depth=6, 
    class_weight='balanced', 
    random_state=42
)
dt_model.fit(X_train, y_train)

dt_preds = dt_model.predict(X_test)
dt_probs = dt_model.predict_proba(X_test)[:, 1]

print("Decision Tree Results:")
print(f"  Accuracy : {accuracy_score(y_test, dt_preds) * 100:.2f}%")
print(f"  Precision: {precision_score(y_test, dt_preds) * 100:.2f}%")
print(f"  Recall   : {recall_score(y_test, dt_preds) * 100:.2f}%")
print(f"  F1-Score : {f1_score(y_test, dt_preds) * 100:.2f}%")
print(f"  ROC-AUC  : {roc_auc_score(y_test, dt_probs) * 100:.2f}%")

print("--------------------------------------------------")
print("2. Training Random Forest Classifier...")
rf_model = RandomForestClassifier(
    n_estimators=100, 
    max_depth=8, 
    class_weight='balanced', 
    random_state=42, 
    n_jobs=-1
)
rf_model.fit(X_train, y_train)

rf_preds = rf_model.predict(X_test)
rf_probs = rf_model.predict_proba(X_test)[:, 1]

print("Random Forest Results:")
print(f"  Accuracy : {accuracy_score(y_test, rf_preds) * 100:.2f}%")
print(f"  Precision: {precision_score(y_test, rf_preds) * 100:.2f}%")
print(f"  Recall   : {recall_score(y_test, rf_preds) * 100:.2f}%")
print(f"  F1-Score : {f1_score(y_test, rf_preds) * 100:.2f}%")
print(f"  ROC-AUC  : {roc_auc_score(y_test, rf_probs) * 100:.2f}%")

# Save model artifacts next to this script
out_dir = SCRIPT_DIR
dt_out = os.path.join(out_dir, "decision_tree_loom.joblib")
rf_out = os.path.join(out_dir, "random_forest_loom.joblib")

joblib.dump(dt_model, dt_out)
joblib.dump(rf_model, rf_out)

print("--------------------------------------------------")
print(f"Artifacts exported:")
print(f"  - {dt_out}")
print(f"  - {rf_out}")
