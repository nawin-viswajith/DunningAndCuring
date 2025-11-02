import os
import time
import schedule
import requests  # <-- 1. IMPORT REQUESTS
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

# --- CONFIGURATION ---
load_dotenv(dotenv_path='../../.env')

DATABASE_URL = f"mysql+mysqlconnector://{os.getenv('DB_USER')}:{os.getenv('DB_PASSWORD')}@{os.getenv('DB_HOST')}/{os.getenv('DB_NAME')}"

# --- MICROSERVICE ENDPOINTS ---
# <-- 2. DEFINE NOTIFICATION SERVICE URL -->
NOTIFICATION_SERVICE_URL = "http://127.0.0.1:3010/send-notification"

# --- CONFIG ---
REMINDER_DAYS_BEFORE_EXPIRY = 3
JOB_RUN_INTERVAL_MINUTES = 60

# --- DB ENGINE (CONNECTION POOL) ---
try:
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    print(f"✅ SQLAlchemy Connection Pool established.")
except Exception as e:
    print(f"❌ CRITICAL: Failed to create SQLAlchemy engine: {e}")
    engine = None

def run_prepaid_reminder_job():
    """
    Finds active prepaid users whose plans are expiring soon,
    sends them a notification, and logs the reminder.
    """
    if not engine:
        print("❌ Reminder job skipped: Database engine not initialized.")
        return

    print(f"\n--- [{time.ctime()}] Running Prepaid Reminder Job ---")
    
    users_to_remind = []
    
    try:
        # --- STEP 1: Get the "Work Queue" ---
        with engine.connect() as conn:
            find_users_query = text(f"""
                SELECT 
                    sub.primary_user_id,
                    sub.subscription_id,
                    sub.expiry_date
                FROM 
                    UserSubscriptions sub
                JOIN 
                    Plans p ON sub.plan_id = p.plan_id
                JOIN 
                    PlanClassification pc ON p.classification_id = pc.classification_id
                WHERE
                    pc.classification_name = 'Prepaid'
                    AND sub.is_active = TRUE
                    AND sub.expiry_date BETWEEN NOW() AND DATE_ADD(NOW(), INTERVAL {REMINDER_DAYS_BEFORE_EXPIRY} DAY)
                    -- V3 Efficiency: Only get users who haven't been reminded today
                    AND NOT EXISTS (
                        SELECT 1
                        FROM DunningLog
                        WHERE user_id = sub.primary_user_id
                        AND action_taken = 'SEND_PREPAID_REMINDER_SMS'
                        AND log_timestamp > DATE_SUB(NOW(), INTERVAL 24 HOUR)
                    );
            """)
            
            users_to_remind = conn.execute(find_users_query).fetchall() # List of (user_id, sub_id, expiry_date)
            
            if not users_to_remind:
                print("✅ No prepaid users need reminders right now.")
                return
                
            print(f"Found {len(users_to_remind)} prepaid users to remind.")

        # --- STEP 2: Process Each User (Call NotificationService & Log) ---
        logged_count = 0
        
        # Use a new connection for all logging
        with engine.connect() as log_conn:
            with log_conn.begin(): # Start one transaction for all logs
                log_query = text("""
                    INSERT INTO DunningLog (user_id, action_taken, log_timestamp)
                    VALUES (:user_id, :action, NOW())
                """)
                
                for user_id, sub_id, expiry_date in users_to_remind:
                    action = "SEND_PREPAID_REMINDER_SMS"
                    
                    # <-- 3. CALL THE NOTIFICATION SERVICE -->
                    try:
                        notif_payload = {"user_id": user_id, "template_name": action}
                        requests.post(NOTIFICATION_SERVICE_URL, json=notif_payload, timeout=3)
                        
                        # 4. Only log AFTER successfully sending
                        log_conn.execute(log_query, {"user_id": user_id, "action": action})
                        logged_count += 1
                        
                    except requests.exceptions.RequestException as notif_e:
                        print(f"  - WARN: Failed to send reminder for {user_id}: {notif_e}")
                    except Exception as e:
                        print(f"  - ERROR: Failed processing {user_id}: {e}")

        print(f"  - SUCCESS: Sent and logged reminders for {logged_count} users.")
        if logged_count < len(users_to_remind):
            print(f"  - INFO: Skipped {len(users_to_remind) - logged_count} users due to errors.")

        print("--- Prepaid Reminder Job Complete ---")

    except Exception as e:
        print(f"❌ CRITICAL: Error in reminder job main loop: {e}")

# --- MAIN SCHEDULER LOOP ---
if __name__ == "__main__":
    print("Starting Prepaid Reminder Service...")
    print(f"Will run job every {JOB_RUN_INTERVAL_MINUTES} minutes. (Press Ctrl+C to stop)")
    
    run_prepaid_reminder_job()
    
    schedule.every(JOB_RUN_INTERVAL_MINUTES).minutes.do(run_prepaid_reminder_job)
    
    try:
        while True:
            schedule.run_pending()
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nScheduler stopped by user.")

