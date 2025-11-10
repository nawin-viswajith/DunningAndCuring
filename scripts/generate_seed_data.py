"""
Production-grade Data Seeder for Dunning & Curing System
--------------------------------------------------------
Fixes temporal alignment and enforces referential consistency.
All invoices, payments, and usage data now fall within subscription periods.
"""

import os
import uuid
import random
import datetime as dt
from decimal import Decimal

from faker import Faker
from tqdm import tqdm
import numpy as np
from sqlalchemy import create_engine, MetaData, Table, insert, select, func, text
from dotenv import load_dotenv
from dateutil.relativedelta import relativedelta

# ---------------------------------------------------------------------
# Load environment variables
# ---------------------------------------------------------------------
load_dotenv()

MYSQL_USER = os.getenv("MYSQL_USER")
MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD")
MYSQL_HOST = os.getenv("MYSQL_HOST", "localhost")
MYSQL_PORT = os.getenv("MYSQL_PORT", "3306")
MYSQL_DB = os.getenv("MYSQL_DB", "dunning_prod")

NUM_USERS = int(os.getenv("NUM_USERS", "1200"))
ACTIVE_RATIO = float(os.getenv("ACTIVE_RATIO", "0.85"))
YEARS_OF_DATA = int(os.getenv("YEARS_OF_DATA", "5"))

START_DATE = dt.date.today() - dt.timedelta(days=YEARS_OF_DATA * 365)
TODAY = dt.date.today()

MYSQL_URL = (
    f"mysql+pymysql://{MYSQL_USER}:{MYSQL_PASSWORD}@{MYSQL_HOST}:{MYSQL_PORT}/{MYSQL_DB}"
)

faker = Faker()
random.seed(42)
Faker.seed(42)

# ---------------------------------------------------------------------
# Database connection & reflection
# ---------------------------------------------------------------------
engine = create_engine(MYSQL_URL, pool_pre_ping=True, pool_size=10, max_overflow=20)
metadata = MetaData()
metadata.reflect(bind=engine)

t_users = metadata.tables.get("users")
t_plans = metadata.tables.get("plans")
t_plan_class = metadata.tables.get("plan_classification")
t_plan_cat = metadata.tables.get("plan_category")
t_perks = metadata.tables.get("perk_master")
t_invoices = metadata.tables.get("invoices")
t_payments = metadata.tables.get("payments")
t_usage = metadata.tables.get("usage_data")
t_rfm = metadata.tables.get("customer_rfm")
t_rfm_hist = metadata.tables.get("customer_rfm_history")
t_subscriptions = metadata.tables.get("subscriptions")

required = [
    t_users, t_plans, t_plan_class, t_plan_cat, t_perks,
    t_invoices, t_payments, t_usage, t_rfm, t_rfm_hist, t_subscriptions
]
if any(x is None for x in required):
    raise SystemExit("Missing required tables in database schema.")

# ---------------------------------------------------------------------
# Helper Functions
# ---------------------------------------------------------------------
def uuidv4() -> str:
    return str(uuid.uuid4())


def random_date(start: dt.date, end: dt.date) -> dt.date:
    delta = (end - start).days
    return start + dt.timedelta(days=random.randint(0, max(1, delta)))


def bulk_insert(conn, table, rows, batch_size=1000):
    if not rows:
        return
    for i in range(0, len(rows), batch_size):
        conn.execute(insert(table), rows[i:i + batch_size])


# ---------------------------------------------------------------------
# Seed master data
# ---------------------------------------------------------------------
def seed_master_data(conn):
    if conn.scalar(select(func.count()).select_from(t_plan_class)) == 0:
        conn.execute(insert(t_plan_class), [
            {"classification_name": "Prepaid"},
            {"classification_name": "Postpaid"},
            {"classification_name": "Corporate"}
        ])

    if conn.scalar(select(func.count()).select_from(t_plan_cat)) == 0:
        conn.execute(insert(t_plan_cat), [
            {"category_name": "Unlimited"},
            {"category_name": "Data"},
            {"category_name": "Roaming"},
            {"category_name": "Premium"},
        ])

    if conn.scalar(select(func.count()).select_from(t_perks)) == 0:
        conn.execute(insert(t_perks), [
            {"perk_name": "Netflix", "perk_type": "OTT"},
            {"perk_name": "Spotify", "perk_type": "Music"},
            {"perk_name": "Hotstar", "perk_type": "OTT"},
            {"perk_name": "Cloud Backup", "perk_type": "Utility"},
        ])

    if conn.scalar(select(func.count()).select_from(t_plans)) == 0:
        classes = [r[0] for r in conn.execute(select(t_plan_class.c.classification_id))]
        cats = [r[0] for r in conn.execute(select(t_plan_cat.c.category_id))]
        plans = []
        for _ in range(10):
            plans.append({
                "classification_id": random.choice(classes),
                "category_id": random.choice(cats),
                "plan_code": f"PLAN-{uuidv4()[:8]}",
                "plan_name": faker.word().title() + " Plan",
                "price": round(random.uniform(99, 1999), 2),
                "validity_days": random.choice([28, 30, 90]),
                "is_family_plan": random.choice([False, False, True]),
            })
        conn.execute(insert(t_plans), plans)
    print("Master data seeded.")


# ---------------------------------------------------------------------
# Generate Users
# ---------------------------------------------------------------------
def generate_users(conn):
    users = []
    for _ in range(NUM_USERS):
        uid = uuidv4()
        is_active = random.random() < ACTIVE_RATIO
        deleted_at = None if is_active else faker.date_between(START_DATE, TODAY)
        users.append({
            "user_id": uid,
            "name": faker.name(),
            "phone_number": faker.msisdn(),
            "email": faker.email(),
            "user_type": random.choice(["Individual", "CorporateEmployee"]),
            "is_active": is_active,
            "deleted_at": deleted_at,
        })
    bulk_insert(conn, t_users, users)
    print(f"Inserted {len(users)} users.")


# ---------------------------------------------------------------------
# Generate Subscriptions, Invoices, Payments, Usage, RFM
# ---------------------------------------------------------------------
def generate_activity(conn):
    """Generate subscriptions, invoices, payments, usage, and RFM per user."""
    users = conn.execute(select(t_users.c.user_id, t_users.c.is_active)).fetchall()
    plans = conn.execute(select(t_plans.c.plan_id, t_plans.c.price)).fetchall()

    rfm_current, rfm_history = [], []
    subs_insert = []

    # -----------------------------------------------------
    # Create subscriptions for each user
    # -----------------------------------------------------
    for user_id, is_active in tqdm(users, desc="Creating subscriptions"):
        plan_id, price = random.choice(plans)
        start_date = random_date(START_DATE, TODAY - dt.timedelta(days=60))

        if is_active:
            end_date = None
            status = "Active"
        else:
            end_date = start_date + dt.timedelta(days=random.randint(60, 730))
            end_date = min(end_date, TODAY)
            status = random.choice(["Terminated", "Suspended"])

        subs_insert.append({
            "subscription_uuid": uuidv4(),
            "user_id": user_id,
            "plan_id": plan_id,
            "start_date": start_date,
            "end_date": end_date,
            "status": status,
            "auto_renew": True,
        })

    bulk_insert(conn, t_subscriptions, subs_insert)
    print(f"Inserted {len(subs_insert)} subscriptions.")

    # Fetch all subscription mappings
    sub_map = {
        r.user_id: r.subscription_id
        for r in conn.execute(
            select(t_subscriptions.c.subscription_id, t_subscriptions.c.user_id)
        )
    }

    # -----------------------------------------------------
    # Generate invoices, payments, usage, and RFM per user
    # -----------------------------------------------------
    for user_id, is_active in tqdm(users, desc="Generating billing & usage"):
        subscription_id = sub_map[user_id]

        sub_row = conn.execute(
            select(t_subscriptions.c.start_date, t_subscriptions.c.end_date)
            .where(t_subscriptions.c.subscription_id == subscription_id)
        ).first()

        start = sub_row.start_date.date() if isinstance(sub_row.start_date, dt.datetime) else sub_row.start_date
        end = sub_row.end_date.date() if sub_row.end_date and isinstance(sub_row.end_date, dt.datetime) else sub_row.end_date
        if end is None:
            end = TODAY

        plan_id, price = random.choice(plans)
        invoices, payments, usage = [], [], []
        rfm_hist_map = {}

        months = (end.year - start.year) * 12 + (end.month - start.month) + 1

        for i in range(months):
            month_start = start + relativedelta(months=+i)
            if month_start > end or month_start > TODAY:
                break

            month_end = month_start + relativedelta(months=+1) - dt.timedelta(days=1)
            if month_end > end:
                month_end = end
            if month_end > TODAY:
                month_end = TODAY

            invoice_status = random.choices(
                ["Paid", "Overdue", "Cancelled"],
                weights=[0.8, 0.15, 0.05],
                k=1
            )[0]

            subtotal = Decimal(price)
            tax = round(subtotal * Decimal("0.18"), 2)
            total = subtotal + tax

            # -----------------------
            # Invoice record
            # -----------------------
            invoices.append({
                "invoice_uuid": uuidv4(),
                "billing_cycle_id": None,
                "subscription_id": subscription_id,
                "user_id": user_id,
                "issued_at": month_start,
                "due_date": month_end,
                "subtotal": subtotal,
                "tax": tax,
                "total_amount": total,
                "status": invoice_status,
            })

            # -----------------------
            # Payment record (if paid)
            # -----------------------
            if invoice_status == "Paid":
                payments.append({
                    "payment_uuid": uuidv4(),
                    "invoice_id": None,  # optional: can link after invoices are committed
                    "subscription_id": subscription_id,
                    "user_id": user_id,
                    "amount": total,
                    "status": "Success",
                    "created_at": random_date(month_start, month_end),
                })

            # -----------------------
            # Usage records (daily)
            # -----------------------
            for d in range((month_end - month_start).days + 1):
                usage_date = month_start + dt.timedelta(days=d)
                if usage_date < start or usage_date > end or usage_date > TODAY:
                    continue
                usage.append({
                    "subscription_id": subscription_id,
                    "user_id": user_id,
                    "usage_date": usage_date,
                    "data_used_mb": round(abs(np.random.normal(500, 200)), 2),
                    "voice_seconds_used": max(0, int(np.random.normal(600, 200))),
                    "sms_used": random.randint(0, 20),
                })

            # -----------------------
            # RFM history record
            # -----------------------
            period_key = (user_id, dt.date(month_start.year, month_start.month, 1))
            r, f, m = random.randint(1, 5), random.randint(1, 5), random.randint(1, 5)

            if period_key in rfm_hist_map:
                prev = rfm_hist_map[period_key]
                rfm_hist_map[period_key] = {
                    "user_id": user_id,
                    "subscription_id": subscription_id,
                    "period_month": period_key[1],
                    "r_score": (prev["r_score"] + r) // 2,
                    "f_score": (prev["f_score"] + f) // 2,
                    "m_score": (prev["m_score"] + m) // 2,
                    "rfm_score": (prev["rfm_score"] + (100 * r + 10 * f + m)) // 2,
                    "churn_probability": round((prev["churn_probability"] + random.random()) / 2, 4),
                }
            else:
                rfm_hist_map[period_key] = {
                    "user_id": user_id,
                    "subscription_id": subscription_id,
                    "period_month": period_key[1],
                    "r_score": r,
                    "f_score": f,
                    "m_score": m,
                    "rfm_score": 100 * r + 10 * f + m,
                    "churn_probability": round(random.random(), 4),
                }

        # -----------------------
        # Bulk inserts per user
        # -----------------------
        bulk_insert(conn, t_invoices, invoices)
        bulk_insert(conn, t_payments, payments)
        bulk_insert(conn, t_usage, usage)

        # RFM history
        hist = list(rfm_hist_map.values())
        bulk_insert(conn, t_rfm_hist, hist)

        # -----------------------
        # RFM current summary (latest month)
        # -----------------------
        if hist:
            last = hist[-1]
            rfm_current.append({
                "user_id": user_id,
                "subscription_id": subscription_id, 
                "period_start": last["period_month"],
                "period_end": TODAY,
                "recency_days": random.randint(0, 365),
                "frequency": random.randint(1, 12),
                "monetary": Decimal(random.uniform(100, 5000)).quantize(Decimal("0.01")),
                "r_score": last["r_score"],
                "f_score": last["f_score"],
                "m_score": last["m_score"],
                "rfm_score": last["rfm_score"],
                "churn_probability": last["churn_probability"],
            })

    bulk_insert(conn, t_rfm, rfm_current)
    print(f"Generated invoices, payments, usage, and RFM for {len(rfm_current)} subscriptions.")


# ---------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------
def main():
    with engine.begin() as conn:
        print("Seeding master data...")
        seed_master_data(conn)
        print("Generating users...")
        generate_users(conn)
        print("Generating all related data...")
        generate_activity(conn)
    print("Data generation completed successfully and temporally aligned.")


if __name__ == "__main__":
    main()
