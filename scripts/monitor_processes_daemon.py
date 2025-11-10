#!/usr/bin/env python3
"""
monitor_processes_daemon.py
------------------------------------------------------------
Continuous monitoring daemon with:
✅ Live process monitoring
✅ Automatic alerts on high CPU/memory/idle state
✅ Auto cleanup for old metrics (default 7 days)
------------------------------------------------------------
"""

import os
import time
import psutil
import datetime as dt
import pymysql
import smtplib
from email.mime.text import MIMEText
from dotenv import load_dotenv
from urllib import request, parse

# -------------------------------------------------------------------
# 1️⃣ Setup
# -------------------------------------------------------------------
load_dotenv()

DB_CONFIG = {
    "host": os.getenv("MYSQL_HOST"),
    "user": os.getenv("MYSQL_USER"),
    "password": os.getenv("MYSQL_PASSWORD"),
    "database": os.getenv("MYSQL_DB"),
    "cursorclass": pymysql.cursors.DictCursor,
}

ALERT_EMAIL = os.getenv("ALERT_EMAIL", "admin@example.com")
SMTP_HOST = os.getenv("SMTP_HOST", "localhost")
SMTP_PORT = int(os.getenv("SMTP_PORT", 25))
TEAMS_WEBHOOK = os.getenv("TEAMS_WEBHOOK", "")

MONITORED_PROCESSES = [
    "simulate_notifications.py",
    "generate_personalized_offers.py",
    "generate_analytics_summary_extended.py",
    "generate_analytics_dashboard.py",
    "verify_system_health.py"
]

INTERVAL = 30  # seconds
CPU_THRESHOLD = 90.0
MEM_THRESHOLD = 80.0
RETENTION_DAYS = 7

# -------------------------------------------------------------------
# 2️⃣ Utilities
# -------------------------------------------------------------------
def log(msg):
    print(f"{dt.datetime.now(dt.timezone.utc).isoformat()} - {msg}")

def db_connect():
    return pymysql.connect(**DB_CONFIG)

def send_email_alert(subject, body):
    try:
        msg = MIMEText(body)
        msg["Subject"] = subject
        msg["From"] = "monitor@system.local"
        msg["To"] = ALERT_EMAIL
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            server.sendmail(msg["From"], [ALERT_EMAIL], msg.as_string())
        log(f"📧 Email alert sent: {subject}")
    except Exception as e:
        log(f"❌ Failed to send email alert: {e}")

def send_teams_alert(message):
    if not TEAMS_WEBHOOK:
        return
    try:
        data = {"text": f"🚨 {message}"}
        req = request.Request(
            TEAMS_WEBHOOK,
            data=parse.urlencode(data).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        request.urlopen(req)
        log("💬 Teams alert sent.")
    except Exception as e:
        log(f"❌ Teams alert failed: {e}")

# -------------------------------------------------------------------
# 3️⃣ Collect process metrics
# -------------------------------------------------------------------
def collect_metrics():
    data = []
    for proc in psutil.process_iter(["pid", "name", "cmdline", "cpu_percent", "memory_percent", "create_time"]):
        try:
            cmdline = " ".join(proc.info["cmdline"]) if proc.info["cmdline"] else ""
            for target in MONITORED_PROCESSES:
                if target in cmdline:
                    uptime = dt.datetime.now() - dt.datetime.fromtimestamp(proc.info["create_time"])
                    record = {
                        "process_name": target,
                        "pid": proc.info["pid"],
                        "cpu_usage": proc.info["cpu_percent"],
                        "mem_usage": proc.info["memory_percent"],
                        "uptime_seconds": round(uptime.total_seconds(), 2),
                        "status": "Running"
                    }

                    # Alert logic
                    if record["cpu_usage"] > CPU_THRESHOLD:
                        msg = f"{target} (PID {record['pid']}) is using high CPU: {record['cpu_usage']:.1f}%"
                        send_email_alert("⚠️ High CPU Usage", msg)
                        send_teams_alert(msg)

                    if record["mem_usage"] > MEM_THRESHOLD:
                        msg = f"{target} (PID {record['pid']}) is using high memory: {record['mem_usage']:.1f}%"
                        send_email_alert("⚠️ High Memory Usage", msg)
                        send_teams_alert(msg)

                    data.append(record)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return data

# -------------------------------------------------------------------
# 4️⃣ Log to DB + cleanup
# -------------------------------------------------------------------
def log_metrics(records):
    conn = db_connect()
    try:
        with conn.cursor() as cur:
            if not records:
                for proc in MONITORED_PROCESSES:
                    cur.execute("""
                        INSERT INTO process_metrics (process_name, status)
                        VALUES (%s, %s)
                    """, (proc, "Idle"))
                log("⚠️ No monitored processes running (logged as Idle).")
            else:
                for rec in records:
                    cur.execute("""
                        INSERT INTO process_metrics (process_name, pid, cpu_usage, mem_usage, uptime_seconds, status)
                        VALUES (%(process_name)s, %(pid)s, %(cpu_usage)s, %(mem_usage)s, %(uptime_seconds)s, %(status)s)
                    """, rec)
                log(f"✅ Logged {len(records)} process records.")
        conn.commit()

        # Cleanup old logs
        with conn.cursor() as cur:
            cur.execute(f"""
                DELETE FROM process_metrics
                WHERE last_updated < NOW() - INTERVAL {RETENTION_DAYS} DAY
            """)
        conn.commit()
        log(f"🧹 Auto-cleanup complete (>{RETENTION_DAYS} days old removed).")

    except Exception as e:
        log(f"❌ DB Logging Error: {e}")
    finally:
        conn.close()

# -------------------------------------------------------------------
# 5️⃣ Main Daemon Loop
# -------------------------------------------------------------------
def main():
    log("🚀 Starting continuous monitoring daemon...")
    log(f"⏱️ Interval: {INTERVAL}s | Retention: {RETENTION_DAYS} days")
    try:
        while True:
            metrics = collect_metrics()
            log_metrics(metrics)
            if metrics:
                for m in metrics:
                    log(f"📊 {m['process_name']} [PID {m['pid']}] | CPU={m['cpu_usage']:.1f}% | MEM={m['mem_usage']:.1f}% | Uptime={m['uptime_seconds']}s")
            else:
                log("💤 All monitored processes idle.")
            time.sleep(INTERVAL)
    except KeyboardInterrupt:
        log("🛑 Monitoring stopped manually.")
    except Exception as e:
        log(f"❌ Fatal Error: {e}")
    finally:
        log("🔚 Monitoring service exited.")

# -------------------------------------------------------------------
if __name__ == "__main__":
    main()
