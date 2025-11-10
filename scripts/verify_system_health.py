"""
verify_system_health.py
Fixed Version: Clean output + robust FK detection + type safety
"""

import os
import sys
import datetime as dt
import pymysql
from contextlib import closing

DB_CONFIG = {
    "host": "localhost",
    "user": "root",
    "password": "root",
    "database": "dunning_prod",
    "cursorclass": pymysql.cursors.DictCursor
}

OUTPUT_DIR = "logs"
os.makedirs(OUTPUT_DIR, exist_ok=True)
LOG_FILE = os.path.join(OUTPUT_DIR, f"system_health_{dt.datetime.now().strftime('%Y%m%d_%H%M%S')}.log")

def log(msg):
    print(msg)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(f"{dt.datetime.now().isoformat()} - {msg}\n")

def db_connect():
    try:
        conn = pymysql.connect(**DB_CONFIG)
        log("✅ Database connection established.")
        return conn
    except Exception as e:
        log(f"❌ Database connection failed: {e}")
        sys.exit(1)

def table_has_columns(conn, table, columns):
    with closing(conn.cursor()) as cur:
        cur.execute(f"SHOW COLUMNS FROM {table}")
        fields = [r["Field"] for r in cur.fetchall()]
        return all(c in fields for c in columns)

def verify_schema(conn):
    log("\n🔍 Verifying database schema integrity...")
    required_tables = [
        "users", "clients", "invoices", "subscriptions", "payments",
        "dunning_events", "curing_events", "notification_log",
        "personalized_offers", "analytics_summary", "automation_run_log"
    ]

    with closing(conn.cursor()) as cur:
        cur.execute("SHOW TABLES")
        existing_tables = [list(row.values())[0] for row in cur.fetchall()]

    missing = [t for t in required_tables if t not in existing_tables]
    if missing:
        log(f"❌ Missing tables: {missing}")
    else:
        log("✅ All required tables exist.")

    column_checks = {
        "notification_log": ["user_id", "event_type", "created_at", "processed_at"],
        "personalized_offers": ["user_id", "recommended_offer", "updated_at"],
        "analytics_summary": ["summary_date", "total_users", "avg_churn_probability"],
    }

    for table, cols in column_checks.items():
        if table_has_columns(conn, table, cols):
            log(f"✅ {table}: Required columns verified.")
        else:
            log(f"⚠️ {table}: Missing required columns {cols}")

def verify_foreign_keys(conn):
    log("\n🔗 Checking foreign key relationships...")
    fk_checks = [
        ("subscriptions", "user_id", "users", "user_id"),
        ("invoices", "subscription_id", "subscriptions", "subscription_id"),
        ("payments", "invoice_id", "invoices", "invoice_id"),
        ("notification_log", "user_id", "users", "user_id")
    ]

    with closing(conn.cursor()) as cur:
        for child, fk_col, parent, pk_col in fk_checks:
            cur.execute(f"""
                SELECT COUNT(*) AS broken
                FROM {child} c
                LEFT JOIN {parent} p ON c.{fk_col} = p.{pk_col}
                WHERE p.{pk_col} IS NULL
                  AND c.{fk_col} IS NOT NULL;
            """)
            broken = cur.fetchone()["broken"]
            if broken > 0:
                log(f"❌ Broken FK: {child}.{fk_col} → {parent}.{pk_col} ({broken} orphan records)")
            else:
                log(f"✅ {child}.{fk_col} → {parent}.{pk_col} OK")


def verify_core_scripts(conn):
    log("\n🧠 Verifying subsystem functionality...")
    modules = {
        "Dunning": "dunning_events",
        "Curing": "curing_events",
        "Analytics": "analytics_summary",
        "Personalization": "personalized_offers",
        "Notifications": "notification_log"
    }

    with closing(conn.cursor()) as cur:
        for name, table in modules.items():
            cur.execute(f"SELECT COUNT(*) AS cnt FROM {table}")
            count = cur.fetchone()["cnt"]
            if count == 0:
                log(f"⚠️ {name} module table `{table}` has no records.")
            else:
                log(f"✅ {name} module active ({int(count):,} records).")

def verify_recent_runs(conn):
    log("\n🕒 Checking recent automation activity...")
    with closing(conn.cursor()) as cur:
        cur.execute("SELECT started_at, run_success FROM automation_run_log ORDER BY started_at DESC LIMIT 1")
        result = cur.fetchone()
        if result:
            log(f"✅ Last automation run: {result['started_at']} (Success={result['run_success']})")
        else:
            log("⚠️ No automation runs found.")

def main():
    log("🚀 Starting System Health Verification")
    conn = db_connect()
    try:
        verify_schema(conn)
        verify_foreign_keys(conn)
        verify_core_scripts(conn)
        verify_recent_runs(conn)
        log("\n✅ System health verification completed successfully.")
    except Exception as e:
        log(f"❌ Verification failed: {e}")
    finally:
        conn.close()
        log("🔚 Database connection closed.")

if __name__ == "__main__":
    main()
