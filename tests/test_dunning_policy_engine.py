import pytest
import requests
import os
import mysql.connector
from dotenv import load_dotenv

# --- CONFIGURATION ---
BASE_URL = "http://127.0.0.1:3009" # Port for DunningPolicyEngine
load_dotenv() 

# --- DUMMY TEST DATA (Simulating the output from CustomerProfileService) ---

# A low-risk user in GracePeriod
PROFILE_LOW_RISK = {
  "user_id": "user-low-risk-123",
  "is_high_risk": 0,
  "risk_probability": 0.25,
  "current_dunning_status": "GracePeriod",
  "features": { "total_lifetime_value": 5000 }
}

# A high-risk user in SoftSuspend
PROFILE_HIGH_RISK = {
  "user_id": "user-high-risk-456",
  "is_high_risk": 1,
  "risk_probability": 0.85,
  "current_dunning_status": "SoftSuspend",
  "features": { "total_lifetime_value": 1000 }
}

# A user in LegalCollection (should use the 'default' policy)
PROFILE_LEGAL = {
  "user_id": "user-legal-789",
  "is_high_risk": 1,
  "risk_probability": 0.99,
  "current_dunning_status": "LegalCollection",
  "features": { "total_lifetime_value": 2000 }
}

# --- API TEST CASES ---

def test_index_route():
    """Test if the service is running."""
    response = requests.get(f"{BASE_URL}/")
    assert response.status_code == 200
    assert response.json() == {"status": "DunningPolicyEngine is running"}

def test_missing_data_400_error():
    """Test that the service correctly returns a 400 if data is missing."""
    # Payload is missing 'current_dunning_status'
    payload = { "user_id": "123", "risk_probability": 0.1 }
    response = requests.post(f"{BASE_URL}/get-policy", json=payload)
    data = response.json()
    
    assert response.status_code == 400
    assert data['error'] == "Missing user_id or current_dunning_status"

def test_policy_for_low_risk_user():
    """
    HAPPY PATH (LOW RISK):
    Test that a low-risk user gets the correct 'risk_lt_0.5' policy.
    """
    response = requests.post(f"{BASE_URL}/get-policy", json=PROFILE_LOW_RISK)
    data = response.json()

    # 1. Check response status and basic structure
    assert response.status_code == 200
    assert data['user_id'] == PROFILE_LOW_RISK['user_id']
    
    # 2. Check V3-specific logic
    assert data['next_action_wait_days'] == 5 # From our policy for GracePeriod, low risk
    assert "SEND_SMS_GENTLE" in data['policy_actions']

def test_policy_for_high_risk_user():
    """
    HAPPY PATH (HIGH RISK):
    Test that a high-risk user gets the correct 'risk_gt_0.5' policy.
    """
    response = requests.post(f"{BASE_URL}/get-policy", json=PROFILE_HIGH_RISK)
    data = response.json()

    # 1. Check response status and basic structure
    assert response.status_code == 200
    assert data['user_id'] == PROFILE_HIGH_RISK['user_id']
    
    # 2. Check V3-specific logic
    assert data['next_action_wait_days'] == 3 # From our policy for SoftSuspend, high risk
    assert "THROTTLE_SERVICE_1MBPS" in data['policy_actions']

def test_policy_for_default_case():
    """
    HAPPY PATH (DEFAULT):
    Test that a user in 'LegalCollection' gets the 'default' policy.
    """
    response = requests.post(f"{BASE_URL}/get-policy", json=PROFILE_LEGAL)
    data = response.json()

    # 1. Check response status and basic structure
    assert response.status_code == 200
    assert data['user_id'] == PROFILE_LEGAL['user_id']
    
    # 2. Check V3-specific logic
    assert data['next_action_wait_days'] == 30 # From our policy for LegalCollection
    assert "SEND_TO_COLLECTIONS_AGENCY" in data['policy_actions']
