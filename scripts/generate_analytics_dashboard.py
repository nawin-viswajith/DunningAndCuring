#!/usr/bin/env python3
"""
generate_analytics_dashboard.py
--------------------------------------------------------------------
Generates a visual analytics dashboard summarizing:
- Offer personalization effectiveness
- ML model performance
- Churn & recovery trends
- Segment distribution
--------------------------------------------------------------------
"""

import os
import datetime as dt
import pandas as pd
import matplotlib.pyplot as plt
from sqlalchemy import create_engine
from dotenv import load_dotenv

# -------------------------------------------------------------------
# 1️⃣ Setup & Paths
# -------------------------------------------------------------------
load_dotenv()

MYSQL_URL = (
    f"mysql+pymysql://{os.getenv('MYSQL_USER')}:{os.getenv('MYSQL_PASSWORD')}"
    f"@{os.getenv('MYSQL_HOST')}:{os.getenv('MYSQL_PORT')}/{os.getenv('MYSQL_DB')}"
)

engine = create_engine(MYSQL_URL, pool_pre_ping=True)
RUN_TS = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

OUTPUT_DIR = os.path.join("outputs", "dashboard")
os.makedirs(OUTPUT_DIR, exist_ok=True)

# -------------------------------------------------------------------
# 2️⃣ Data Loading
# -------------------------------------------------------------------
def load_data():
    print("📥 Loading analytics and personalization data...")

    with engine.connect() as conn:
        analytics = pd.read_sql("SELECT * FROM analytics_summary", conn)
        offers = pd.read_sql("SELECT * FROM personalized_offers", conn)
        models = pd.read_sql("SELECT * FROM model_registry ORDER BY trained_at DESC", conn)
        curing = pd.read_sql("SELECT recovered_at FROM curing_events", conn)
        dunning = pd.read_sql("SELECT triggered_at FROM dunning_events", conn)

    return analytics, offers, models, curing, dunning

# -------------------------------------------------------------------
# 3️⃣ Plot Utilities
# -------------------------------------------------------------------
def save_chart(fig, name):
    path = os.path.join(OUTPUT_DIR, name)
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    print(f"📊 Saved: {path}")

# -------------------------------------------------------------------
# 4️⃣ Charts
# -------------------------------------------------------------------
def plot_offer_distribution(offers):
    fig, ax = plt.subplots(figsize=(8, 5))
    offers.plot.scatter(x="churn_probability", y="ml_offer_confidence", c="blue", alpha=0.6, ax=ax)
    ax.set_title("Churn Probability vs ML Offer Confidence")
    ax.set_xlabel("Churn Probability")
    ax.set_ylabel("ML Offer Confidence (%)")
    save_chart(fig, "churn_vs_confidence.png")

def plot_segment_breakdown(offers):
    fig, ax = plt.subplots(figsize=(6, 5))
    seg_counts = offers["segment"].value_counts()
    seg_counts.plot(kind="bar", ax=ax)
    ax.set_title("User Segment Breakdown")
    ax.set_ylabel("Number of Users")
    save_chart(fig, "segment_breakdown.png")

def plot_model_performance(models):
    if models.empty:
        return
    fig, ax = plt.subplots(figsize=(8, 5))
    models.plot(x="trained_at", y="accuracy", marker="o", ax=ax)
    ax.set_title("ML Model Accuracy Over Time")
    ax.set_xlabel("Training Timestamp")
    ax.set_ylabel("Accuracy (1 - RMSE)")
    save_chart(fig, "model_accuracy.png")

def plot_recovery_trends(curing, dunning):
    curing["date"] = pd.to_datetime(curing["recovered_at"]).dt.date
    dunning["date"] = pd.to_datetime(dunning["triggered_at"]).dt.date

    curing_daily = curing.groupby("date").size().rename("curing_count")
    dunning_daily = dunning.groupby("date").size().rename("dunning_count")
    combined = pd.concat([curing_daily, dunning_daily], axis=1).fillna(0)

    fig, ax = plt.subplots(figsize=(9, 5))
    combined.plot(ax=ax)
    ax.set_title("Dunning vs Curing Events (Daily)")
    ax.set_xlabel("Date")
    ax.set_ylabel("Event Count")
    save_chart(fig, "dunning_vs_curing.png")

# -------------------------------------------------------------------
# 5️⃣ HTML Dashboard Assembly
# -------------------------------------------------------------------
def build_html_dashboard():
    html_path = os.path.join(OUTPUT_DIR, "index.html")

    html = f"""
    <html>
    <head>
        <title>Dunning & Curing Analytics Dashboard</title>
        <style>
            body {{ font-family: Arial, sans-serif; margin: 40px; }}
            h1 {{ color: #2a3f5f; }}
            img {{ width: 90%; margin-bottom: 30px; border-radius: 8px; box-shadow: 0 0 10px #ccc; }}
            .timestamp {{ color: gray; font-size: 0.9em; }}
        </style>
    </head>
    <body>
        <h1>📊 Dunning & Curing Analytics Dashboard</h1>
        <p class="timestamp">Generated at: {RUN_TS}</p>
        <h2>ML Offer Personalization</h2>
        <img src="churn_vs_confidence.png" alt="Churn vs Confidence">
        <h2>Segment Distribution</h2>
        <img src="segment_breakdown.png" alt="Segment Breakdown">
        <h2>ML Model Accuracy Over Time</h2>
        <img src="model_accuracy.png" alt="Model Accuracy">
        <h2>Dunning vs Curing Events</h2>
        <img src="dunning_vs_curing.png" alt="Dunning vs Curing">
    </body>
    </html>
    """

    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html)

    print(f"📁 Dashboard assembled at: {html_path}")

# -------------------------------------------------------------------
# 6️⃣ Main
# -------------------------------------------------------------------
def main():
    print(f"🚀 Starting dashboard generation at {RUN_TS}")
    analytics, offers, models, curing, dunning = load_data()

    plot_offer_distribution(offers)
    plot_segment_breakdown(offers)
    plot_model_performance(models)
    plot_recovery_trends(curing, dunning)
    build_html_dashboard()

    print("✅ Dashboard generation complete.")

if __name__ == "__main__":
    main()
