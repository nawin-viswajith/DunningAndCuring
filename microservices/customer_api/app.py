import os
from flask import Flask, request, jsonify
from flask_cors import CORS  # <-- 1. Import CORS
from dotenv import load_dotenv
from sqlalchemy import create_engine, text, select
from datetime import datetime, timedelta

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
PREPAID_PLANS_DB = {
    "P_199": {"plan_id": 2, "price": 199.00, "validity_days": 28},
    "P_499": {"plan_id": 3, "price": 499.00, "validity_days": 56},
}
DUNNING_STATUS_CURRENT = 1 # The ID for 'Current' in DunningStatus table

# --- DASHBOARD API ENDPOINTS (NEW) ---

@app.route('/api/kpis', methods=['GET'])
def get_kpis():
    """Provides high-level KPI data for the main dashboard."""
    if not engine:
        return jsonify({"error": "Database not connected"}), 503
    
    try:
        with engine.connect() as conn:
            # 1. Total Overdue Amount
            q_overdue = text("SELECT COALESCE(SUM(amount_due), 0) FROM Invoices WHERE status = 'Overdue'")
            total_overdue = conn.execute(q_overdue).scalar()

            # 2. Users in Dunning
            q_dunning_users = text("SELECT COUNT(*) FROM Users WHERE dunning_status_id != :current_status")
            users_in_dunning = conn.execute(q_dunning_users, {"current_status": DUNNING_STATUS_CURRENT}).scalar()
            
            # 3. High-Risk Users (More complex, requires joining)
            q_high_risk = text("""
                SELECT COUNT(DISTINCT u.user_id)
                FROM Users u
                JOIN DunningStatus ds ON u.dunning_status_id = ds.dunning_status_id
                WHERE ds.status_name IN ('SoftSuspend', 'HardSuspend', 'LegalCollection')
            """)
            high_risk_users = conn.execute(q_high_risk).scalar()
            
            # 4. Reminders Sent (24h)
            q_reminders = text("""
                SELECT COUNT(*) FROM DunningLog 
                WHERE action_taken = 'SEND_PREPAID_REMINDER_SMS' 
                AND log_timestamp > DATE_SUB(NOW(), INTERVAL 24 HOUR)
            """)
            reminders_sent = conn.execute(q_reminders).scalar()

            kpis = {
                "total_overdue_amount": float(total_overdue),
                "users_in_dunning": int(users_in_dunning),
                "high_risk_users": int(high_risk_users),
                "reminders_sent_24h": int(reminders_sent)
            }
            return jsonify(kpis)
            
    except Exception as e:
        print(f"❌ Error in /api/kpis: {e}")
        return jsonify({"error": "Internal server error"}), 500

@app.route('/api/dunning-summary', methods=['GET'])
def get_dunning_summary():
    """Provides data for the dunning chart."""
    if not engine:
        return jsonify({"error": "Database not connected"}), 503
        
    try:
        with engine.connect() as conn:
            query = text("""
                SELECT ds.status_name as name, COUNT(u.user_id) as users
                FROM Users u
                JOIN DunningStatus ds ON u.dunning_status_id = ds.dunning_status_id
                WHERE ds.status_name != 'Current'
                GROUP BY ds.status_name
                ORDER BY ds.dunning_status_id
            """)
            result = conn.execute(query).fetchall()
            summary = [{"name": row[0], "users": row[1]} for row in result]
            return jsonify(summary)
    except Exception as e:
        print(f"❌ Error in /api/dunning-summary: {e}")
        return jsonify({"error": "Internal server error"}), 500

@app.route('/api/user/<string:user_id>/invoices', methods=['GET'])
def get_user_invoices(user_id):
    """Gets all invoices for a specific user."""
    if not engine:
        return jsonify({"error": "Database not connected"}), 503
    try:
        with engine.connect() as conn:
            query = text("SELECT invoice_id, invoice_number, status, total_amount, issue_date, due_date FROM Invoices WHERE user_id = :user_id ORDER BY issue_date DESC")
            result = conn.execute(query, {"user_id": user_id}).mappings().fetchall()
            return jsonify([dict(row) for row in result])
    except Exception as e:
        print(f"❌ Error in /api/user/invoices: {e}")
        return jsonify({"error": "Internal server error"}), 500

@app.route('/api/user/<string:user_id>/payments', methods=['GET'])
def get_user_payments(user_id):
    """Gets all payments for a specific user."""
    if not engine:
        return jsonify({"error": "Database not connected"}), 503
    try:
        with engine.connect() as conn:
            query = text("SELECT payment_id, invoice_id, payment_date, amount, method, status FROM Payments WHERE user_id = :user_id ORDER BY payment_date DESC")
            result = conn.execute(query, {"user_id": user_id}).mappings().fetchall()
            return jsonify([dict(row) for row in result])
    except Exception as e:
        print(f"❌ Error in /api/user/payments: {e}")
        return jsonify({"error": "Internal server error"}), 500

@app.route('/api/user/<string:user_id>/dunning-log', methods=['GET'])
def get_user_dunning_log(user_id):
    """Gets the dunning log for a specific user."""
    if not engine:
        return jsonify({"error": "Database not connected"}), 503
    try:
        with engine.connect() as conn:
            query = text("SELECT log_id, action_taken, log_timestamp FROM DunningLog WHERE user_id = :user_id ORDER BY log_timestamp DESC")
            result = conn.execute(query, {"user_id": user_id}).mappings().fetchall()
            return jsonify([dict(row) for row in result])
    except Exception as e:
        print(f"❌ Error in /api/user/dunning-log: {e}")
        return jsonify({"error": "Internal server error"}), 500


# --- CURING API ENDPOINTS (EXISTING) ---

@app.route('/', methods=['GET'])
def index():
    return jsonify({"status": "CustomerAPI is running"}), 200

@app.route('/pay-invoice', methods=['POST'])
def pay_invoice():
    """
    Simulates a Postpaid/Corporate user paying their bill.
    This "cures" their dunning status *if* they have no other overdue bills.
    """
    if not engine:
        return jsonify({"error": "Database not connected"}), 503
        
    data = request.json
    user_id = data.get('user_id')
    payment_method = data.get('payment_method', 'CreditCard')

    if not user_id:
        return jsonify({"error": "Missing user_id"}), 400

    try:
        with engine.connect() as conn:
            with conn.begin(): # Start transaction
                
                # 1. Find the OLDEST overdue invoice
                find_invoice_query = text("""
                    SELECT invoice_id, total_amount, amount_paid
                    FROM Invoices
                    WHERE user_id = :user_id AND status = 'Overdue'
                    ORDER BY due_date ASC
                    LIMIT 1
                """)
                invoice = conn.execute(find_invoice_query, {"user_id": user_id}).fetchone()
                
                if not invoice:
                    return jsonify({"message": "No overdue invoices found for this user."}), 200
                
                invoice_id, total_amount, amount_paid = invoice
                amount_to_pay = total_amount - amount_paid
                
                # 2. Create a 'Succeeded' Payment record
                insert_payment_query = text("""
                    INSERT INTO Payments (payment_id, invoice_id, user_id, payment_date, amount, method, status)
                    VALUES (UUID(), :inv_id, :u_id, NOW(), :amount, :method, 'Succeeded')
                """)
                conn.execute(insert_payment_query, {
                    "inv_id": invoice_id,
                    "u_id": user_id,
                    "amount": amount_to_pay,
                    "method": payment_method
                })
                
                # 3. Update the Invoice to 'Paid'
                update_invoice_query = text("""
                    UPDATE Invoices
                    SET status = 'Paid', amount_paid = total_amount
                    WHERE invoice_id = :inv_id
                """)
                conn.execute(update_invoice_query, {"inv_id": invoice_id})
                
                # 4. NEW V3 LOGIC: Check if *any other* invoices are overdue
                q_other_overdue = text("SELECT COUNT(*) FROM Invoices WHERE user_id = :user_id AND status = 'Overdue'")
                other_overdue_count = conn.execute(q_other_overdue, {"user_id": user_id}).scalar()

                cure_message = ""
                if other_overdue_count == 0:
                    # 5. "CURE" THE USER: Set status to 'Current' and clear next_action
                    cure_user_query = text("""
                        UPDATE Users
                        SET 
                            dunning_status_id = :current_status,
                            next_action_due_at = NULL
                        WHERE user_id = :u_id
                    """)
                    conn.execute(cure_user_query, {
                        "current_status": DUNNING_STATUS_CURRENT,
                        "u_id": user_id
                    })
                    cure_message = "Set dunning status to 'Current' and cleared next_action_due_at"
                else:
                    cure_message = f"User still has {other_overdue_count} other overdue invoices."

                # 6. Log this "curing" action
                log_cure_query = text("""
                    INSERT INTO DunningLog (user_id, invoice_id, action_taken, log_timestamp)
                    VALUES (:u_id, :inv_id, 'CUSTOMER_SELF_CURE_PAID_INVOICE', NOW())
                """)
                conn.execute(log_cure_query, {"u_id": user_id, "inv_id": invoice_id})
                
                print(f"\n--- [CUSTOMER API] ---")
                print(f"User {user_id} cured their account.")
                print(f"Paid {amount_to_pay} for invoice {invoice_id}")
                print(cure_message)
                print("--------------------------\n")
                
                return jsonify({
                    "status": "success",
                    "message": f"Payment successful for invoice {invoice_id}. {cure_message}",
                    "paid_invoice_id": invoice_id,
                    "amount_paid": float(amount_to_pay)
                }), 200
                
    except Exception as e:
        print(f"❌ Error in /pay-invoice: {e}")
        return jsonify({"error": "Internal server error"}), 500

@app.route('/subscribe-prepaid', methods=['POST'])
def subscribe_prepaid():
    """
    Simulates a Prepaid user buying a new plan (recharging).
    """
    if not engine:
        return jsonify({"error": "Database not connected"}), 503
        
    data = request.json
    user_id = data.get('user_id')
    plan_sku = data.get('plan_sku') # e.g., "P_199"
    payment_method = data.get('payment_method', 'UPI')
    
    plan_info = PREPAID_PLANS_DB.get(plan_sku)

    if not user_id or not plan_info:
        return jsonify({"error": "Missing user_id or invalid plan_sku"}), 400

    try:
        with engine.connect() as conn:
            with conn.begin(): # Start transaction
                
                # 1. Deactivate any old active prepaid plans
                deactivate_old_query = text("""
                    UPDATE UserSubscriptions sub
                    JOIN Plans p ON sub.plan_id = p.plan_id
                    JOIN PlanClassification pc ON p.classification_id = pc.classification_id
                    SET sub.is_active = FALSE
                    WHERE 
                        sub.primary_user_id = :u_id
                        AND pc.classification_name = 'Prepaid'
                        AND sub.is_active = TRUE
                """)
                conn.execute(deactivate_old_query, {"u_id": user_id})
                
                # 2. Create the new subscription
                start_date = datetime.now()
                end_date = start_date + timedelta(days=plan_info['validity_days'])
                
                insert_sub_query = text("""
                    INSERT INTO UserSubscriptions 
                        (primary_user_id, plan_id, activation_date, expiry_date, is_active, price_at_activation, validity_at_activation)
                    VALUES 
                        (:u_id, :p_id, :start, :end, TRUE, :price, :validity)
                """)
                conn.execute(insert_sub_query, {
                    "u_id": user_id,
                    "p_id": plan_info['plan_id'],
                    "start": start_date,
                    "end": end_date,
                    "price": plan_info['price'],
                    "validity": plan_info['validity_days']
                })
                
                # 3. Create a 'Succeeded' Payment record
                insert_payment_query = text("""
                    INSERT INTO Payments (payment_id, invoice_id, user_id, payment_date, amount, method, status)
                    VALUES (UUID(), NULL, :u_id, NOW(), :amount, :method, 'Succeeded')
                """)
                conn.execute(insert_payment_query, {
                    "u_id": user_id,
                    "amount": plan_info['price'],
                    "method": payment_method
                })
                
                print(f"\n--- [CUSTOMER API] ---")
                print(f"User {user_id} recharged with {plan_sku}.")
                print("--------------------------\n")
                
                return jsonify({
                    "status": "success",
                    "message": f"Recharge with {plan_sku} successful.",
                    "plan_id": plan_info['plan_id'],
                    "expiry_date": end_date.isoformat()
                }), 200

    except Exception as e:
        print(f"❌ Error in /subscribe-prepaid: {e}")
        return jsonify({"error": "Internal server error"}), 500

# --- MAIN EXECUTION ---
if __name__ == "__main__":
    print("Starting Customer 'Curing' API Service...")
    app.run(port=3011, debug=True)

