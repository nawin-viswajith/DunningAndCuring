#!/usr/bin/env python3
"""
generate_analytics_dashboard_extended.py
------------------------------------------------------------
Creates a visual analytics dashboard using data from:
- churn_insights
- personalized_offers
- dunning_events / curing_events
- model_registry
- analytics_summary_extended.json
------------------------------------------------------------
Outputs:
  📁 outputs/dashboard/analytics_dashboard.html
  📊 Multiple trend PNGs
------------------------------------------------------------
"""

import os
import json
import datetime as dt
import pandas as pd
import matplotlib.pyplot as plt
from sqlalchemy import create_engine
from dotenv import load_dotenv

# -------------------------------------------------------------------
# 1️⃣ Setup
# -------------------------------------------------------------------
load_dotenv()

MYSQL_URL = (
    f"mysql+pymysql://{os.getenv('MYSQL_USER')}:{os.getenv('MYSQL_PASSWORD')}"
    f"@{os.getenv('MYSQL_HOST')}:{os.getenv('MYSQL_PORT')}/{os.getenv('MYSQL_DB')}"
)
engine = create_engine(MYSQL_URL, pool_pre_ping=True)

OUTPUT_DIR = "outputs/dashboard"
os.makedirs(OUTPUT_DIR, exist_ok=True)
timestamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

def log(msg):
    print(f"{timestamp} - {msg}")

# -------------------------------------------------------------------
# 2️⃣ Load data
# -------------------------------------------------------------------
def load_data():
    with engine.connect() as conn:
        churn = pd.read_sql("SELECT computed_at, churn_probability, adjusted_churn_probability FROM churn_insights", conn)
        offers = pd.read_sql("SELECT * FROM personalized_offers", conn)
        model = pd.read_sql("SELECT trained_at, accuracy, auc_score FROM model_registry ORDER BY trained_at", conn)
        curing = pd.read_sql("SELECT recovered_at FROM curing_events", conn)
        dunning = pd.read_sql("SELECT triggered_at FROM dunning_events", conn)

    churn["computed_at"] = pd.to_datetime(churn["computed_at"])
    model["trained_at"] = pd.to_datetime(model["trained_at"])
    curing["recovered_at"] = pd.to_datetime(curing["recovered_at"])
    dunning["triggered_at"] = pd.to_datetime(dunning["triggered_at"])
    return churn, offers, model, curing, dunning

# -------------------------------------------------------------------
# 3️⃣ Plot Functions
# -------------------------------------------------------------------
def plot_churn_trend(churn):
    plt.figure(figsize=(8,4))
    churn = churn.sort_values("computed_at")
    plt.plot(churn["computed_at"], churn["churn_probability"], label="Churn Probability", linewidth=2)
    plt.plot(churn["computed_at"], churn["adjusted_churn_probability"], label="Adjusted Churn", linestyle="--", linewidth=2)
    plt.title("Churn Probability Trend")
    plt.xlabel("Date")
    plt.ylabel("Probability")
    plt.legend()
    plt.tight_layout()
    path = os.path.join(OUTPUT_DIR, "churn_trend.png")
    plt.savefig(path)
    plt.close()
    return path

def plot_offer_confidence(offers):
    plt.figure(figsize=(6,4))
    if "ml_offer_confidence" in offers.columns:
        plt.hist(offers["ml_offer_confidence"].fillna(0), bins=20)
        plt.title("Distribution of ML Offer Confidence")
        plt.xlabel("Confidence")
        plt.ylabel("Count")
        plt.tight_layout()
        path = os.path.join(OUTPUT_DIR, "offer_confidence.png")
        plt.savefig(path)
        plt.close()
        return path
    return None

def plot_model_performance(model):
    plt.figure(figsize=(6,4))
    if not model.empty:
        plt.plot(model["trained_at"], model["accuracy"], marker="o", label="Accuracy")
        plt.plot(model["trained_at"], model["auc_score"], marker="x", label="AUC")
        plt.title("ML Model Performance Over Time")
        plt.xlabel("Training Date")
        plt.ylabel("Score")
        plt.legend()
        plt.tight_layout()
        path = os.path.join(OUTPUT_DIR, "model_performance.png")
        plt.savefig(path)
        plt.close()
        return path
    return None

def plot_curing_vs_dunning(curing, dunning):
    plt.figure(figsize=(6,4))
    curing_daily = curing["recovered_at"].dt.date.value_counts().sort_index()
    dunning_daily = dunning["triggered_at"].dt.date.value_counts().sort_index()
    plt.plot(dunning_daily.index, dunning_daily.values, label="Dunning Events", color="red")
    plt.plot(curing_daily.index, curing_daily.values, label="Curing Events", color="green")
    plt.title("Dunning vs Curing Activity")
    plt.xlabel("Date")
    plt.ylabel("Event Count")
    plt.legend()
    plt.tight_layout()
    path = os.path.join(OUTPUT_DIR, "curing_vs_dunning.png")
    plt.savefig(path)
    plt.close()
    return path

# -------------------------------------------------------------------
# 4️⃣ Dashboard HTML
# -------------------------------------------------------------------
def build_dashboard_html(images):
    html_path = os.path.join(OUTPUT_DIR, "analytics_dashboard.html")
    html = f"""
    <html>
    <head>
      <title>Dunning & Curing - Analytics Dashboard</title>
      <meta http-equiv="refresh" content="60">
      <style>
        body {{ font-family: 'Segoe UI', sans-serif; background: #fafafa; color: #333; margin: 40px; }}
        h1 {{ color: #1a73e8; }}
        img {{ max-width: 100%; margin: 20px 0; border-radius: 10px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }}
        .section {{ margin-bottom: 40px; }}
      </style>
    </head>
    <body>
      <h1>📈 Analytics Dashboard</h1>
      <p><b>Generated:</b> {timestamp}</p>
      <div class="section">
        <h2>1️⃣ Churn Trends</h2>
        <img src="churn_trend.png" alt="Churn Trend">
      </div>
      <div class="section">
        <h2>2️⃣ Offer Confidence</h2>
        <img src="offer_confidence.png" alt="Offer Confidence">
      </div>
      <div class="section">
        <h2>3️⃣ Model Performance</h2>
        <img src="model_performance.png" alt="Model Performance">
      </div>
      <div class="section">
        <h2>4️⃣ Dunning vs Curing</h2>
        <img src="curing_vs_dunning.png" alt="Curing vs Dunning">
      </div>
    </body>
    </html>
    """
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html)
    return html_path

# -------------------------------------------------------------------
# 5️⃣ Main
# -------------------------------------------------------------------
def main():
    log("🚀 Generating analytics dashboard...")
    churn, offers, model, curing, dunning = load_data()
    images = {
        "churn_trend": plot_churn_trend(churn),
        "offer_confidence": plot_offer_confidence(offers),
        "model_performance": plot_model_performance(model),
        "curing_vs_dunning": plot_curing_vs_dunning(curing, dunning),
    }
    html_path = build_dashboard_html(images)
    log(f"✅ Dashboard generated successfully: {html_path}")

if __name__ == "__main__":
    main()
