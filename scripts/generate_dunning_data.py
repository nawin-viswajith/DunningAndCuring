"""
generate_dunning_data_v2_fixed.py
-----------------------------------------
RFM-Aware, Incremental, and Logged Dunning Simulation Engine
- Logs each batch run in dunning_run_log
- Resumable via last_invoice_id
- Correctly maps action → stage_id from dunning_stages
"""

import os
import uuid
import random
import datetime as dt
from sqlalchemy import create_engine, MetaData, Table, select, update, insert, and_, func
from dotenv import load_dotenv
from tqdm import tqdm

# ---------------------------------------------------------------------
# Load environment variables
# ---------------------------------------------------------------------
load_dotenv()

MYSQL_USER = os.getenv("MYSQL_USER")
MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD")
MYSQL_HOST = os.getenv("MYSQL_HOST", "localhost")
MYSQL_PORT = os.getenv("MYSQL_PORT", "3306")
MYSQL_DB = os.getenv("MYSQL_DB", "dunning_prod")
BATCH_SIZE = int(os.getenv("DUNNING_BATCH_SIZE", "200"))

MYSQL_URL = f"mysql+pymysql://{MYSQL_USER}:{MYSQL_PASSWORD}@{MYSQL_HOST}:{MYSQL_PORT}/{MYSQL_DB}"

# ---------------------------------------------------------------------
# Setup database
# ---------------------------------------------------------------------
engine = create_engine(MYSQL_URL, pool_pre_ping=True)
metadata = MetaData()
metadata.reflect(bind=engine)

t_invoices = metadata.tables.get("invoices")
t_users = metadata.tables.get("users")
t_dunning_events = metadata.tables.get("dunning_events")
t_dunning_policies = metadata.tables.get("dunning_policies")
t_dunning_stages = metadata.tables.get("dunning_stages")
t_rfm = metadata.tables.get("customer_rfm")
t_payments = metadata.tables.get("payments")
t_run_log = metadata.tables.get("dunning_run_log")

required = [
    t_invoices, t_users, t_dunning_events, t_dunning_policies,
    t_dunning_stages, t_rfm, t_payments, t_run_log
]
if any(x is None for x in required):
    raise SystemExit("Fatal: one or more required tables not found in schema.")

# ---------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------
def uuidv4():
    return str(uuid.uuid4())


def pick_policy(conn):
    """
    Pick or create a default RFM-aware policy.
    """
    row = conn.execute(select(t_dunning_policies.c.policy_id).limit(1)).first()
    if not row:
        res = conn.execute(insert(t_dunning_policies).values(
            policy_name="Standard_RFM_Aware",
            description="Base policy with 4 stages and RFM adaptation."
        ))
        policy_id = res.inserted_primary_key[0]
        stages = [
            (1, 3, "Email"),
            (2, 7, "SMS"),
            (3, 14, "Suspend"),
            (4, 21, "Escalate")
        ]
        for order, days, action in stages:
            conn.execute(insert(t_dunning_stages).values(
                policy_id=policy_id,
                stage_order=order,
                days_after_due=days,
                action=action
            ))
        print(f"Created default policy {policy_id}")
        return policy_id
    return row.policy_id


# ---------------------------------------------------------------------
# Main processing logic
# ---------------------------------------------------------------------
def process_batch(conn, policy_id, last_invoice_id=None):
    today = dt.date.today()

    # Preload stage mapping (action → stage_id)
    stage_map = {
        r.action.lower(): r.stage_id
        for r in conn.execute(
            select(t_dunning_stages.c.stage_id, t_dunning_stages.c.action)
            .where(t_dunning_stages.c.policy_id == policy_id)
        )
    }

    overdue_q = select(
        t_invoices.c.invoice_id,
        t_invoices.c.user_id,
        t_invoices.c.subscription_id,
        t_invoices.c.due_date,
        t_invoices.c.total_amount,
        t_invoices.c.status
    ).where(
        and_(
            t_invoices.c.status == "Overdue",
            ~t_invoices.c.invoice_id.in_(select(t_dunning_events.c.invoice_id)),
            t_invoices.c.invoice_id > (last_invoice_id or 0)
        )
    ).order_by(t_invoices.c.invoice_id.asc()).limit(BATCH_SIZE)

    overdue = conn.execute(overdue_q).fetchall()
    if not overdue:
        return 0, 0, 0, None

    invoices_processed, recovered, failed = 0, 0, 0
    last_id = None

    for inv in tqdm(overdue, desc="Processing overdue invoices"):
        try:
            last_id = inv.invoice_id
            days_overdue = (today - inv.due_date).days

            # Fetch user RFM
            rfm = conn.execute(
                select(t_rfm.c.churn_probability).where(t_rfm.c.user_id == inv.user_id)
            ).scalar() or 0.5

            # Determine dunning action based on churn probability
            if rfm < 0.25:
                stage = "Email"
            elif rfm < 0.5:
                stage = "SMS"
            elif rfm < 0.75:
                stage = "Suspend"
            else:
                stage = "Escalate"

            stage_id = stage_map.get(stage.lower())
            if not stage_id:
                raise ValueError(f"No stage_id found for {stage} (policy {policy_id})")

            # Record dunning event
            conn.execute(insert(t_dunning_events).values(
                invoice_id=inv.invoice_id,
                policy_id=policy_id,
                stage_id=stage_id,
                action_taken=stage,
                outcome="Pending"
            ))

            # Simulate recovery probability (inverse of churn)
            if random.random() < (1 - rfm):
                conn.execute(update(t_invoices)
                             .where(t_invoices.c.invoice_id == inv.invoice_id)
                             .values(status="Paid"))
                conn.execute(insert(t_payments).values(
                    payment_uuid=uuidv4(),
                    invoice_id=inv.invoice_id,
                    subscription_id=inv.subscription_id,
                    user_id=inv.user_id,
                    amount=inv.total_amount,
                    status="Success"
                ))
                recovered += 1

            invoices_processed += 1
        except Exception as e:
            failed += 1
            print(f" Failed invoice {inv.invoice_id}: {e}")

    return invoices_processed, recovered, failed, last_id


# ---------------------------------------------------------------------
# Main Entry
# ---------------------------------------------------------------------
def main():
    with engine.begin() as conn:
        policy_id = pick_policy(conn)
        print(f"Using dunning policy: {policy_id}")

        # Start new run log
        run = conn.execute(insert(t_run_log).values(
            batch_size=BATCH_SIZE,
            status="Running"
        ))
        run_id = run.inserted_primary_key[0]

        total_proc, total_recov, total_fail = 0, 0, 0
        last_id = None

        while True:
            proc, recov, fail, last_id = process_batch(conn, policy_id, last_id)
            if proc == 0:
                break
            total_proc += proc
            total_recov += recov
            total_fail += fail

        # Finalize run log
        conn.execute(update(t_run_log)
                     .where(t_run_log.c.run_id == run_id)
                     .values(
                         completed_at=dt.datetime.now(),
                         invoices_processed=total_proc,
                         invoices_recovered=total_recov,
                         failed_count=total_fail,
                         last_invoice_id=last_id,
                         status="Completed",
                         notes=f"Completed with {total_proc} processed, {total_recov} recovered, {total_fail} failed."
                     ))

        print(f"\n Run {run_id} complete — processed {total_proc}, recovered {total_recov}, failed {total_fail}.")


if __name__ == "__main__":
    print("Starting logged dunning run...")
    main()
