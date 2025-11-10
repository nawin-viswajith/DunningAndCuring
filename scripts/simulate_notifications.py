#!/usr/bin/env python3
"""
simulate_notifications.py

Generate simulated notification payloads for overdue invoices and upsert them
into `notification_log` in "upsert" mode (unique per user_id+event_type).
Sanitizes payloads to ensure valid JSON is written to the DB.
"""

import os
import json
import math
import datetime as dt
from decimal import Decimal
from itertools import islice

import numpy as np
import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from tqdm import tqdm

load_dotenv()

MYSQL_URL = (
    f"mysql+pymysql://{os.getenv('MYSQL_USER')}:{os.getenv('MYSQL_PASSWORD')}"
    f"@{os.getenv('MYSQL_HOST', 'localhost')}:{os.getenv('MYSQL_PORT', 3306)}/{os.getenv('MYSQL_DB')}"
)

engine = create_engine(MYSQL_URL, pool_pre_ping=True)

# Simple templates (you already have MESSAGE_TEMPLATES in project; keep here minimal)
MESSAGE_TEMPLATES = {
    "dunning_stage_1": {
        "subject": "Gentle Reminder: Invoice #{invoice_id} is due soon",
        "body": "Hello {name}, your invoice #{invoice_id} is due in {due_days} days."
    },
    "dunning_stage_2": {
        "subject": "Important: Your payment is overdue by {due_days} days",
        "body": "Hi {name}, please pay your overdue invoice #{invoice_id} to avoid suspension."
    },
    "curing_thank_you": {
        "subject": "Thank You for Your Payment",
        "body": "Dear {name}, we appreciate your prompt payment. Service restored."
    },
    "churn_high_risk": {
        "subject": "We Miss You!",
        "body": "Hey {name}, we’ve noticed decreased activity. Reactivate for a special offer."
    }
}


def sanitize_for_json(value):
    """Recursively convert values to JSON-serializable Python types.

    - numpy ints/floats -> python int/float
    - Decimal -> float
    - pandas NaN / numpy.nan / math.nan -> None
    - datetime/date/time -> ISO string
    - bytes -> decode to str (utf-8)
    """
    # primitives
    if value is None:
        return None

    # numpy / pandas numbers
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        # catch NaN
        if math.isnan(value):
            return None
        return float(value)
    if isinstance(value, (np.bool_, bool)):
        return bool(value)
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (bytes, bytearray)):
        try:
            return value.decode("utf-8")
        except Exception:
            return str(value)

    # pandas / numpy NaN/NaT check
    if (isinstance(value, float) and math.isnan(value)) or pd.isna(value):
        return None

    # datetime-like
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        # make timezone-naive ISO if tz-aware, else normal ISO
        try:
            return value.isoformat()
        except Exception:
            return str(value)

    # mappings / iterables
    if isinstance(value, dict):
        return {str(k): sanitize_for_json(v) for k, v in value.items()}

    if isinstance(value, (list, tuple, set, np.ndarray)):
        return [sanitize_for_json(v) for v in list(value)]

    # fallback - strings / numbers
    if isinstance(value, (str, int)):
        return value

    # anything else - try to convert
    try:
        return str(value)
    except Exception:
        return None


def batch_iterable(iterator, size):
    it = iter(iterator)
    while True:
        batch = list(islice(it, size))
        if not batch:
            return
        yield batch


def build_message_template(event_type, context):
    tpl = MESSAGE_TEMPLATES.get(event_type)
    if not tpl:
        # generic fallback
        return {
            "subject": f"Notification: {event_type}",
            "body": f"Hello {context.get('name','customer')}, please check your account (invoice {context.get('invoice_id')})."
        }
    return {
        "subject": tpl["subject"].format(**context),
        "body": tpl["body"].format(**context)
    }


def main():
    print(f"\n🚀 Starting notification simulation run at {dt.datetime.now(dt.timezone.utc).isoformat()}")
    with engine.connect() as conn:
        # 1) Pull overdue invoices + user + client + poc where applicable
        #    We only need the fields required for message generation.
        q = text("""
            SELECT
                inv.invoice_id,
                inv.subscription_id,
                inv.user_id,
                inv.due_date,
                inv.total_amount,
                inv.status AS invoice_status,
                u.name AS user_name,
                u.phone_number,
                u.email,
                u.client_id,
                c.client_name,
                c.contact_email AS client_contact_email,
                c.contact_phone AS client_contact_phone
            FROM invoices inv
            JOIN users u ON u.user_id = inv.user_id
            LEFT JOIN clients c ON c.client_id = u.client_id
            WHERE inv.status = 'Overdue'
            ORDER BY inv.invoice_id
        """)
        df = pd.read_sql(q, conn)
        if df.empty:
            print("No overdue invoices found. Exiting.")
            return

        # Ensure due_date is datetime (convert to naive UTC if tz-aware)
        df['due_date'] = pd.to_datetime(df['due_date'], errors='coerce')
        try:
            df['due_date'] = df['due_date'].dt.tz_localize(None)
        except (TypeError, AttributeError):
            # already naive or pandas version without copy arg
            pass

        # 2) Generate message rows
        messages = []
        for _, row in df.iterrows():
            # pick dunning stage by days overdue (simple heuristic)
            days_overdue = (dt.datetime.now() - row['due_date']).days
            if days_overdue <= 7:
                event_type = "dunning_stage_1"
            else:
                event_type = "dunning_stage_2"

            segment = "corporate" if pd.notna(row.get('client_id')) else "individual"

            context = {
                "invoice_id": int(row['invoice_id']),
                "subscription_id": int(row['subscription_id']) if pd.notna(row['subscription_id']) else None,
                "name": row.get('user_name') or "",
                "due_days": max(0, days_overdue),
                "total_amount": float(row['total_amount']) if pd.notna(row['total_amount']) else None,
                "client_name": row.get('client_name'),
                "segment": segment
            }

            template = build_message_template(event_type, context)

            payload = {
                "user_id": row['user_id'],
                "invoice_id": int(row['invoice_id']),
                "subscription_id": int(row['subscription_id']) if pd.notna(row['subscription_id']) else None,
                "client_id": row.get('client_id'),
                "client_name": row.get('client_name'),
                "segment": segment,
                "template": template,
                "context": context,
                "generated_at": dt.datetime.now(dt.timezone.utc).isoformat()
            }

            # For corporate accounts, attach POC contact columns (if present)
            # Assume account_pocs table exists and has mapping; try to fetch lightly
            if pd.notna(row.get('client_id')):
                # Try fetch POC (single query per message is expensive; you can optimize later)
                poc_q = text("""
                    SELECT poc_name, poc_email, poc_phone
                    FROM account_pocs
                    WHERE client_id = :client_id
                    LIMIT 1
                """)
                poc = conn.execute(poc_q, {"client_id": row.get('client_id')}).fetchone()
                if poc:
                    payload['poc_name'] = poc.poc_name
                    payload['poc_email'] = poc.poc_email
                    payload['poc_phone'] = poc.poc_phone
                else:
                    payload['poc_name'] = None
                    payload['poc_email'] = None
                    payload['poc_phone'] = None
            else:
                payload['poc_name'] = None
                payload['poc_email'] = None
                payload['poc_phone'] = None

            messages.append({
                "user_id": row['user_id'],
                "client_id": row.get('client_id'),
                "poc_name": payload.get('poc_name'),
                "poc_email": payload.get('poc_email'),
                "channel": "email",
                "event_type": event_type,
                "message_template": event_type,
                "message_payload": payload,
                "sent_status": "Simulated",
                "segment": segment
            })

        print(f"Generating notifications: {len(messages)} messages")

        # 3) Upsert messages into DB (sanitizing payload -> valid JSON)
        print("\n📝 Logging notifications to DB (upsert mode)...")
        insert_sql = text("""
            INSERT INTO notification_log (
                user_id, client_id, poc_name, poc_email, channel, event_type,
                message_template, message_payload, sent_status, created_at, segment
            ) VALUES (
                :user_id, :client_id, :poc_name, :poc_email, :channel, :event_type,
                :message_template, :message_payload, :sent_status, NOW(), :segment
            )
            ON DUPLICATE KEY UPDATE
                message_payload = VALUES(message_payload),
                message_template = VALUES(message_template),
                poc_name = VALUES(poc_name),
                poc_email = VALUES(poc_email),
                sent_status = VALUES(sent_status),
                created_at = NOW()
        """)

        # Use batching to avoid giant single transaction
        batch_size = 1000
        total_inserted = 0
        with engine.begin() as conn_tx:
            for batch in batch_iterable(messages, batch_size):
                params = []
                for m in batch:
                    # sanitize payload recursively and dump JSON
                    sanitized = sanitize_for_json(m["message_payload"])
                    try:
                        json_text = json.dumps(sanitized, ensure_ascii=False)
                    except (TypeError, ValueError):
                        # double-safety fallback: stringify everything and store as JSON string
                        json_text = json.dumps(sanitize_for_json(json.loads(json.dumps(sanitized, default=str))), ensure_ascii=False)

                    params.append({
                        "user_id": m["user_id"],
                        "client_id": m["client_id"],
                        "poc_name": m["poc_name"],
                        "poc_email": m["poc_email"],
                        "channel": m["channel"],
                        "event_type": m["event_type"],
                        "message_template": m["message_template"],
                        "message_payload": json_text,
                        "sent_status": m["sent_status"],
                        "segment": m["segment"]
                    })

                # execute many - SQLAlchemy will bind parameters safely
                try:
                    conn_tx.execute(insert_sql, params)
                    total_inserted += len(params)
                except Exception as exc:
                    # don't abort entire run on single batch; log and re-raise if you want stricter behavior
                    print("ERROR while inserting batch:", exc)
                    # optional: you could attempt per-row retry here

        print(f"\n✅ Notification simulation complete — {total_inserted} messages upserted (or updated).")

        # 4) Optionally export a single transient JSON to outputs for inspection (not storing multiple files)
        sample_out = os.path.join(os.getcwd(), "outputs", "notifications_sample.json")
        os.makedirs(os.path.dirname(sample_out), exist_ok=True)
        with open(sample_out, "w", encoding="utf-8") as fh:
            # write last 200 messages for review (sanitized)
            sample = [sanitize_for_json(m["message_payload"]) for m in messages[-200:]]
            json.dump(sample, fh, indent=2, ensure_ascii=False)
        print(f"📁 Sample exported to: {sample_out}")


if __name__ == "__main__":
    main()
