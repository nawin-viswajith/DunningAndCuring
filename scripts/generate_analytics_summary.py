import os
import datetime as dt
import pandas as pd
from sqlalchemy import create_engine, text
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

RUN_DATE = dt.date.today()
RUN_TIMESTAMP = dt.datetime.now(dt.timezone.utc).isoformat()

print(f"\n🚀 Starting analytics summary run at {RUN_TIMESTAMP}")

# -------------------------------------------------------------------
# 2️⃣ Load source data
# -------------------------------------------------------------------

with engine.connect() as conn:
    churn = pd.read_sql("SELECT * FROM churn_insights", conn)
    curing = pd.read_sql("SELECT * FROM curing_events", conn)
    users = pd.read_sql("SELECT user_id, client_id FROM users", conn)
    clients = pd.read_sql("SELECT client_id, client_name FROM clients", conn)

# Merge client info to determine segments
users["segment"] = users["client_id"].apply(lambda x: "corporate" if pd.notna(x) else "individual")
churn = churn.merge(users[["user_id", "segment"]], on="user_id", how="left")

# -------------------------------------------------------------------
# 3️⃣ Basic metrics
# -------------------------------------------------------------------

summary_rows = []

for seg in churn["segment"].unique():
    seg_data = churn[churn["segment"] == seg]

    total_users = seg_data["user_id"].nunique()
    high_risk_users = seg_data[seg_data["churn_probability"] > 0.6]["user_id"].nunique()
    recovered_users = curing[curing["user_id"].isin(seg_data["user_id"])].user_id.nunique()
    avg_churn = round(seg_data["churn_probability"].mean(), 4)
    avg_adj_churn = round(seg_data["adjusted_churn_probability"].mean(), 4)
    avg_overdue = round(seg_data["avg_overdue_days"].mean(), 2)

    summary_rows.append({
        "summary_date": RUN_DATE,
        "segment": seg,
        "total_users": total_users,
        "high_risk_users": high_risk_users,
        "recovered_users": recovered_users,
        "avg_churn_probability": avg_churn,
        "avg_adjusted_churn": avg_adj_churn,
        "avg_overdue_days": avg_overdue,
        "created_at": dt.datetime.now(dt.timezone.utc)
    })

summary_df = pd.DataFrame(summary_rows)

# -------------------------------------------------------------------
# 4️⃣ Write to DB (append mode)
# -------------------------------------------------------------------

print("📝 Writing analytics summary to database...")

with engine.begin() as conn:
    summary_df.to_sql("analytics_summary", conn, if_exists="append", index=False)

# -------------------------------------------------------------------
# 5️⃣ Export CSV for archive
# -------------------------------------------------------------------

os.makedirs("outputs", exist_ok=True)
csv_path = os.path.join("outputs", "analytics_summary.csv")
summary_df.to_csv(csv_path, index=False)

# -------------------------------------------------------------------
# 6️⃣ Log summary
# -------------------------------------------------------------------

print(f"\n✅ Analytics summary complete — {len(summary_df)} segment(s) processed.")
for _, row in summary_df.iterrows():
    print(f"  📊 {row['segment'].capitalize()} — Users: {row['total_users']}, High Risk: {row['high_risk_users']}, "
          f"Recovered: {row['recovered_users']}, Avg Churn: {row['avg_churn_probability']}")

print(f"\n📁 Results exported to: {csv_path}")

# -------------------------------------------------------------------
# 7️⃣ Optional: Log run to automation_run_log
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
    print(f"⚠️ Could not log to automation_run_log: {e}")

print("\n🏁 Done.")
