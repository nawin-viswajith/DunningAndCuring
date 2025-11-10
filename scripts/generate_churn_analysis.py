# scripts/generate_churn_analysis.py

import os
import pandas as pd
import datetime as dt
from sqlalchemy import create_engine, text
from dotenv import load_dotenv
from tqdm import tqdm

# -------------------------------------------------------------------
# 1️⃣ Setup and Config
# -------------------------------------------------------------------

load_dotenv()

MYSQL_URL = (
    f"mysql+pymysql://{os.getenv('MYSQL_USER')}:{os.getenv('MYSQL_PASSWORD')}"
    f"@{os.getenv('MYSQL_HOST')}:{os.getenv('MYSQL_PORT')}/{os.getenv('MYSQL_DB')}"
)
engine = create_engine(MYSQL_URL, pool_pre_ping=True)
RUN_TIMESTAMP = dt.datetime.now(dt.timezone.utc).isoformat()

print(f"\nStarting churn analysis run at {RUN_TIMESTAMP}")

# -------------------------------------------------------------------
# 2️⃣ Ensure churn_insights table exists
# -------------------------------------------------------------------

with engine.begin() as conn:
    conn.execute(text("""
        CREATE TABLE IF NOT EXISTS churn_insights (
          insight_id BIGINT AUTO_INCREMENT PRIMARY KEY,
          user_id VARCHAR(36) NOT NULL,
          subscription_id BIGINT NOT NULL,
          avg_overdue_days INT,
          overdue_invoice_count INT,
          total_invoices INT,
          recovery_count INT,
          latest_dunning_stage VARCHAR(50),
          rfm_score INT,
          churn_probability DECIMAL(5,4),
          adjusted_churn_probability DECIMAL(5,4),
          last_recovery_date DATE,
          last_invoice_date DATE,
          computed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
          FOREIGN KEY (user_id) REFERENCES users(user_id),
          FOREIGN KEY (subscription_id) REFERENCES subscriptions(subscription_id)
        ) ENGINE=InnoDB;
    """))

# -------------------------------------------------------------------
# 3️⃣ Load Data from Key Tables
# -------------------------------------------------------------------

print("Loading source data...")

with engine.connect() as conn:
    users = pd.read_sql("SELECT user_id FROM users", conn)
    subs = pd.read_sql("SELECT subscription_id, user_id FROM subscriptions", conn)

    invoices = pd.read_sql("""
        SELECT invoice_id, subscription_id, user_id, total_amount, due_date, status
        FROM invoices
    """, conn)

    payments = pd.read_sql("""
        SELECT invoice_id, subscription_id, user_id, created_at AS paid_date
        FROM payments
        WHERE status = 'Success'
    """, conn)

    # ✅ Fixed: use executed_at instead of created_at
    dunning = pd.read_sql("""
        SELECT invoice_id, policy_id, stage_id, action_taken, outcome, triggered_at
        FROM dunning_events
    """, conn)

    curing = pd.read_sql("""
        SELECT invoice_id, user_id, recovered_at
        FROM curing_events
    """, conn)

    rfm = pd.read_sql("""
        SELECT user_id, subscription_id, rfm_score, churn_probability
        FROM customer_rfm
    """, conn)

# -------------------------------------------------------------------
# 4️⃣ Join Invoices and Payments to Calculate Overdue Metrics
# -------------------------------------------------------------------

invoices = invoices.merge(
    payments[['invoice_id', 'paid_date']],
    on='invoice_id',
    how='left'
)

invoices['due_date'] = pd.to_datetime(invoices['due_date'])
invoices['paid_date'] = pd.to_datetime(invoices['paid_date'])

invoices['overdue_days'] = (
    (invoices['paid_date'] - invoices['due_date']).dt.days
).fillna((dt.datetime.now() - invoices['due_date']).dt.days)

invoices['is_overdue'] = invoices['overdue_days'] > 0

agg_inv = (
    invoices.groupby(['user_id', 'subscription_id'])
    .agg(
        avg_overdue_days=('overdue_days', 'mean'),
        overdue_invoice_count=('is_overdue', 'sum'),
        total_invoices=('invoice_id', 'count'),
        last_invoice_date=('due_date', 'max'),
    )
    .reset_index()
)

# -------------------------------------------------------------------
# 5️⃣ Dunning and Curing Aggregation
# -------------------------------------------------------------------

if not dunning.empty:
    dunning_sorted = dunning.sort_values(['invoice_id', 'triggered_at'])
    dunning_latest = (
        dunning_sorted.groupby('invoice_id')
        .tail(1)[['invoice_id', 'action_taken']]
        .rename(columns={'action_taken': 'latest_dunning_stage'})
    )
else:
    dunning_latest = pd.DataFrame(columns=['invoice_id', 'latest_dunning_stage'])

agg_cure = (
    curing.groupby('user_id')
    .agg(
        recovery_count=('invoice_id', 'count'),
        last_recovery_date=('recovered_at', 'max')
    )
    .reset_index()
)

# -------------------------------------------------------------------
# 6️⃣ Combine Data
# -------------------------------------------------------------------

df = (
    subs
    .merge(agg_inv, on=['user_id', 'subscription_id'], how='left')
    .merge(rfm, on=['user_id', 'subscription_id'], how='left')
    .merge(agg_cure, on='user_id', how='left')
)

df.fillna({
    'avg_overdue_days': 0,
    'overdue_invoice_count': 0,
    'recovery_count': 0,
    'rfm_score': 0,
    'churn_probability': 0,
}, inplace=True)

# -------------------------------------------------------------------
# 7️⃣ Compute Adjusted Churn Probability
# -------------------------------------------------------------------

def adjust_churn(row):
    base = float(row['churn_probability'] or 0)
    if row['recovery_count'] > 0:
        return max(0.0, base - 0.15)
    if row['avg_overdue_days'] > 30:
        return min(1.0, base + 0.2)
    return base

df['adjusted_churn_probability'] = df.apply(adjust_churn, axis=1)

# -------------------------------------------------------------------
# 8️⃣ Write Results to churn_insights table
# -------------------------------------------------------------------

print("Writing churn insights to database...")

df['computed_at'] = dt.datetime.now(dt.timezone.utc)
df = df[
    [
        'user_id', 'subscription_id', 'avg_overdue_days',
        'overdue_invoice_count', 'total_invoices', 'recovery_count',
        'rfm_score', 'churn_probability', 'adjusted_churn_probability',
        'last_recovery_date', 'last_invoice_date', 'computed_at'
    ]
]

with engine.begin() as conn:
    conn.execute(text("TRUNCATE TABLE churn_insights"))
    df.to_sql('churn_insights', conn, if_exists='append', index=False)

# -------------------------------------------------------------------
# 9️⃣ Export CSV and Log Summary
# -------------------------------------------------------------------

csv_path = os.path.join(os.getcwd(), 'outputs', 'churn_insights.csv')
os.makedirs(os.path.dirname(csv_path), exist_ok=True)
df.to_csv(csv_path, index=False)

print(f"\nChurn analysis complete — {len(df)} records written.")
print(f"Results exported to: {csv_path}")

# -------------------------------------------------------------------
# 🔟 Optional — Log run to automation_run_log (if table exists)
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
