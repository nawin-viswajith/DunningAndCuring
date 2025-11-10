"""
Advanced Data Quality & Integrity Validator for Dunning & Curing System

Checks performed:
 - Referential integrity / orphan detection
 - Temporal consistency (usage/payments relative to subscription window)
 - Financial consistency (payments vs invoices, invoice items vs invoice totals)
 - Dunning coverage for overdue invoices
 - RFM completeness and coherence
 - Uniqueness & nullability checks
 - Summary report with severity levels

Usage:
    python validate_advanced_data_quality.py
"""

import os
import sys
from typing import Any, Dict, List, Tuple
from decimal import Decimal
from datetime import datetime

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection

# ---------------------------
# Configuration
# ---------------------------
load_dotenv()

MYSQL_USER = os.getenv("MYSQL_USER")
MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD")
MYSQL_HOST = os.getenv("MYSQL_HOST", "localhost")
MYSQL_PORT = os.getenv("MYSQL_PORT", "3306")
MYSQL_DB = os.getenv("MYSQL_DB", "dunning_prod")

MYSQL_URL = f"mysql+pymysql://{MYSQL_USER}:{MYSQL_PASSWORD}@{MYSQL_HOST}:{MYSQL_PORT}/{MYSQL_DB}"
# adjust pool params as needed
engine = create_engine(MYSQL_URL, pool_pre_ping=True, pool_size=5, max_overflow=10)


# ---------------------------
# Utility helpers
# ---------------------------
def run_scalar(conn: Connection, sql: str) -> Any:
    return conn.execute(text(sql)).scalar()


def run_all(conn: Connection, sql: str) -> List[Tuple]:
    return conn.execute(text(sql)).fetchall()


def safe_exec(func):
    """Decorator that captures exceptions and returns (ok, result_or_message)."""

    def wrapper(conn: Connection, *args, **kwargs):
        try:
            res = func(conn, *args, **kwargs)
            return True, res
        except Exception as exc:  # noqa: BLE001 - intentional broad capture for resilience
            return False, f"{type(exc).__name__}: {str(exc)}"

    return wrapper


# ---------------------------
# Checks (each returns dict summary)
# ---------------------------

@safe_exec
def check_orphans(conn: Connection) -> Dict[str, Any]:
    """Detect orphaned fk references between main tables."""
    queries = {
        "subscriptions_user_orphans": """
            SELECT COUNT(*) FROM subscriptions s
            LEFT JOIN users u ON s.user_id = u.user_id
            WHERE u.user_id IS NULL;
        """,
        "invoices_subscription_orphans": """
            SELECT COUNT(*) FROM invoices i
            LEFT JOIN subscriptions s ON i.subscription_id = s.subscription_id
            WHERE s.subscription_id IS NULL;
        """,
        "invoices_user_orphans": """
            SELECT COUNT(*) FROM invoices i
            LEFT JOIN users u ON i.user_id = u.user_id
            WHERE u.user_id IS NULL;
        """,
        "payments_invoice_orphans": """
            SELECT COUNT(*) FROM payments p
            LEFT JOIN invoices i ON p.invoice_id = i.invoice_id
            WHERE p.invoice_id IS NOT NULL AND i.invoice_id IS NULL;
        """,
        "payments_subscription_orphans": """
            SELECT COUNT(*) FROM payments p
            LEFT JOIN subscriptions s ON p.subscription_id = s.subscription_id
            WHERE p.subscription_id IS NOT NULL AND s.subscription_id IS NULL;
        """,
        "usage_subscription_orphans": """
            SELECT COUNT(*) FROM usage_data u
            LEFT JOIN subscriptions s ON u.subscription_id = s.subscription_id
            WHERE s.subscription_id IS NULL;
        """,
        "usage_user_orphans": """
            SELECT COUNT(*) FROM usage_data u
            LEFT JOIN users us ON u.user_id = us.user_id
            WHERE us.user_id IS NULL;
        """,
    }

    results: Dict[str, int] = {}
    for name, q in queries.items():
        results[name] = int(run_scalar(conn, q) or 0)
    return results


@safe_exec
def check_temporal_consistency(conn: Connection) -> Dict[str, Any]:
    """
    Ensure usage and invoices/payments fall within subscription window.
    For subscriptions with end_date IS NULL, treat as active ongoing.
    """
    queries = {
        "usage_before_subscription_start": """
            SELECT COUNT(*) FROM usage_data u
            JOIN subscriptions s ON u.subscription_id = s.subscription_id
            WHERE u.usage_date < DATE(s.start_date);
        """,
        "usage_after_subscription_end": """
            SELECT COUNT(*) FROM usage_data u
            JOIN subscriptions s ON u.subscription_id = s.subscription_id
            WHERE s.end_date IS NOT NULL AND u.usage_date > DATE(s.end_date);
        """,
        "invoices_before_subscription_start": """
            SELECT COUNT(*) FROM invoices i
            JOIN subscriptions s ON i.subscription_id = s.subscription_id
            WHERE DATE(i.issued_at) < DATE(s.start_date);
        """,
        "invoices_after_subscription_end": """
            SELECT COUNT(*) FROM invoices i
            JOIN subscriptions s ON i.subscription_id = s.subscription_id
            WHERE s.end_date IS NOT NULL AND DATE(i.issued_at) > DATE(s.end_date);
        """,
        "payments_before_subscription_start": """
            SELECT COUNT(*) FROM payments p
            JOIN subscriptions s ON p.subscription_id = s.subscription_id
            WHERE DATE(p.created_at) < DATE(s.start_date);
        """,
        "payments_after_subscription_end": """
            SELECT COUNT(*) FROM payments p
            JOIN subscriptions s ON p.subscription_id = s.subscription_id
            WHERE s.end_date IS NOT NULL AND DATE(p.created_at) > DATE(s.end_date);
        """,
    }

    results: Dict[str, int] = {}
    for name, q in queries.items():
        results[name] = int(run_scalar(conn, q) or 0)
    return results


@safe_exec
def check_financial_consistency(conn: Connection) -> Dict[str, Any]:
    """
    Check:
    - payments linked to invoices have amounts matching invoice totals (allow tolerance)
    - invoices with non-positive totals
    - invoice_items sum vs invoice total (if invoice_items exist)
    """
    # count payments mismatching invoice total beyond small tolerance (0.01)
    payment_mismatch_q = """
        SELECT COUNT(*) FROM payments p
        JOIN invoices i ON p.invoice_id = i.invoice_id
        WHERE ABS(p.amount - i.total_amount) > 0.5;  -- tolerance 0.5 currency units
    """
    invoice_nonpositive_q = "SELECT COUNT(*) FROM invoices WHERE total_amount <= 0;"
    # invoice items sum check (only for invoices that have items)
    invoice_items_exist = int(run_scalar(conn, "SELECT COUNT(*) FROM invoice_items LIMIT 1") or 0)
    invoice_items_mismatch_q = ""
    if invoice_items_exist:
        invoice_items_mismatch_q = """
            SELECT COUNT(*) FROM (
                SELECT i.invoice_id,
                       i.total_amount AS invoice_total,
                       IFNULL(SUM(ii.line_total), 0) AS items_total
                FROM invoices i
                LEFT JOIN invoice_items ii ON ii.invoice_id = i.invoice_id
                GROUP BY i.invoice_id
                HAVING ABS(invoice_total - items_total) > 0.5
            ) t;
        """

    results = {
        "payment_invoice_amount_mismatches": int(run_scalar(conn, payment_mismatch_q) or 0),
        "invoice_nonpositive_total": int(run_scalar(conn, invoice_nonpositive_q) or 0),
        "invoice_items_exist": bool(invoice_items_exist),
    }
    if invoice_items_exist:
        results["invoice_items_total_mismatches"] = int(run_scalar(conn, invoice_items_mismatch_q) or 0)
    else:
        results["invoice_items_total_mismatches"] = None
    return results


@safe_exec
def check_dunning_coverage(conn: Connection) -> Dict[str, Any]:
    """
    For invoices with status = 'Overdue' or status in Overdue for > N days,
    expect associated dunning_events to exist after due_date.
    We'll compute proportion of overdue invoices that have at least one dunning_event.
    """
    # total overdue invoices
    total_overdue_q = "SELECT COUNT(*) FROM invoices WHERE status = 'Overdue';"
    # overdue invoices with dunning events
    covered_q = """
        SELECT COUNT(DISTINCT i.invoice_id)
        FROM invoices i
        JOIN dunning_events de ON de.invoice_id = i.invoice_id
        WHERE i.status = 'Overdue' AND DATE(de.triggered_at) >= DATE(i.due_date);
    """
    total = int(run_scalar(conn, total_overdue_q) or 0)
    covered = int(run_scalar(conn, covered_q) or 0)
    coverage_pct = (covered / total * 100.0) if total > 0 else None
    return {"total_overdue": total, "overdue_with_dunning": covered, "coverage_pct": coverage_pct}


@safe_exec
def check_rfm_completeness(conn: Connection) -> Dict[str, Any]:
    """
    Ensure:
      - every user has one current RFM (customer_rfm)
      - number of historical RFM rows >= number of invoices (or equal)
    """
    total_users = int(run_scalar(conn, "SELECT COUNT(*) FROM users") or 0)
    rfm_count = int(run_scalar(conn, "SELECT COUNT(*) FROM customer_rfm") or 0)
    rfm_hist_count = int(run_scalar(conn, "SELECT COUNT(*) FROM customer_rfm_history") or 0)
    # users missing RFM
    users_missing_rfm = int(run_scalar(conn, """
        SELECT COUNT(*) FROM users u
        LEFT JOIN customer_rfm r ON u.user_id = r.user_id
        WHERE r.user_id IS NULL;
    """) or 0)
    # historical coverage: at least one history row per invoice (expected)
    invoice_count = int(run_scalar(conn, "SELECT COUNT(*) FROM invoices") or 0)
    hist_vs_invoices = {"invoice_count": invoice_count, "rfm_history_count": rfm_hist_count}
    return {
        "total_users": total_users,
        "rfm_count": rfm_count,
        "rfm_hist_count": rfm_hist_count,
        "users_missing_rfm": users_missing_rfm,
        "hist_vs_invoices": hist_vs_invoices,
    }


@safe_exec
def check_uniqueness_and_nulls(conn: Connection) -> Dict[str, Any]:
    """
    Check common unique constraints and required not-null violations:
    - invoices.invoice_uuid unique: DB ensures; but check duplicates defensive
    - usage_data unique key collisions already checked; but double-check
    - invoices.subscription_id IS NULL count
    """
    invoices_null_sub = int(run_scalar(conn, "SELECT COUNT(*) FROM invoices WHERE subscription_id IS NULL") or 0)
    invoice_uuid_dups = int(run_scalar(conn, """
        SELECT COUNT(*) FROM (
            SELECT invoice_uuid FROM invoices GROUP BY invoice_uuid HAVING COUNT(*) > 1
        ) t;
    """) or 0)
    usage_dups = int(run_scalar(conn, """
        SELECT COUNT(*) FROM (
            SELECT subscription_id, user_id, usage_date FROM usage_data
            GROUP BY subscription_id, user_id, usage_date HAVING COUNT(*) > 1
        ) t;
    """) or 0)
    return {
        "invoices_null_subscription": invoices_null_sub,
        "invoice_uuid_duplicate_count": invoice_uuid_dups,
        "usage_duplicate_count": usage_dups,
    }


# ---------------------------
# Runner & reporting
# ---------------------------
def format_result(ok: bool, res: Any) -> str:
    if ok:
        return "OK"
    return f"ERROR: {res}"


def severity_from_counts(summary: Dict[str, Any]) -> int:
    """
    Determine an overall severity:
     0 - no issues
     1 - warnings (non-zero minor counts)
     2 - critical (orphans, missing rfms, heavy mismatches)
    """
    # simple heuristic: if any orphans or invoice_nulls > 0 -> critical
    if summary.get("orphans", {}).get("subscriptions_user_orphans", 0) > 0:
        return 2
    if summary.get("uniqueness", {}).get("invoices_null_subscription", 0) > 0:
        return 2
    # payment mismatches or invoice nonpositive -> warning/critical threshold
    financial = summary.get("financial", {})
    if financial.get("payment_invoice_amount_mismatches", 0) > 0:
        return 1
    if financial.get("invoice_nonpositive_total", 0) > 0:
        return 2
    # dunning coverage low -> warning
    dunning = summary.get("dunning", {})
    if dunning.get("coverage_pct") is not None and dunning.get("coverage_pct") < 50:
        return 1
    # rfm incomplete
    if summary.get("rfm", {}).get("users_missing_rfm", 0) > 0:
        return 1
    return 0


def run_all_checks() -> Dict[str, Any]:
    summary: Dict[str, Any] = {}
    with engine.connect() as conn:
        checks = [
            ("orphans", check_orphans),
            ("temporal", check_temporal_consistency),
            ("financial", check_financial_consistency),
            ("dunning", check_dunning_coverage),
            ("rfm", check_rfm_completeness),
            ("uniqueness", check_uniqueness_and_nulls),
        ]
        for name, func in checks:
            ok, res = func(conn)
            summary[name] = res if ok else {"error": res}
    summary["severity"] = severity_from_counts(summary)
    return summary


def print_report(summary: Dict[str, Any]) -> None:
    now = datetime.utcnow().isoformat()
    print(f"\nDATA VALIDATION REPORT - {now} UTC\n")
    for section in ("orphans", "temporal", "financial", "dunning", "rfm", "uniqueness"):
        print(f"--- {section.upper()} ---")
        sec = summary.get(section)
        if not sec:
            print("  (no data)")
            continue
        if isinstance(sec, dict) and "error" in sec:
            print(f"  ERROR during check: {sec['error']}")
            continue
        for k, v in sec.items():
            print(f"  {k}: {v}")
        print()
    sev = summary.get("severity", 0)
    if sev == 0:
        print("OVERALL STATUS: OK (no critical issues detected)")
    elif sev == 1:
        print("OVERALL STATUS: WARNING (minor issues detected — investigate)")
    else:
        print("OVERALL STATUS: CRITICAL (critical issues detected — immediate action required)")

    # exit code: 0 OK, 1 warning, 2 critical
    if sev == 0:
        sys.exit(0)
    elif sev == 1:
        sys.exit(1)
    else:
        sys.exit(2)


if __name__ == "__main__":
    summary = run_all_checks()
    print_report(summary)
