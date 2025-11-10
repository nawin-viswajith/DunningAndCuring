#!/usr/bin/env python3
"""
monitor_processes.py
------------------------------------------------------------
Lightweight cron-safe process monitor for production.
Collects CPU, memory, and uptime stats for key Python scripts
and logs them into MySQL `process_metrics` table.
------------------------------------------------------------
"""

import os
import psutil
import datetime as dt
import pymysql
from dotenv import load_dotenv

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

MONITORED_PROCESSES = [
    "simulate_notifications.py",
    "generate_personalized_offers.py",
    "generate_analytics_summary_extended.py",
    "generate_analytics_dashboard.py",
    "verify_system_health.py"
]

timestamp = dt.datetime.now(dt.timezone.utc)
print(f"{timestamp.isoformat()} - 🚀 Monitoring active processes...")

# -------------------------------------------------------------------
# 2️⃣ Database connection
# -------------------------------------------------------------------
def db_connect():
    return pymysql.connect(**DB_CONFIG)

# -------------------------------------------------------------------
# 3️⃣ Process scanning
# -------------------------------------------------------------------
def collect_metrics():
    data = []
    for proc in psutil.process_iter(["pid", "name", "cmdline", "cpu_percent", "memory_percent", "create_time"]):
        try:
            cmdline = " ".join(proc.info["cmdline"]) if proc.info["cmdline"] else ""
            for target in MONITORED_PROCESSES:
                if target in cmdline:
                    uptime = dt.datetime.now() - dt.datetime.fromtimestamp(proc.info["create_time"])
                    data.append({
                        "process_name": target,
                        "pid": proc.info["pid"],
                        "cpu_usage": proc.info["cpu_percent"],
                        "mem_usage": proc.info["memory_percent"],
                        "uptime_seconds": round(uptime.total_seconds(), 2),
                        "status": "Running"
                    })
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return data

# -------------------------------------------------------------------
# 4️⃣ Write to DB
# -------------------------------------------------------------------
def log_metrics(records):
    if not records:
        print("⚠️ No monitored processes running.")
        return
    conn = db_connect()
    try:
        with conn.cursor() as cur:
            for rec in records:
                cur.execute("""
                    INSERT INTO process_metrics (process_name, pid, cpu_usage, mem_usage, uptime_seconds, status)
                    VALUES (%(process_name)s, %(pid)s, %(cpu_usage)s, %(mem_usage)s, %(uptime_seconds)s, %(status)s)
                """, rec)
        conn.commit()
        print(f"✅ Logged {len(records)} process records to DB.")
    except Exception as e:
        print(f"❌ Error logging metrics: {e}")
    finally:
        conn.close()

# -------------------------------------------------------------------
# 5️⃣ Main
# -------------------------------------------------------------------
def main():
    metrics = collect_metrics()
    log_metrics(metrics)
    print("🏁 Monitoring cycle complete.")

if __name__ == "__main__":
    main()
