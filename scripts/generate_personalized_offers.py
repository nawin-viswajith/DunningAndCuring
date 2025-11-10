#!/usr/bin/env python3
"""
generate_personalized_offers.py
------------------------------------------------------------
Hybrid rule-based + ML personalized offer generation script.
Now includes auto-schema repair for robust production use.
------------------------------------------------------------
"""

import os
import datetime as dt
import json
import pandas as pd
import numpy as np
from sqlalchemy import create_engine, text
from sklearn.model_selection import train_test_split
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_squared_error, r2_score
from dotenv import load_dotenv
import joblib

# -------------------------------------------------------------------
# 1️⃣ Setup
# -------------------------------------------------------------------
load_dotenv()

MYSQL_URL = (
    f"mysql+pymysql://{os.getenv('MYSQL_USER')}:{os.getenv('MYSQL_PASSWORD')}"
    f"@{os.getenv('MYSQL_HOST')}:{os.getenv('MYSQL_PORT')}/{os.getenv('MYSQL_DB')}"
)
engine = create_engine(MYSQL_URL, pool_pre_ping=True)

RUN_TS = dt.datetime.now(dt.timezone.utc).isoformat()

LOG_PREFIX = f"{dt.datetime.now(dt.timezone.utc).isoformat()} -"
def log(msg):
    print(f"{LOG_PREFIX} {msg}")

# -------------------------------------------------------------------
# 2️⃣ Auto Schema Verification
# -------------------------------------------------------------------
def ensure_schema():
    """Ensure required columns exist in personalized_offers table."""
    required_cols = {
        "segment": "ALTER TABLE personalized_offers ADD COLUMN segment VARCHAR(50) DEFAULT 'individual' AFTER avg_overdue_days;",
        "ml_offer_confidence": "ALTER TABLE personalized_offers ADD COLUMN ml_offer_confidence DECIMAL(6,4) DEFAULT NULL AFTER channel;"
    }

    with engine.begin() as conn:
        df = pd.read_sql("SHOW COLUMNS FROM personalized_offers", conn)
        existing = df["Field"].tolist()
        for col, alter_sql in required_cols.items():
            if col not in existing:
                log(f"⚙️  Missing column '{col}' — creating it...")
                conn.execute(text(alter_sql))
            else:
                log(f"✅ Column '{col}' already exists.")

# -------------------------------------------------------------------
# 3️⃣ Load Data
# -------------------------------------------------------------------
def load_data():
    log("📥 Loading source data from DB...")
    with engine.connect() as conn:
        churn = pd.read_sql("SELECT * FROM churn_insights", conn)
        users = pd.read_sql("SELECT user_id, client_id FROM users", conn)
        clients = pd.read_sql("SELECT client_id, client_name FROM clients", conn)

    users["segment"] = users["client_id"].apply(lambda x: "corporate" if pd.notna(x) else "individual")
    df = churn.merge(users[["user_id", "segment"]], on="user_id", how="left")
    log(f"✅ Loaded {len(df)} records.")
    return df

# -------------------------------------------------------------------
# 4️⃣ Offer Logic
# -------------------------------------------------------------------
def generate_offer(row):
    cp = float(row.get("churn_probability") or 0)
    overdue = float(row.get("avg_overdue_days") or 0)
    seg = row.get("segment", "individual")

    offer = "Standard retention message"
    tone = "neutral"
    channel = "email"

    if seg == "corporate":
        offer = "Dedicated Account Support & Priority Billing"
        tone = "professional"
        channel = "account_manager"
    else:
        if cp >= 0.8:
            offer = "25% Discount on Next Billing Cycle"
            tone = "empathetic"
            channel = "email"
        elif 0.6 <= cp < 0.8:
            offer = "15% Loyalty Discount + Free Add-on"
            tone = "friendly"
            channel = "email"
        elif 0.4 <= cp < 0.6:
            offer = "Refer-a-Friend and Earn Rewards"
            tone = "upbeat"
            channel = "sms"
        else:
            offer = "Thank You for Staying with Us"
            tone = "appreciative"
            channel = "email"

        if overdue > 30:
            offer += " | Late Fee Waiver Included"
            tone = "considerate"

    msg = (
        f"Hi {{name}}, based on your recent account activity, "
        f"we’d like to offer you: {offer}. "
        f"This message is crafted in a {tone} tone and will be sent via {channel}."
    )

    return offer, tone, channel, msg

# -------------------------------------------------------------------
# 5️⃣ ML Scoring Hook
# -------------------------------------------------------------------
MODEL_PATH = "models/ml_offer_confidence.pkl"

def train_or_load_model(df):
    """Train simple regression model or load existing one."""
    X = df[["churn_probability", "avg_overdue_days"]].fillna(0)
    y = np.clip(1 - df["churn_probability"] + (df["avg_overdue_days"] / 3650), 0, 1)

    if os.path.exists(MODEL_PATH):
        model = joblib.load(MODEL_PATH)
        log("🔁 Loaded existing ML model from disk.")
    else:
        log("🎓 Training new ML offer success model...")
        X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)
        model = LinearRegression()
        model.fit(X_train, y_train)
        preds = model.predict(X_test)
        rmse = mean_squared_error(y_test, preds) ** 0.5
        r2 = r2_score(y_test, preds)
        log(f"✅ Model trained: RMSE={rmse:.4f}, R²={r2:.4f}")
        joblib.dump(model, MODEL_PATH)
    return model

# -------------------------------------------------------------------
# 6️⃣ Main Execution
# -------------------------------------------------------------------
def main():
    log("🚀 Starting hybrid personalized offer generation at " + RUN_TS)
    ensure_schema()
    df = load_data()
    model = train_or_load_model(df)

    # Generate offers
    offers = []
    for _, row in df.iterrows():
        offer, tone, channel, msg = generate_offer(row)
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            conf = float(model.predict([[row["churn_probability"], row["avg_overdue_days"]]])[0])
        offers.append({
            "user_id": row["user_id"],
            "churn_probability": row["churn_probability"],
            "avg_overdue_days": row["avg_overdue_days"],
            "segment": row.get("segment", "individual"),
            "recommended_offer": offer,
            "tone": tone,
            "channel": channel,
            "ml_offer_confidence": round(conf * 100, 2),
            "offer_message": msg,
            "created_at": dt.datetime.now(dt.timezone.utc)
        })

    offers_df = pd.DataFrame(offers)
    log(f"🤖 ML offer confidence scores added.")

    # Write to DB
    with engine.begin() as conn:
        offers_df.to_sql("personalized_offers", conn, if_exists="replace", index=False)
    log(f"💾 {len(offers_df)} offers written to personalized_offers.")

    # Sample export
    os.makedirs("outputs", exist_ok=True)
    json_path = os.path.join("outputs", "personalized_offers_sample.json")
    offers_df.head(20).to_json(json_path, orient="records", indent=2, date_format="iso")
    log(f"📁 Sample JSON exported to: {json_path}")

    seg_counts = offers_df.groupby("segment")["user_id"].count().to_dict()
    for seg, count in seg_counts.items():
        log(f"  👥 {seg}: {count} users personalized.")

    log("🏁 Hybrid personalization completed successfully.")

# -------------------------------------------------------------------
if __name__ == "__main__":
    main()
