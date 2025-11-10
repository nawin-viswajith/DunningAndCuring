#!/usr/bin/env python3
"""
send_notifications.py

Fetch simulated notifications from DB, send via SMTP or Teams webhook,
and update sent_status accordingly.
"""

import os
import smtplib
import json
import datetime as dt
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import requests
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from tqdm import tqdm

load_dotenv()

# ----------------------------------------------------------------
# ENV CONFIG
# ----------------------------------------------------------------
MYSQL_URL = (
    f"mysql+pymysql://{os.getenv('MYSQL_USER')}:{os.getenv('MYSQL_PASSWORD')}"
    f"@{os.getenv('MYSQL_HOST', 'localhost')}:{os.getenv('MYSQL_PORT', 3306)}/{os.getenv('MYSQL_DB')}"
)

SMTP_HOST = os.getenv("SMTP_HOST")
SMTP_PORT = int(os.getenv("SMTP_PORT", 587))
SMTP_USER = os.getenv("SMTP_USER")
SMTP_PASS = os.getenv("SMTP_PASS")
SMTP_USE_TLS = os.getenv("SMTP_USE_TLS", "1") == "1"
EMAIL_FROM = os.getenv("EMAIL_FROM")
TEAMS_WEBHOOK = os.getenv("TEAMS_WEBHOOK")

engine = create_engine(MYSQL_URL, pool_pre_ping=True)

# ----------------------------------------------------------------
# HELPER FUNCTIONS
# ----------------------------------------------------------------

def send_email(to_address, subject, body):
    """Send an email using SMTP."""
    try:
        msg = MIMEMultipart()
        msg["From"] = EMAIL_FROM
        msg["To"] = to_address
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain"))

        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            if SMTP_USE_TLS:
                server.starttls()
            server.login(SMTP_USER, SMTP_PASS)
            server.sendmail(EMAIL_FROM, [to_address], msg.as_string())
        return True, None
    except Exception as e:
        return False, str(e)


def send_teams_message(payload):
    """Send a message to a Teams webhook channel."""
    try:
        if not TEAMS_WEBHOOK:
            return False, "No Teams webhook configured."
        resp = requests.post(TEAMS_WEBHOOK, json=payload, timeout=10)
        if resp.status_code == 200:
            return True, None
        return False, f"HTTP {resp.status_code}: {resp.text[:100]}"
    except Exception as e:
        return False, str(e)


# ----------------------------------------------------------------
# MAIN LOGIC
# ----------------------------------------------------------------

def main():
    print(f"\n🚀 Starting notification sender at {dt.datetime.now(dt.timezone.utc).isoformat()}")

    with engine.begin() as conn:
        rows = conn.execute(text("""
            SELECT notification_id, user_id, client_id, event_type, message_payload, segment,
                   poc_email, poc_name, channel
            FROM notification_log
            WHERE sent_status IN ('Simulated', 'Queued')
            ORDER BY created_at DESC
            LIMIT 500;
        """)).fetchall()

    if not rows:
        print("✅ No pending notifications to send.")
        return

    print(f"Found {len(rows)} pending notifications to send...")

    sent_count = 0
    failed_count = 0

    for row in tqdm(rows):
        try:
            payload = json.loads(row.message_payload)
            subject = payload.get("template", {}).get("subject", f"Notification: {row.event_type}")
            body = payload.get("template", {}).get("body", "")
            to_email = row.poc_email or payload.get("context", {}).get("email")

            # fallback: if no recipient, skip
            if not to_email:
                print(f"⚠️ Skipping notification {row.notification_id} — no recipient email found.")
                continue

            # simulate both channels
            if row.channel == "email":
                success, err = send_email(to_email, subject, body)
            else:
                # Teams webhook mode
                teams_payload = {
                    "title": subject,
                    "text": body,
                    "sections": [{
                        "facts": [
                            {"name": "User", "value": payload.get("context", {}).get("name")},
                            {"name": "Invoice", "value": payload.get("context", {}).get("invoice_id")}
                        ],
                        "markdown": True
                    }]
                }
                success, err = send_teams_message(teams_payload)

            # Update DB
            with engine.begin() as conn:
                conn.execute(text("""
                    UPDATE notification_log
                    SET sent_status = :status,
                        sent_at = NOW()
                    WHERE notification_id = :nid
                """), {
                    "status": "Sent" if success else "Failed",
                    "nid": row.notification_id
                })

            if success:
                sent_count += 1
            else:
                failed_count += 1
                print(f"❌ Notification {row.notification_id} failed: {err}")

        except Exception as e:
            failed_count += 1
            print(f"❌ Unexpected error for notification {row.notification_id}: {e}")

    print(f"\n✅ Send complete: {sent_count} sent, {failed_count} failed.\n🏁 Done.")


if __name__ == "__main__":
    main()
