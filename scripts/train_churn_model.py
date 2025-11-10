"""
train_churn_model.py
--------------------
Trains a churn prediction model from churn_insights table.
Produces model artifacts, reports, and logs the run.
"""

import os
import sys
import joblib
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from sqlalchemy import create_engine, text
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import classification_report, roc_auc_score, confusion_matrix
from dotenv import load_dotenv
import datetime as dt

# -------------------------------------------------------------------
# 1️⃣ Setup and Configuration
# -------------------------------------------------------------------

load_dotenv()

MYSQL_URL = (
    f"mysql+pymysql://{os.getenv('MYSQL_USER')}:{os.getenv('MYSQL_PASSWORD')}"
    f"@{os.getenv('MYSQL_HOST')}:{os.getenv('MYSQL_PORT')}/{os.getenv('MYSQL_DB')}"
)

engine = create_engine(MYSQL_URL, pool_pre_ping=True)
RUN_TIMESTAMP = dt.datetime.now(dt.timezone.utc).isoformat()

print(f"\nStarting churn model training run at {RUN_TIMESTAMP}")

# -------------------------------------------------------------------
# 2️⃣ Load churn_insights Data
# -------------------------------------------------------------------

try:
    with engine.connect() as conn:
        df = pd.read_sql("SELECT * FROM churn_insights", conn)
except Exception as e:
    print(f"Failed to load churn_insights: {e}")
    sys.exit(1)

if df.empty:
    sys.exit("churn_insights table is empty — run generate_churn_analysis.py first.")

print(f"Loaded {len(df)} records for model training.")

# -------------------------------------------------------------------
# 3️⃣ Prepare Training Data
# -------------------------------------------------------------------

# Clean data
df = df.infer_objects(copy=False).fillna(0)

# Create churn label based on adjusted probability
df["churn_label"] = (df["adjusted_churn_probability"] > 0.5).astype(int)

feature_cols = [
    "avg_overdue_days",
    "overdue_invoice_count",
    "total_invoices",
    "recovery_count",
    "rfm_score",
    "churn_probability",
    "adjusted_churn_probability",
]

X = df[feature_cols].astype(float)
y = df["churn_label"].astype(int)

# Split dataset
X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.25, random_state=42, stratify=y
)

# -------------------------------------------------------------------
# 4️⃣ Feature Scaling
# -------------------------------------------------------------------
scaler = StandardScaler()
X_train_scaled = scaler.fit_transform(X_train)
X_test_scaled = scaler.transform(X_test)

# -------------------------------------------------------------------
# 5️⃣ Train Model
# -------------------------------------------------------------------
model = RandomForestClassifier(
    n_estimators=200,
    random_state=42,
    max_depth=6,
    class_weight="balanced_subsample",
)
model.fit(X_train_scaled, y_train)

# -------------------------------------------------------------------
# 6️⃣ Evaluate Model
# -------------------------------------------------------------------
y_pred = model.predict(X_test_scaled)
y_prob = model.predict_proba(X_test_scaled)[:, 1]

auc = roc_auc_score(y_test, y_prob)
report = classification_report(y_test, y_pred)
cm = confusion_matrix(y_test, y_pred)

print("\nModel training complete.")
print(f"AUC: {auc:.4f}")
print(report)

# -------------------------------------------------------------------
# 7️⃣ Save Artifacts
# -------------------------------------------------------------------
os.makedirs("models", exist_ok=True)
os.makedirs("outputs", exist_ok=True)

joblib.dump(model, "models/churn_model.pkl")
joblib.dump(scaler, "models/churn_scaler.pkl")

# -------------------------------------------------------------------
# 8️⃣ Feature Importance Plot
# -------------------------------------------------------------------
importances = model.feature_importances_
indices = np.argsort(importances)[::-1]

plt.figure(figsize=(8, 5))
plt.title("Feature Importance - Churn Prediction Model")
plt.bar(range(len(feature_cols)), importances[indices])
plt.xticks(range(len(feature_cols)), [feature_cols[i] for i in indices],
           rotation=45, ha='right')
plt.tight_layout()
plt.savefig("outputs/churn_feature_importance.png")
plt.close()

# -------------------------------------------------------------------
# 9️⃣ Write Metrics Summary
# -------------------------------------------------------------------
report_path = "outputs/churn_model_report.txt"
with open(report_path, "w", encoding="utf-8") as f:
    f.write(f"Churn Model Training Report - {RUN_TIMESTAMP}\n\n")
    f.write(f"AUC: {auc:.4f}\n\n")
    f.write("Classification Report:\n")
    f.write(report)
    f.write("\nConfusion Matrix:\n")
    f.write(str(cm))
    f.write("\n\nFeature Importance:\n")
    for i in indices:
        f.write(f"{feature_cols[i]}: {importances[i]:.4f}\n")

print("\nArtifacts saved:")
print(" - models/churn_model.pkl")
print(" - models/churn_scaler.pkl")
print(" - outputs/churn_feature_importance.png")
print(f" - {report_path}")

# -------------------------------------------------------------------
# 🔟 Log Run (Optional)
# -------------------------------------------------------------------
try:
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO automation_run_log (
                started_at, dunning_status, curing_status, validation_status,
                run_success, error_excerpt
            ) VALUES (:started_at, 'Success', 'Success', 'Success', 1, '')
        """), {'started_at': RUN_TIMESTAMP})
except Exception as e:
    print(f"Could not log to automation_run_log: {e}")

print("\nDone.")
