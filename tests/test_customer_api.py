import pytest
import requests
import os
import mysql.connector
from dotenv import load_dotenv
from datetime import datetime

# --- CONFIGURATION ---
# Base URL for the running CustomerAPI service
BASE_URL = "http://127.0.0.1:3011" 

# Load .env to get DB credentials for verification
# FIX: Load from the current directory (where pytest is run from)
load_dotenv() 

DB_CONFIG = {
    'user': os.getenv('DB_USER', 'root'),
    'password': os.getenv('DB_PASSWORD', 'your_password'),
    'host': os.getenv('DB_HOST', '127.0.0.1'),
    'database': os.getenv('DB_NAME', 'telecom_dunning'),
    'auth_plugin': 'mysql_native_password' 
}

# --- PYTEST FIXTURES ---

@pytest.fixture(scope="module")
def db_connection():
    """A module-level fixture to get a DB connection for our tests."""
    conn = None
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        print("\n✅ Test DB Connection Established.")
        yield conn
    except mysql.connector.Error as err:
        print(f"\n❌ TEST DB CONNECTION FAILED: {err}")
        pytest.fail("Cannot connect to test database.")
    finally:
        if conn and conn.is_connected():
            conn.close()
            print("\n✅ Test DB Connection Closed.")

@pytest.fixture(scope="module")
def overdue_postpaid_user(db_connection):
    """
    Finds a valid Postpaid user who is currently 'Overdue' 
    and has *exactly one* overdue invoice.
    """
    cursor = db_connection.cursor(dictionary=True)
    db_connection.commit() # Refresh view
    
    # This query now finds a user with *exactly one* overdue invoice,
    # ensuring our idempotency test (call #2) will work.
    query = """
        SELECT 
            u.user_id, 
            i.invoice_id, 
            i.total_amount
        FROM Users u
        JOIN Invoices i ON u.user_id = i.user_id
        JOIN DunningStatus ds ON u.dunning_status_id = ds.dunning_status_id
        WHERE 
            i.status = 'Overdue' 
            AND ds.status_name != 'Current'
            AND u.user_id IN (
                -- This subquery finds users with *only one* overdue invoice
                SELECT user_id
                FROM Invoices
                WHERE status = 'Overdue'
                GROUP BY user_id
                HAVING COUNT(invoice_id) = 1
            )
        LIMIT 1;
    """
    cursor.execute(query)
    user = cursor.fetchone()
    cursor.close()
    if not user:
        pytest.fail("FATAL: Could not find any 'Overdue' users with *exactly one* overdue invoice. Re-run data_generation.py.")
    return user

@pytest.fixture(scope="module")
def prepaid_user(db_connection):
    """Finds a valid Prepaid user for testing recharges."""
    cursor = db_connection.cursor(dictionary=True)
    db_connection.commit() # Refresh view
    query = """
        SELECT u.user_id
        FROM Users u
        JOIN UserSubscriptions sub ON u.user_id = sub.primary_user_id
        JOIN Plans p ON sub.plan_id = p.plan_id
        JOIN PlanClassification pc ON p.classification_id = pc.classification_id
        WHERE pc.classification_name = 'Prepaid'
        LIMIT 1;
    """
    cursor.execute(query)
    user = cursor.fetchone()
    cursor.close()
    if not user:
        pytest.fail("FATAL: Could not find any 'Prepaid' users in the database. Re-run data_generation.py.")
    return user

# --- API TEST CASES ---

def test_index_route():
    """Test if the service is running."""
    response = requests.get(f"{BASE_URL}/")
    assert response.status_code == 200
    assert response.json() == {"status": "CustomerAPI is running"}

def test_prepaid_recharge_success(prepaid_user, db_connection):
    """Test the happy path for a prepaid recharge."""
    user_id = prepaid_user['user_id']
    payload = {
        "user_id": user_id,
        "plan_sku": "P_199" # From the hardcoded PREPAID_PLANS_DB
    }
    
    # 1. Call the API
    response = requests.post(f"{BASE_URL}/subscribe-prepaid", json=payload)
    data = response.json()
    
    assert response.status_code == 200
    assert data['status'] == 'success'
    assert "Recharge with P_199 successful" in data['message']
    
    # 2. Verify Database Changes
    cursor = db_connection.cursor(dictionary=True)
    
    # --- FIX: Refresh our connection's view ---
    db_connection.commit()
    
    # Check for the new payment
    cursor.execute("SELECT * FROM Payments WHERE user_id = %s AND amount = 199.00 AND status = 'Succeeded' ORDER BY payment_date DESC LIMIT 1", (user_id,))
    payment = cursor.fetchone()
    assert payment is not None
    assert payment['invoice_id'] is None # Prepaid payments have no invoice
    
    # Check for the new active subscription
    cursor.execute("SELECT * FROM UserSubscriptions WHERE primary_user_id = %s AND plan_id = 2 AND is_active = TRUE ORDER BY activation_date DESC LIMIT 1", (user_id,))
    sub = cursor.fetchone()
    assert sub is not None
    cursor.close()

def test_prepaid_recharge_fail_bad_sku(prepaid_user):
    """Test failure case for a bad plan SKU."""
    payload = {
        "user_id": prepaid_user['user_id'],
        "plan_sku": "P_99999" # Invalid SKU
    }
    response = requests.post(f"{BASE_URL}/subscribe-prepaid", json=payload)
    data = response.json()
    
    assert response.status_code == 400
    assert data == {"error": "Missing user_id or invalid plan_sku"}


# --- THE MOST IMPORTANT TEST: V3 CURE LOGIC ---

def test_postpaid_cure_workflow(overdue_postpaid_user, db_connection):
    """
    Tests the complete V3 curing workflow:
    1. Pay the bill for an overdue user.
    2. Verify the API response.
    3. Verify the database (User status, User next_action_due_at, Invoice status).
    4. Try to pay again and confirm no other invoices are processed.
    """
    user_id = overdue_postpaid_user['user_id']
    invoice_id = overdue_postpaid_user['invoice_id']
    payload = {"user_id": user_id}

    # --- Test 1: The "Cure" Payment ---
    
    # 1. Call the API to pay the bill
    response = requests.post(f"{BASE_URL}/pay-invoice", json=payload)
    data = response.json()
    
    # 2. Assert API Response
    assert response.status_code == 200
    assert data['status'] == 'success'
    assert data['paid_invoice_id'] == invoice_id
    
    # 3. Verify Database Changes (The CRITICAL V3 Part)
    cursor = db_connection.cursor(dictionary=True)
    
    # --- THE FIX ---
    # We must call commit() here to force our test's
    # database connection to refresh its "view" of the
    # database and see the changes just committed by the API.
    db_connection.commit()

    # Check User: Must be 'Current' (ID 1) AND next_action must be NULL
    cursor.execute("SELECT dunning_status_id, next_action_due_at FROM Users WHERE user_id = %s", (user_id,))
    user_status = cursor.fetchone()
    assert user_status['dunning_status_id'] == 1
    assert user_status['next_action_due_at'] is None
    
    # Check Invoice: Must be 'Paid'
    cursor.execute("SELECT status FROM Invoices WHERE invoice_id = %s", (invoice_id,))
    invoice_status = cursor.fetchone()
    assert invoice_status['status'] == 'Paid'
    
    cursor.close()

    # --- Test 2: Idempotency (Try to pay again) ---
    
    # 1. Call the API a second time
    response_2 = requests.post(f"{BASE_URL}/pay-invoice", json=payload)
    data_2 = response_2.json()

    # 2. Assert API Response
    # The API should now find no overdue invoices and report success
    assert response_2.status_code == 200
    assert "No overdue invoices found" in data_2['message']

