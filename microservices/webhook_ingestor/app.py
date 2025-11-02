import os
from flask import Flask, request, jsonify
from flask_cors import CORS  # <-- 1. Import CORS
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

# --- CONFIGURATION ---
load_dotenv(dotenv_path='../../.env')

DB_USER = os.getenv('DB_USER', 'root')
DB_PASS = os.getenv('DB_PASSWORD', 'your_password')
DB_HOST = os.getenv('DB_HOST', '127.0.0.1')
DB_NAME = os.getenv('DB_NAME', 'telecom_dunning')

DATABASE_URL = f"mysql+mysqlconnector://{DB_USER}:{DB_PASS}@{DB_HOST}/{DB_NAME}"

# --- APP & DB ---
app = Flask(__name__)
CORS(app)  # <-- 2. Apply CORS to the entire app
engine = None
try:
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    print("✅ SQLAlchemy Connection Pool established.")
except Exception as e:
    print(f"❌ CRITICAL: Failed to create SQLAlchemy engine: {e}")

# --- HELPER DATA ---
# These IDs are based on our 'create_dunning_statuses' function in the data gen script.
DUNNING_STATUS_GRACE_PERIOD = 2  # The ID for 'GracePeriod'

@app.route('/', methods=['GET'])
def index():
    return jsonify({"status": "WebhookIngestor is running"}), 200

@app.route('/stripe-webhook', methods=['POST'])
def handle_webhook():
    """
    Simulates a webhook from a payment gateway for a *failed* payment.
    This action *starts* the dunning process for a user.
    """
    if not engine:
        return jsonify({"error": "Database not connected"}), 503

    data = request.json
    event_type = data.get('type')

    # We only care about failed payments
    if event_type != 'invoice.payment_failed':
        return jsonify({"status": "event_received_but_ignored", "type": event_type}), 200

    try:
        # Extract data from the simulated payload
        invoice_id = data['data']['object']['invoice_id']
        user_id = data['data']['object']['user_id']
        amount_due = data['data']['object']['amount_due']
        failure_reason = data['data']['object']['failure_reason']

        with engine.connect() as conn:
            with conn.begin():  # Start transaction

                # 1. Log the 'Failed' Payment attempt
                insert_payment_query = text("""
                    INSERT INTO Payments (payment_id, invoice_id, user_id, payment_date, amount, method, status, gateway_transaction_id)
                    VALUES (UUID(), :inv_id, :u_id, NOW(), :amount, 'AutoDebit', 'Failed', :reason)
                """)
                conn.execute(insert_payment_query, {
                    "inv_id": invoice_id,
                    "u_id": user_id,
                    "amount": amount_due,
                    "reason": failure_reason
                })

                # 2. Update the Invoice to 'Overdue'
                update_invoice_query = text("""
                    UPDATE Invoices
                    SET status = 'Overdue'
                    WHERE invoice_id = :inv_id
                """)
                conn.execute(update_invoice_query, {"inv_id": invoice_id})

                # 3. PUT THE USER INTO DUNNING: Set status and next action time
                start_dunning_query = text("""
                    UPDATE Users
                    SET 
                        dunning_status_id = :grace_period_status,
                        next_action_due_at = NOW()
                    WHERE user_id = :u_id
                """)
                conn.execute(start_dunning_query, {
                    "grace_period_status": DUNNING_STATUS_GRACE_PERIOD,
                    "u_id": user_id
                })

                # 4. Log this "DUNNING_STARTED" action
                log_dunning_start_query = text("""
                    INSERT INTO DunningLog (user_id, invoice_id, action_taken, log_timestamp)
                    VALUES (:u_id, :inv_id, 'DUNNING_STARTED_PAYMENT_FAILED', NOW())
                """)
                conn.execute(log_dunning_start_query, {"u_id": user_id, "inv_id": invoice_id})

                print(f"\n--- [WEBHOOK INGESTOR] ---")
                print(f"Webhook 'invoice.payment_failed' received.")
                print(f"User {user_id} put into 'GracePeriod' for invoice {invoice_id}")
                print(f"Set next_action_due_at to NOW().")
                print(f"Reason: {failure_reason}")
                print("------------------------------\n")

                return jsonify({"status": "success", "message": "Webhook processed successfully."}), 200

    except Exception as e:
        print(f"❌ Error in /stripe-webhook: {e}")
        return jsonify({"error": "Internal server error"}), 500

# --- MAIN EXECUTION ---
if __name__ == "__main__":
    print("Starting Webhook Ingestor Service...")
    app.run(port=3012, debug=True)

