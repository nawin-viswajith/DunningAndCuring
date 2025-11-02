import pytest
import requests
import os
import mysql.connector
from dotenv import load_dotenv
import uuid

# --- CONFIGURATION ---
BASE_URL = "http://127.0.0.1:3008" # Port for CustomerProfileService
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
def postpaid_user(db_connection):
    """Finds a valid Postpaid user for testing."""
    cursor = db_connection.cursor(dictionary=True)
    db_connection.commit() # Refresh view
    query = """
        SELECT u.user_id
        FROM Users u
        JOIN UserSubscriptions sub ON u.user_id = sub.primary_user_id
        JOIN Plans p ON sub.plan_id = p.plan_id
        JOIN PlanClassification pc ON p.classification_id = pc.classification_id
        WHERE pc.classification_name = 'Postpaid'
        LIMIT 1;
    """
    cursor.execute(query)
    user = cursor.fetchone()
    cursor.close()
    if not user:
        pytest.fail("FATAL: Could not find any 'Postpaid' users in the database. Re-run data_generation.py.")
    return user

@pytest.fixture(scope="module")
def prepaid_user(db_connection):
    """Finds a valid Prepaid user for testing."""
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
    assert response.json() == {"status": "CustomerProfileService is running"}

def test_profile_for_prepaid_user(prepaid_user):
    """
    SAD PATH TEST:
    Test that the service correctly returns a 404 for a Prepaid user.
    """
    user_id = prepaid_user['user_id']
    response = requests.get(f"{BASE_URL}/profile/{user_id}")
    data = response.json()
    
    assert response.status_code == 404
    assert "not found or is not a Postpaid/Corporate customer" in data['error']

def test_profile_for_postpaid_user(postpaid_user):
    """
    HAPPY PATH TEST:
    Test that the service returns a full, valid profile for a Postpaid user.
    """
    user_id = postpaid_user['user_id']
    response = requests.get(f"{BASE_URL}/profile/{user_id}")
    data = response.json()

    # 1. Check response status and basic structure
    assert response.status_code == 200
    assert data['user_id'] == user_id
    assert 'is_high_risk' in data
    assert 'risk_probability' in data
    assert 'current_dunning_status' in data
    assert 'features' in data

    # 2. Check that all features are present
    features = data['features']
    assert 'total_lifetime_value' in features
    assert 'avg_invoice_amount' in features
    assert 'total_invoices' in features
    assert 'on_time_payment_percentage' in features
    assert 'days_since_join' in features
    assert 'days_since_last_payment' in features
    assert 'failed_payment_attempts' in features
