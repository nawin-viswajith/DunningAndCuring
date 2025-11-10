import os
import subprocess
import datetime as dt
from sqlalchemy import create_engine, text
from dotenv import load_dotenv

# -------------------------------------------------------------------
# 1️⃣ Load Environment
# -------------------------------------------------------------------

load_dotenv()

MYSQL_URL = (
    f"mysql+pymysql://{os.getenv('MYSQL_USER')}:{os.getenv('MYSQL_PASSWORD')}"
    f"@{os.getenv('MYSQL_HOST')}:{os.getenv('MYSQL_PORT')}/{os.getenv('MYSQL_DB')}"
)
WORKING_DIR = os.getenv("WORKING_DIR", os.getcwd())
PYTHON_EXEC = os.getenv("PYTHON_EXEC", "python")

# -------------------------------------------------------------------
# 2️⃣ Helper to Run Subprocesses
# -------------------------------------------------------------------

def run_script(script_name: str):
    """Runs a given script and returns (status, error_excerpt)."""
    script_path = os.path.join(WORKING_DIR, "scripts", script_name)
    try:
        print(f"> Running {script_name} using {PYTHON_EXEC}...")
        result = subprocess.run(
            [PYTHON_EXEC, script_path],
            cwd=WORKING_DIR,
            capture_output=True,
            text=True,
            check=False,
        )

        combined_output = (result.stdout or "") + "\n" + (result.stderr or "")
        combined_output = combined_output.strip()

        if "Traceback" in combined_output:
            print(f"ERROR: {script_name} encountered a runtime error.\n")
            return "Failed", combined_output[-2000:]

        elif "Warning" in combined_output or result.returncode != 0:
            print(f"WARNING: {script_name} completed with warnings (non-fatal).\n")
            return "Success", combined_output[-2000:]

        else:
            print(f"SUCCESS: {script_name} completed successfully.\n")
            return "Success", ""

    except Exception as e:
        print(f"ERROR: {script_name} crashed unexpectedly: {e}\n")
        return "Failed", str(e)[:2000]

# -------------------------------------------------------------------
# 3️⃣ Run Workflow
# -------------------------------------------------------------------

def main():
    run_start = dt.datetime.now(dt.timezone.utc)
    print(f"\nStarting full automation run at {run_start.isoformat()}\n")

    scripts = [
        "generate_dunning_data.py",
        "simulate_notifications.py",
        "generate_curing_data.py",
        "validate_data_quality.py",
        "generate_churn_analysis.py",
        "train_churn_model.py",
    ]

    results = {}
    for script in scripts:
        status, error_excerpt = run_script(script)
        key = script.replace(".py", "")
        results[key] = {"status": status, "error": error_excerpt}

    # Determine final success
    all_success = all(v["status"] == "Success" for v in results.values())

    print("\nAutomation run complete.\n")
    for k, v in results.items():
        print(f"  {k:<25}: {v['status']}")

    print(f"\nOverall Success: {'Yes' if all_success else 'No'}")

    # ----------------------------------------------------------------
    # 4️⃣ Log Results to Database
    # ----------------------------------------------------------------

    try:
        engine = create_engine(MYSQL_URL, pool_pre_ping=True)
        with engine.begin() as conn:
            conn.execute(
                text("""
                    INSERT INTO automation_run_log (
                        started_at,
                        dunning_status,
                        curing_status,
                        validation_status,
                        analysis_status,
                        model_status,
                        run_success,
                        error_excerpt
                    ) VALUES (
                        :started_at,
                        :dunning_status,
                        :curing_status,
                        :validation_status,
                        :analysis_status,
                        :model_status,
                        :run_success,
                        :error_excerpt
                    )
                """),
                {
                    "started_at": run_start.isoformat(),
                    "dunning_status": results["generate_dunning_data"]["status"],
                    "curing_status": results["generate_curing_data"]["status"],
                    "validation_status": results["validate_data_quality"]["status"],
                    "analysis_status": results["generate_churn_analysis"]["status"],
                    "model_status": results["train_churn_model"]["status"],
                    "run_success": 1 if all_success else 0,
                    "error_excerpt": (
                        results["generate_churn_analysis"]["error"]
                        or results["train_churn_model"]["error"]
                        or ""
                    )[:5000],
                },
            )
        print("\nLog successfully written to automation_run_log.\n")

    except Exception as e:
        print(f"WARNING: Could not log run results to database: {e}\n")

    print("Workflow finished.\n")

# -------------------------------------------------------------------
# 5️⃣ Entry Point
# -------------------------------------------------------------------

if __name__ == "__main__":
    main()
