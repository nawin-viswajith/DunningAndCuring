import pytest
import requests
import os
import mysql.connector
from dotenv import load_dotenv
import uuid

# --- CONFIGURATION ---
BASE_URL = "http://127.0.0.1:3012" # Port for WebhookIngestor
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

@pytest.fixture(scope="function") # Use function scope to get a fresh user each time
def paid_postpaid_invoice(db_connection):
    """
    Finds a Postpaid user with a 'Paid' invoice, who is 'Current'.
    This is the perfect "victim" to test a new payment failure on.
    """
    cursor = db_connection.cursor(dictionary=True)
    db_connection.commit() # Refresh view
    
    query = """
        SELECT 
            u.user_id, 
            i.invoice_id, 
            i.total_amount
        FROM Users u
        JOIN Invoices i ON u.user_id = i.user_id
        JOIN DunningStatus ds ON u.dunning_status_id = ds.dunning_status_id
        WHERE 
            i.status = 'Paid' 
            AND ds.status_name = 'Current'
        LIMIT 1;
    """
    cursor.execute(query)
    user = cursor.fetchone()
    cursor.close()
    if not user:
        pytest.fail("FATAL: Could not find any 'Paid' invoices for 'Current' users to test a webhook. Re-run data_generation.py.")
    return user

# --- API TEST CASES ---

def test_index_route():
    """Test if the service is running."""
    response = requests.get(f"{BASE_URL}/")
    assert response.status_code == 200
    assert response.json() == {"status": "WebhookIngestor is running"}

def test_webhook_ignored_wrong_event():
    """Test that the service correctly ignores events it doesn't care about."""
    payload = {
        "type": "invoice.payment_succeeded",
        "data": { "object": {} }
    }
    response = requests.post(f"{BASE_URL}/stripe-webhook", json=payload)
    data = response.json()
    
    assert response.status_code == 200
    assert data['status'] == 'event_received_but_ignored'

def test_webhook_starts_dunning_workflow(paid_postpaid_invoice, db_connection):
    """
    Tests the complete V3 "start dunning" workflow:
    1. Send a 'invoice.payment_failed' webhook.
    2. Verify the API response.
    3. Verify the database (User status, User next_action_due_at, Invoice status, Payment status).
    """
    user_id = paid_postpaid_invoice['user_id']
    invoice_id = paid_postpaid_invoice['invoice_id']
    amount = paid_postpaid_invoice['total_amount']

    # 1. Build and send the webhook payload
    payload = {
        "type": "invoice.payment_failed",
        "data": {
            "object": {
                "invoice_id": invoice_id,
                "user_id": user_id,
                "amount_due": float(amount),
                "failure_reason": "test_suite: Insufficient funds"
            }
        }
    }
    
    response = requests.post(f"{BASE_URL}/stripe-webhook", json=payload)
    data = response.json()

    # 2. Assert API Response
    assert response.status_code == 200
    assert data['status'] == 'success'

    # 3. Verify Database Changes (The CRITICAL V3 Part)
    cursor = db_connection.cursor(dictionary=True)
    db_connection.commit() # Refresh our connection's view

    # Check User: Must be 'GracePeriod' (ID 2) AND next_action must be NOT NULL
    cursor.execute("SELECT dunning_status_id, next_action_due_at FROM Users WHERE user_id = %s", (user_id,))
    user_status = cursor.fetchone()
    assert user_status['dunning_status_id'] == 2 # 2 = GracePeriod
    assert user_status['next_action_due_at'] is not None
    
    # Check Invoice: Must be 'Overdue'
    cursor.execute("SELECT status FROM Invoices WHERE invoice_id = %s", (invoice_id,))
    invoice_status = cursor.fetchone()
    assert invoice_status['status'] == 'Overdue'

    # Check Payment: Must have a new 'Failed' payment
    cursor.execute("SELECT * FROM Payments WHERE invoice_id = %s AND status = 'Failed'", (invoice_id,))
    payment = cursor.fetchone()
    assert payment is not None
    assert payment['gateway_transaction_id'] == "test_suite: Insufficient funds"
    
    cursor.close()
