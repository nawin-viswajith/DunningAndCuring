import os
import time
import schedule
import requests
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from datetime import datetime, timedelta

# --- CONFIGURATION ---
load_dotenv(dotenv_path='../../.env')

DATABASE_URL = f"mysql+mysqlconnector://{os.getenv('DB_USER')}:{os.getenv('DB_PASSWORD')}@{os.getenv('DB_HOST')}/{os.getenv('DB_NAME')}"

# --- MICROSERVICE ENDPOINTS ---
CUSTOMER_PROFILE_SERVICE_URL = "http://127.0.0.1:3008/profile"
DUNNING_POLICY_SERVICE_URL = "http://127.0.0.1:3009/get-policy"
NOTIFICATION_SERVICE_URL = "http://127.0.0.1:3010/send-notification"

# --- DB ENGINE (CONNECTION POOL) ---
engine = None
try:
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    print("✅ SQLAlchemy Connection Pool established.")
except Exception as e:
    print(f"❌ CRITICAL: Failed to create SQLAlchemy engine: {e}")

def get_users_to_dun(conn):
    """
    V3 EFFICIENT QUERY:
    Fetches only users who are in dunning AND are due for their next action.
    """
    try:
        # This is the V3 high-efficiency query
        find_users_query = text("""
            SELECT u.user_id, ds.status_name
            FROM Users u
            JOIN DunningStatus ds ON u.dunning_status_id = ds.dunning_status_id
            WHERE 
                ds.status_name != 'Current'
                AND u.next_action_due_at <= NOW();
        """)
        
        result = conn.execute(find_users_query)
        return result.fetchall() # Gets list of (user_id, status_name)
    except Exception as e:
        print(f"❌ Error fetching user queue: {e}")
        return []

def process_single_user(user_id, status_name):
    """
    Processes a single user:
    1. Gets profile (AI Brain)
    2. Gets policy (Business Brain)
    3. Routes actions (Notification/Provisioning)
    4. Logs actions AND "sleeps" the user (DB Update)
    """
    try:
        # 1. Call CustomerProfileService ("AI Brain")
        profile_url = f"{CUSTOMER_PROFILE_SERVICE_URL}/{user_id}"
        profile_response = requests.get(profile_url, timeout=5)
        
        if profile_response.status_code != 200:
            print(f"  - WARN: Failed to get profile for {user_id}. Status: {profile_response.status_code}")
            return
            
        profile_json = profile_response.json()
        
        # 2. Call DunningPolicyEngine ("Business Brain")
        policy_response = requests.post(DUNNING_POLICY_SERVICE_URL, json=profile_json, timeout=5)

        if policy_response.status_code != 200:
            print(f"  - WARN: Failed to get policy for {user_id}. Status: {policy_response.status_code}")
            return
            
        policy_json = policy_response.json()
        
        # --- V3 LOGIC: Get actions AND wait time ---
        actions_to_take = policy_json.get('policy_actions', [])
        next_action_wait_days = policy_json.get('next_action_wait_days', 7) # Default 7
        
        print(f"  - ACTIONS: {actions_to_take}")
        print(f"  - NEXT CHECK IN: {next_action_wait_days} days")

        # --- STEP 3: Route actions (Notification or Provisioning) ---
        for action in actions_to_take:
            action_upper = action.upper()

            # A. Notification Routing
            if "SMS" in action_upper or "EMAIL" in action_upper or "PUSH" in action_upper:
                try:
                    notif_payload = {"user_id": user_id, "template_name": action}
                    requests.post(NOTIFICATION_SERVICE_URL, json=notif_payload, timeout=3)
                except Exception as notif_e:
                    print(f"  - WARN: Failed to call NotificationService for {action}: {notif_e}")
            
            # B. Provisioning Routing (Simulated)
            elif "SUSPEND" in action_upper or "THROTTLE" in action_upper or "COLLECTIONS" in action_upper:
                print(f"  - SIMULATE: Provisioning action '{action}' sent to provisioning system.")
            
            else:
                print(f"  - WARN: Unknown action type. Not routed: {action}")

        # --- STEP 4: V3 LOGIC - Log actions AND "sleep" the user in one transaction ---
        with engine.connect() as log_conn:
            with log_conn.begin(): # This starts the transaction
                
                # A. Log all actions
                log_query = text("""
                    INSERT INTO DunningLog (user_id, action_taken, log_timestamp)
                    VALUES (:user_id, :action, NOW())
                """)
                for action in actions_to_take:
                    log_conn.execute(log_query, {"user_id": user_id, "action": action})
                
                # B. "Sleep" the user by setting their next action date
                update_user_query = text("""
                    UPDATE Users
                    SET next_action_due_at = NOW() + INTERVAL :wait_days DAY
                    WHERE user_id = :user_id
                """)
                log_conn.execute(update_user_query, {
                    "wait_days": next_action_wait_days,
                    "user_id": user_id
                })
            # Transaction is committed and connection is returned to pool here
        
        print(f"  - SUCCESS: User {user_id} processed. Sleeping for {next_action_wait_days} days.")

    except requests.exceptions.RequestException as e:
        print(f"  - ERROR (Network): Could not connect to microservice for user {user_id}: {e}")
        # We don't update their next_action_due_at, so they will be re-processed on the next run
    except Exception as e:
        print(f"  - ERROR (Processing): Failed processing user {user_id}: {e}")

def run_dunning_job():
    """
    The main V3 worker job.
    """
    if not engine:
        print("❌ Dunning job skipped: Database engine not initialized.")
        return

    print(f"\n--- [{time.ctime()}] Running V3 Dunning Scheduler Job ---")
    
    users_to_dun = []
    
    # --- STEP 1: Get the "Work Queue" (V3 Efficient Query) ---
    try:
        with engine.connect() as conn:
            users_to_dun = get_users_to_dun(conn)
    except Exception as e:
        print(f"❌ CRITICAL: Could not fetch user queue. Aborting job cycle. Error: {e}")
        return

    if not users_to_dun:
        print("No users are due for action. Sleeping...")
        return
        
    print(f"Found {len(users_to_dun)} users due for processing.")
    
    # --- STEP 2: Process Each User (in isolation) ---
    for user_id, status_name in users_to_dun:
        print(f"Processing user: {user_id} (Status: {status_name})")
        process_single_user(user_id, status_name)
    
    print("--- Dunning Job Complete ---")

# --- MAIN SCHEDULER LOOP ---
if __name__ == "__main__":
    print("Starting Dunning Scheduler (V3 - Efficient)...")
    print(f"Will run job every 30 seconds. (Press Ctrl+C to stop)")
    
    run_dunning_job()
    
    schedule.every(30).seconds.do(run_dunning_job)
    
    try:
        while True:
            schedule.run_pending()
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nScheduler stopped by user.")

