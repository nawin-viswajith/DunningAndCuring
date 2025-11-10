#!/usr/bin/env python3
"""
generate_analytics_summary_extended.py
------------------------------------------------------------
Consolidated KPI analytics report generator.
Combines churn, personalization, dunning, curing, and model data
into a unified JSON + HTML dashboard-ready summary.
------------------------------------------------------------
"""

import os
import datetime as dt
import pandas as pd
from sqlalchemy import create_engine, text
from dotenv import load_dotenv
import json

# -------------------------------------------------------------------
# 1️⃣ Setup
# -------------------------------------------------------------------
load_dotenv()

MYSQL_URL = (
    f"mysql+pymysql://{os.getenv('MYSQL_USER')}:{os.getenv('MYSQL_PASSWORD')}"
    f"@{os.getenv('MYSQL_HOST')}:{os.getenv('MYSQL_PORT')}/{os.getenv('MYSQL_DB')}"
)
engine = create_engine(MYSQL_URL, pool_pre_ping=True)

os.makedirs("outputs/dashboard", exist_ok=True)
now = dt.datetime.now(dt.timezone.utc)
timestamp = now.strftime("%Y-%m-%d %H:%M:%S")

def log(msg):
    print(f"{timestamp} - {msg}")

# -------------------------------------------------------------------
# 2️⃣ Load data from DB
# -------------------------------------------------------------------
def load_data():
    with engine.connect() as conn:
        churn = pd.read_sql("SELECT * FROM churn_insights", conn)
        offers = pd.read_sql("SELECT * FROM personalized_offers", conn)
        dunning = pd.read_sql("SELECT triggered_at FROM dunning_events", conn)
        curing = pd.read_sql("SELECT recovered_at FROM curing_events", conn)
        model = pd.read_sql("SELECT trained_at, accuracy, auc_score FROM model_registry", conn)
    return churn, offers, dunning, curing, model

# -------------------------------------------------------------------
# 3️⃣ Compute key performance metrics
# -------------------------------------------------------------------
def compute_metrics(churn, offers, dunning, curing, model):
    total_users = churn["user_id"].nunique()
    avg_churn = churn["churn_probability"].mean()
    avg_adjusted = churn["adjusted_churn_probability"].mean()
    avg_overdue = churn["avg_overdue_days"].mean()

    offer_conf_mean = offers["ml_offer_confidence"].mean() if "ml_offer_confidence" in offers.columns else None
    offer_segments = offers.groupby("segment")["user_id"].count().to_dict()

    dunning_count = len(dunning)
    curing_count = len(curing)
    curing_ratio = curing_count / max(dunning_count, 1)

    latest_model = model.sort_values("trained_at", ascending=False).head(1)
    model_acc = float(latest_model["accuracy"].iloc[0]) if not latest_model.empty else None
    model_auc = float(latest_model["auc_score"].iloc[0]) if not latest_model.empty else None

    summary = {
        "timestamp": timestamp,
        "totals": {
            "total_users": int(total_users),
            "avg_churn_probability": round(float(avg_churn), 4),
            "avg_adjusted_churn": round(float(avg_adjusted or 0), 4),
            "avg_overdue_days": round(float(avg_overdue or 0), 2),
        },
        "offers": {
            "avg_confidence": round(float(offer_conf_mean or 0), 2),
            "segments": offer_segments,
        },
        "process": {
            "dunning_events": int(dunning_count),
            "curing_events": int(curing_count),
            "curing_to_dunning_ratio": round(float(curing_ratio), 3),
        },
        "model": {
            "accuracy": round(float(model_acc or 0), 4),
            "auc_score": round(float(model_auc or 0), 4),
        },
        "health": {
            "system_status": "Healthy" if model_acc and model_acc > 0.9 else "Needs Attention",
            "last_run": timestamp,
        },
    }

    return summary

# -------------------------------------------------------------------
# 4️⃣ Export JSON + HTML summary
# -------------------------------------------------------------------
def export_summary(summary):
    json_path = os.path.join("outputs/dashboard", "analytics_summary_extended.json")
    html_path = os.path.join("outputs/dashboard", "analytics_summary_extended.html")

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    log(f"📁 JSON summary written to {json_path}")

    # Simple HTML version
    html = f"""
    <html>
    <head><title>Dunning & Curing - Extended Analytics Summary</title>
    <style>
      body {{ font-family: 'Segoe UI', sans-serif; background: #fafafa; color: #333; margin: 40px; }}
      h1 {{ color: #1a73e8; }}
      table {{ border-collapse: collapse; margin-top: 10px; }}
      th, td {{ padding: 8px 12px; border: 1px solid #ccc; }}
      .green {{ color: green; }}
      .red {{ color: red; }}
    </style>
    </head>
    <body>
      <h1>📊 Extended Analytics Summary Report</h1>
      <p><b>Generated:</b> {timestamp}</p>

      <h2>1️⃣ Overall Totals</h2>
      <table>
        <tr><th>Total Users</th><td>{summary['totals']['total_users']}</td></tr>
        <tr><th>Avg Churn Probability</th><td>{summary['totals']['avg_churn_probability']}</td></tr>
        <tr><th>Avg Adjusted Churn</th><td>{summary['totals']['avg_adjusted_churn']}</td></tr>
        <tr><th>Avg Overdue Days</th><td>{summary['totals']['avg_overdue_days']}</td></tr>
      </table>

      <h2>2️⃣ Offer Insights</h2>
      <table>
        <tr><th>Avg Offer Confidence</th><td>{summary['offers']['avg_confidence']}</td></tr>
        <tr><th>Segments</th><td>{summary['offers']['segments']}</td></tr>
      </table>

      <h2>3️⃣ Process Health</h2>
      <table>
        <tr><th>Dunning Events</th><td>{summary['process']['dunning_events']}</td></tr>
        <tr><th>Curing Events</th><td>{summary['process']['curing_events']}</td></tr>
        <tr><th>Curing/Dunning Ratio</th><td>{summary['process']['curing_to_dunning_ratio']}</td></tr>
      </table>

      <h2>4️⃣ ML Model</h2>
      <table>
        <tr><th>Accuracy</th><td>{summary['model']['accuracy']}</td></tr>
        <tr><th>AUC Score</th><td>{summary['model']['auc_score']}</td></tr>
      </table>

      <h2>5️⃣ System Health</h2>
      <p>Status: <b class="{ 'green' if summary['health']['system_status']=='Healthy' else 'red' }">
        {summary['health']['system_status']}
      </b></p>
    </body>
    </html>
    """

    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html)
    log(f"🌐 HTML summary written to {html_path}")

# -------------------------------------------------------------------
# 5️⃣ Run
# -------------------------------------------------------------------
def main():
    log("🚀 Generating extended analytics summary...")
    churn, offers, dunning, curing, model = load_data()
    summary = compute_metrics(churn, offers, dunning, curing, model)
    export_summary(summary)
    log("✅ Extended analytics summary generation complete.")

if __name__ == "__main__":
    main()
