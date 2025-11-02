import os
import requests
import pytest
import mysql.connector
from dotenv import load_dotenv

# --- CONFIGURATION ---
# Load .env from the root folder
load_dotenv()

# We need a direct DB connection to find users
DB_CONFIG = {
    'user': os.getenv('DB_USER', 'root'),
    'password': os.getenv('DB_PASSWORD', 'your_password'),
    'host': os.getenv('DB_HOST', '127.0.0.1'),
    'database': os.getenv('DB_NAME', 'telecom_dunning'),
    'auth_plugin': 'mysql_native_password'
}
BASE_URL = "http://127.0.0.1:3010" # NotificationService Port

# --- Fixtures ---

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
def valid_user(db_connection):
    """Finds a valid user from the DB."""
    cursor = db_connection.cursor(dictionary=True)
    cursor.execute("SELECT user_id, name, email_id, phone_number FROM Users LIMIT 1")
    user = cursor.fetchone()
    cursor.close()
    assert user is not None, "No users found in database. Run data generation."
    return user

# --- TESTS ---

def test_index_route():
    """Test if the service is running."""
    response = requests.get(f"{BASE_URL}/")
    assert response.status_code == 200
    assert response.json()['status'] == "NotificationService is running"

def test_send_sms_notification_success(valid_user):
    """Tests the 'happy path' for sending a valid SMS."""
    payload = {
        "user_id": valid_user['user_id'],
        "template_name": "SEND_SMS_STERN"
    }
    response = requests.post(f"{BASE_URL}/send-notification", json=payload)
    data = response.json()
    
    assert response.status_code == 200
    assert data['status'] == 'success'
    assert data['sent_payload']['provider'] == 'Twilio'
    assert data['sent_payload']['to_number'] == valid_user['phone_number']
    assert "payment is overdue" in data['sent_payload']['body']

def test_send_email_notification_success(valid_user):
    """Tests the 'happy path' for sending a valid Email."""
    payload = {
        "user_id": valid_user['user_id'],
        "template_name": "SEND_EMAIL_STERN"
    }
    response = requests.post(f"{BASE_URL}/send-notification", json=payload)
    data = response.json()
    
    assert response.status_code == 200
    assert data['status'] == 'success'
    assert data['sent_payload']['provider'] == 'SendGrid'
    assert data['sent_payload']['to_email'] == valid_user['email_id']
    assert "Subject: URGENT" in data['sent_payload']['subject']

def test_send_unknown_channel(valid_user):
    """Tests that a provisioning action is gracefully ignored (not sent)."""
    payload = {
        "user_id": valid_user['user_id'],
        "template_name": "THROTTLE_SERVICE_1MBPS" # Not an SMS/Email
    }
    response = requests.post(f"{BASE_URL}/send-notification", json=payload)
    data = response.json()
    
    assert response.status_code == 200
    assert data['status'] == 'warn'
    assert data['message'] == 'Unknown channel'

def test_bad_request_missing_data():
    """Tests the 400 error if data is missing."""
    payload = {"user_id": "some-user-id"} # Missing template_name
    response = requests.post(f"{BASE_URL}/send-notification", json=payload)
    data = response.json()
    
    assert response.status_code == 400
    assert "Missing user_id or template_name" in data['error']

def test_user_not_found_404():
    """Tests the 404 error if the user_id does not exist."""
    payload = {
        "user_id": "a-fake-user-id-that-does-not-exist",
        "template_name": "SEND_SMS_STERN"
    }
    response = requests.post(f"{BASE_URL}/send-notification", json=payload)
    data = response.json()
    
    assert response.status_code == 404
    assert "User not found" in data['error']
