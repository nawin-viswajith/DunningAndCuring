"""
scheduler_service.py
Runs the daily workflow on a schedule, sends email/Teams notifications on failure.
Configurable via environment variables.

Install requirements:
    pip install apscheduler python-dotenv

Run:
    py scripts/scheduler_service.py
"""

import os
import subprocess
import json
import smtplib
import ssl
import urllib.request
from email.message import EmailMessage
from apscheduler.schedulers.blocking import BlockingScheduler
from dotenv import load_dotenv
import datetime as dt

load_dotenv()

# ---------- LOCATION / COMMAND ----------
# Modify these if your venv or script path differ
PYTHON_EXEC = os.getenv("PYTHON_EXEC", os.path.join("venv", "Scripts", "python.exe"))
WORKING_DIR = os.getenv("WORKING_DIR", os.getcwd())  # directory to run from
WORKFLOW_SCRIPT = os.getenv("WORKFLOW_SCRIPT", os.path.join("scripts", "run_daily_workflow.py"))

# ---------- SCHEDULER ----------
# Use cron-style schedule environment variables (default: daily at 02:00 UTC)
SCHEDULE_HOUR = int(os.getenv("SCHEDULE_HOUR", "2"))
SCHEDULE_MINUTE = int(os.getenv("SCHEDULE_MINUTE", "0"))
SCHEDULE_TZ = os.getenv("SCHEDULE_TZ", "UTC")  # e.g., "UTC" or "Asia/Kolkata"

# ---------- NOTIFICATION: EMAIL ----------
SMTP_HOST = os.getenv("SMTP_HOST")         # e.g., smtp.gmail.com
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USE_TLS = os.getenv("SMTP_USE_TLS", "1") == "1"
SMTP_USER = os.getenv("SMTP_USER")
SMTP_PASS = os.getenv("SMTP_PASS")
EMAIL_FROM = os.getenv("EMAIL_FROM", SMTP_USER)
EMAIL_TO = os.getenv("EMAIL_TO")           # comma-separated list

# ---------- NOTIFICATION: MICROSOFT TEAMS (Incoming Webhook) ----------
TEAMS_WEBHOOK = os.getenv("TEAMS_WEBHOOK")  # example: https://outlook.office.com/webhook/....

# ---------- LOGGING / RUN OPTIONS ----------
CAPTURE_OUTPUT = os.getenv("CAPTURE_OUTPUT", "1") == "1"
KEEP_STDERR_IN_LOG = os.getenv("KEEP_STDERR_IN_LOG", "1") == "1"

scheduler = BlockingScheduler()

def send_email(subject: str, body: str):
    if not SMTP_HOST or not SMTP_USER or not SMTP_PASS or not EMAIL_TO:
        print("Email settings incomplete — skipping email.")
        return
    recipients = [r.strip() for r in EMAIL_TO.split(",") if r.strip()]
    msg = EmailMessage()
    msg["From"] = EMAIL_FROM
    msg["To"] = ", ".join(recipients)
    msg["Subject"] = subject
    msg.set_content(body)

    context = ssl.create_default_context()
    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=30) as s:
            if SMTP_USE_TLS:
                s.starttls(context=context)
            s.login(SMTP_USER, SMTP_PASS)
            s.send_message(msg)
        print("Notification email sent.")
    except Exception as e:
        print("Failed to send notification email:", e)

def send_teams_message(title: str, text: str):
    if not TEAMS_WEBHOOK:
        print("Teams webhook not configured — skipping Teams notification.")
        return
    payload = {
        "@type": "MessageCard",
        "@context": "http://schema.org/extensions",
        "summary": title,
        "themeColor": "0076D7",
        "title": title,
        "text": text,
        "sections": [
            {
                "activityTitle": f"Run time: {dt.datetime.utcnow().isoformat()} UTC"
            }
        ]
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(TEAMS_WEBHOOK, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            if resp.status not in (200, 201, 202):
                print("Teams webhook responded with status:", resp.status)
            else:
                print("Teams notification sent.")
    except Exception as e:
        print("Failed to send Teams notification:", e)

def notify_failure(run_stdout: str, run_stderr: str, exit_code: int):
    subject = f"[ALERT] Daily workflow FAILED (exit {exit_code})"
    body = (
        f"Daily automation run failed.\n"
        f"Timestamp (UTC): {dt.datetime.utcnow().isoformat()}\n"
        f"Exit code: {exit_code}\n\n"
        f"--- STDOUT ---\n{run_stdout}\n\n"
        f"--- STDERR ---\n{run_stderr}\n"
    )
    # send email and teams
    send_email(subject, body)
    send_teams_message(subject, body)

def run_daily_workflow():
    print(f"[{dt.datetime.now(dt.timezone.utc).isoformat()}] Starting scheduled run...")
    cmd = [PYTHON_EXEC, WORKFLOW_SCRIPT]
    try:
        proc = subprocess.run(cmd, cwd=WORKING_DIR, capture_output=CAPTURE_OUTPUT, text=True, timeout=3600)
        stdout = proc.stdout or ""
        stderr = proc.stderr or ""
        print(stdout)
        if proc.returncode != 0:
            print("Run failed with exit code", proc.returncode)
            if KEEP_STDERR_IN_LOG:
                print(stderr)
            notify_failure(stdout, stderr, proc.returncode)
        else:
            print("Run completed successfully.")
    except Exception as e:
        # unexpected error running the workflow
        print("Exception while running workflow:", e)
        notify_failure("", str(e), -1)

# schedule job: daily at SCHEDULE_HOUR:SCHEDULE_MINUTE in SCHEDULE_TZ
scheduler.add_job(
    run_daily_workflow,
    "cron",
    hour=SCHEDULE_HOUR,
    minute=SCHEDULE_MINUTE,
    timezone=SCHEDULE_TZ
)

if __name__ == "__main__":
    print(f"Scheduler started — will run daily at {SCHEDULE_HOUR:02d}:{SCHEDULE_MINUTE:02d} {SCHEDULE_TZ}.")
    run_daily_workflow()  # optional immediate run on start (comment out if not wanted)
    scheduler.start()
