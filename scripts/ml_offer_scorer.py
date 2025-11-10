#!/usr/bin/env python3
"""
ml_offer_scorer.py
--------------------------------
ML-backed personalization scorer:
- Reads churn_insights, dunning/curing history, personalized_offers if available
- Trains or loads a lightweight regression model
- Outputs predicted "offer success likelihood" per user_id
- Updates model_registry with metrics and timestamp
"""

import os
import datetime as dt
import pandas as pd
import numpy as np
from sqlalchemy import create_engine, text
from sklearn.model_selection import train_test_split
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_squared_error, r2_score
import joblib
from dotenv import load_dotenv

# -------------------------------------------------------------------
# Setup
# -------------------------------------------------------------------
load_dotenv()

MYSQL_URL = (
    f"mysql+pymysql://{os.getenv('MYSQL_USER')}:{os.getenv('MYSQL_PASSWORD')}"
    f"@{os.getenv('MYSQL_HOST')}:{os.getenv('MYSQL_PORT')}/{os.getenv('MYSQL_DB')}"
)
engine = create_engine(MYSQL_URL, pool_pre_ping=True)

MODEL_PATH = os.path.join("models", "ml_offer_scorer.joblib")
os.makedirs("models", exist_ok=True)

RUN_TS = dt.datetime.now(dt.timezone.utc)
RUN_ISO = RUN_TS.isoformat()

# -------------------------------------------------------------------
# 1️⃣ Load training data
# -------------------------------------------------------------------
def load_training_data():
    with engine.connect() as conn:
        churn = pd.read_sql("""
            SELECT user_id, churn_probability, avg_overdue_days, overdue_invoice_count,
                   recovery_count, rfm_score, adjusted_churn_probability
            FROM churn_insights
        """, conn)

        dunning = pd.read_sql("""
            SELECT user_id, COUNT(*) AS dunning_events
            FROM dunning_events
            GROUP BY user_id
        """, conn)

        curing = pd.read_sql("""
            SELECT user_id, COUNT(*) AS cures
            FROM curing_events
            GROUP BY user_id
        """, conn)

        # Combine
        df = churn.merge(dunning, on="user_id", how="left").merge(curing, on="user_id", how="left")
        df.fillna({"dunning_events": 0, "cures": 0}, inplace=True)

        # Fake label for training — simulate offer success rate based on churn & recovery
        # In production, this would come from actual offer redemption data
        df["offer_success"] = (
            1 - df["churn_probability"] * 0.7
        ) + (df["cures"] * 0.05) - (df["avg_overdue_days"] / 1000)
        df["offer_success"] = df["offer_success"].clip(0, 1)

    return df

# -------------------------------------------------------------------
# 2️⃣ Train or load model
# -------------------------------------------------------------------
def train_or_load_model(df):
    X = df[["churn_probability", "avg_overdue_days", "rfm_score", "dunning_events", "cures"]].fillna(0)
    y = df["offer_success"]

    if os.path.exists(MODEL_PATH):
        model = joblib.load(MODEL_PATH)
        print("🔁 Loaded existing model from disk.")
        return model, None

    print("🎓 Training new ML model...")
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)
    model = RandomForestRegressor(
        n_estimators=100, max_depth=8, random_state=42, n_jobs=-1
    )
    model.fit(X_train, y_train)

    preds = model.predict(X_test)
    rmse = mean_squared_error(y_test, preds, squared=False)
    r2 = r2_score(y_test, preds)

    print(f"✅ Model trained — RMSE={rmse:.4f}, R²={r2:.4f}")

    # Save model
    joblib.dump(model, MODEL_PATH)
    return model, {"rmse": rmse, "r2": r2, "records": len(df)}

# -------------------------------------------------------------------
# 3️⃣ Apply model for scoring
# -------------------------------------------------------------------
def score_users(model, df):
    features = df[["churn_probability", "avg_overdue_days", "rfm_score", "dunning_events", "cures"]].fillna(0)
    df["predicted_offer_success"] = model.predict(features)
    df["ml_offer_confidence"] = (df["predicted_offer_success"] * 100).round(1)
    return df

# -------------------------------------------------------------------
# 4️⃣ Log model registry
# -------------------------------------------------------------------
def log_model(conn, metrics):
    conn.execute(text("""
        INSERT INTO model_registry (model_version, trained_at, records_used, auc_score, accuracy, retrain_reason, notes)
        VALUES (:model_version, :trained_at, :records_used, :auc_score, :accuracy, :retrain_reason, :notes)
    """), {
        "model_version": f"rf_v{RUN_TS.strftime('%Y%m%d%H%M%S')}",
        "trained_at": RUN_ISO,
        "records_used": metrics["records"],
        "auc_score": round(metrics["r2"], 4),
        "accuracy": 1 - round(metrics["rmse"], 4),
        "retrain_reason": "Automated periodic scoring",
        "notes": "ML offer scorer retrained successfully"
    })

# -------------------------------------------------------------------
# 5️⃣ Main
# -------------------------------------------------------------------
def main():
    print(f"\n🚀 Starting ML offer scorer run at {RUN_ISO}")

    df = load_training_data()
    model, metrics = train_or_load_model(df)
    scored = score_users(model, df)

    # Save scored results
    out_path = os.path.join("outputs", "ml_offer_scores.csv")
    scored.to_csv(out_path, index=False)
    print(f"📁 Scored user dataset exported to: {out_path}")

    if metrics:
        with engine.begin() as conn:
            log_model(conn, metrics)
        print("🧾 Model registry updated.")

    print("\n✅ ML scoring complete — ready for integration with offer generation.")

if __name__ == "__main__":
    main()
