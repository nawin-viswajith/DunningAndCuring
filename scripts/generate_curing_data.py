import os
import datetime as dt
from sqlalchemy import create_engine, MetaData, Table, select, update, insert, text
from dotenv import load_dotenv
from tqdm import tqdm

load_dotenv()

MYSQL_USER = os.getenv("MYSQL_USER")
MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD")
MYSQL_HOST = os.getenv("MYSQL_HOST", "localhost")
MYSQL_PORT = os.getenv("MYSQL_PORT", "3306")
MYSQL_DB = os.getenv("MYSQL_DB", "dunning_prod")

MYSQL_URL = f"mysql+pymysql://{MYSQL_USER}:{MYSQL_PASSWORD}@{MYSQL_HOST}:{MYSQL_PORT}/{MYSQL_DB}"
engine = create_engine(MYSQL_URL, pool_pre_ping=True)
metadata = MetaData()
metadata.reflect(bind=engine)

# Required tables
t_invoices = metadata.tables.get("invoices")
t_dunning = metadata.tables.get("dunning_events")
t_rfm = metadata.tables.get("customer_rfm")
t_curing = metadata.tables.get("curing_events")
t_log = metadata.tables.get("curing_run_log")

if any(x is None for x in [t_invoices, t_dunning, t_rfm, t_curing, t_log]):
    raise SystemExit("Missing required tables — please check schema.")

CHURN_ADJUSTMENT = {
    "Email": 0.90,
    "SMS": 0.80,
    "Suspend": 0.70,
    "Escalate": 0.60,
    "BlockService": 0.65
}

def main():
    with engine.begin() as conn:
        print("\n Starting curing run with audit logging...")

        # Start run log entry
        run_start = dt.datetime.utcnow()
        result = conn.execute(
            insert(t_log).values(started_at=run_start, status='Running')
        )
        run_id = result.inserted_primary_key[0]

        try:
            # Identify recovered invoices
            query = text('''
                SELECT i.invoice_id, i.user_id, i.status, i.due_date, d.action_taken, r.churn_probability
                FROM invoices i
                JOIN dunning_events d ON d.invoice_id = i.invoice_id
                JOIN customer_rfm r ON r.user_id = i.user_id
                WHERE i.status = 'Paid'
                AND d.outcome = 'Pending'
                AND d.action_taken IN ('Email', 'SMS', 'Suspend', 'Escalate', 'BlockService')
            ''')

            rows = conn.execute(query).fetchall()

            if not rows:
                conn.execute(
                    update(t_log)
                    .where(t_log.c.run_id == run_id)
                    .values(ended_at=dt.datetime.utcnow(), status='Completed', notes='No recoveries detected')
                )
                print("No recoveries detected — curing run skipped.")
                return

            cured_events = []
            updated_users = []

            for row in tqdm(rows, desc="Processing recovered invoices"):
                old_churn = row.churn_probability or 0.5
                factor = CHURN_ADJUSTMENT.get(row.action_taken, 0.85)
                new_churn = round(float(old_churn) * factor, 4)

                cured_events.append({
                    "user_id": row.user_id,
                    "invoice_id": row.invoice_id,
                    "recovered_at": dt.datetime.utcnow(),
                    "previous_stage": row.action_taken,
                    "recovery_method": row.action_taken,
                    "churn_prob_before": old_churn,
                    "churn_prob_after": new_churn,
                })

                updated_users.append({
                    "user_id": row.user_id,
                    "churn_probability": new_churn,
                })

            # Insert curing events
            conn.execute(insert(t_curing), cured_events)

            # Update churn probabilities
            for upd in updated_users:
                conn.execute(
                    update(t_rfm)
                    .where(t_rfm.c.user_id == upd["user_id"])
                    .values(churn_probability=upd["churn_probability"])
                )

            # Mark dunning events as Recovered
            conn.execute(
                update(t_dunning)
                .where(t_dunning.c.invoice_id.in_([r.invoice_id for r in rows]))
                .values(outcome='Recovered')
            )

            conn.execute(
                update(t_log)
                .where(t_log.c.run_id == run_id)
                .values(
                    ended_at=dt.datetime.utcnow(),
                    total_recoveries=len(rows),
                    churn_adjusted=len(updated_users),
                    status='Completed',
                    notes='Curing run successful'
                )
            )

            print(f"\n Curing run complete — detected {len(rows)} recoveries, adjusted {len(updated_users)} churn probabilities.")

        except Exception as e:
            conn.execute(
                update(t_log)
                .where(t_log.c.run_id == run_id)
                .values(
                    ended_at=dt.datetime.utcnow(),
                    status='Failed',
                    notes=str(e)
                )
            )
            raise


if __name__ == "__main__":
    main()
