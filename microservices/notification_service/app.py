import os
from flask import Flask, request, jsonify
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

# --- CONFIGURATION ---
# We go up two levels to find .env
load_dotenv(dotenv_path='../../.env')

# Build the SQLAlchemy Connection String
DB_USER = os.getenv('DB_USER', 'root')
DB_PASS = os.getenv('DB_PASSWORD', 'your_password')
DB_HOST = os.getenv('DB_HOST', '127.0.0.1')
DB_NAME = os.getenv('DB_NAME', 'telecom_dunning')

DATABASE_URL = f"mysql+mysqlconnector://{DB_USER}:{DB_PASS}@{DB_HOST}/{DB_NAME}"

# --- APP & DB ---
app = Flask(__name__)
engine = None
try:
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    print(f"✅ SQLAlchemy Connection Pool established.")
except Exception as e:
    print(f"❌ CRITICAL: Failed to create SQLAlchemy engine: {e}")

# --- TEMPLATE ENGINE ---
# This simulates a simple template lookup
def get_message_from_template(template_name, user_name):
    """Generates a message from a template name."""
    if template_name == "SEND_SMS_STERN":
        return f"Dear {user_name}, your payment is overdue. Please pay immediately to avoid service suspension."
    elif template_name == "SEND_EMAIL_STERN":
        return f"Subject: URGENT: Your Account is Overdue\n\nDear {user_name},\n\nOur records show your latest bill is overdue. Failure to pay may result in service suspension. Please log in to your portal to pay now."
    elif template_name == "SEND_PREPAID_REMINDER_SMS":
        return f"Hi {user_name}! Your prepaid plan is expiring in 3 days. Recharge now to stay connected!"
    else:
        return f"Hi {user_name}, this is an automated message regarding your account."

@app.route('/', methods=['GET'])
def index():
    return jsonify({"status": "NotificationService is running"}), 200

@app.route('/send-notification', methods=['POST'])
def send_notification():
    """
    Receives a notification request, formats it, and "sends" it.
    """
    if not engine:
        return jsonify({"error": "Database not connected"}), 503

    data = request.json
    user_id = data.get('user_id')
    template_name = data.get('template_name')

    if not user_id or not template_name:
        return jsonify({"error": "Missing user_id or template_name"}), 400

    try:
        with engine.connect() as conn:
            # Get user contact info and name
            query = text("""
                SELECT name, phone_number, email_id 
                FROM Users 
                WHERE user_id = :user_id
            """)
            result = conn.execute(query, {"user_id": user_id}).fetchone()

            if not result:
                return jsonify({"error": f"User not found: {user_id}"}), 404
            
            user_name, phone, email = result
            
            # --- Message Generation ---
            message_body = get_message_from_template(template_name, user_name.split()[0])
            
            # --- Simulated Vendor Dispatch ---
            # We determine the channel (SMS/Email) from the template name
            vendor_payload = None
            if "SMS" in template_name.upper():
                vendor_payload = {
                    "provider": "Twilio",
                    "to_number": phone,
                    "from_number": "+15551234567",
                    "body": message_body
                }
            elif "EMAIL" in template_name.upper():
                vendor_payload = {
                    "provider": "SendGrid",
                    "to_email": email,
                    "from_email": "billing@telecom.com",
                    "subject": message_body.split('\n')[0], # Get subject from first line
                    "body_html": message_body.replace("\n", "<br>")
                }
            else:
                 print(f"  [WARN] Unknown channel for template: {template_name}")
                 return jsonify({"status": "warn", "message": "Unknown channel"}), 200

            # --- This is where we would send to Twilio/SendGrid ---
            # For our simulation, we just print the final payload.
            print("\n--- [NOTIFICATION SERVICE] ---")
            print(f"Simulating dispatch for user: {user_id}")
            print(f"Template: {template_name}")
            print(f"Final Payload: {vendor_payload}")
            print("------------------------------\n")
            
            return jsonify({"status": "success", "sent_payload": vendor_payload}), 200

    except Exception as e:
        print(f"❌ Error in NotificationService: {e}")
        return jsonify({"error": "Internal server error"}), 500

# --- MAIN EXECUTION ---
if __name__ == "__main__":
    print("Starting Notification Service...")
    # Run on a new port, e.g., 3010
    app.run(port=3010, debug=True)
