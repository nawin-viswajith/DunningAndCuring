import os
from flask import Flask, request, jsonify

app = Flask(__name__)

# This is the "Business Brain" - a simple, hardcoded policy matrix.
# In a real system, this could be a database table or a rules engine.

# --- V3 Policy: Now includes 'next_action_wait_days' ---
# This tells the scheduler how long to "sleep" this user for.
DUNNING_POLICIES = {
    "GracePeriod": {
        "risk_lt_0.5": {
            "actions": ["SEND_SMS_GENTLE", "SEND_EMAIL_GENTLE"],
            "next_action_wait_days": 5 # Wait 5 days before next check
        },
        "risk_gt_0.5": {
            "actions": ["SEND_SMS_GENTLE", "SEND_EMAIL_GENTLE", "SEND_PUSH_GENTLE"],
            "next_action_wait_days": 3 # High risk, check sooner
        }
    },
    "SoftSuspend": {
        "risk_lt_0.5": {
            "actions": ["SEND_SMS_STERN", "SEND_EMAIL_STERN", "THROTTLE_SERVICE_5MBPS"],
            "next_action_wait_days": 7 # Low risk, give them a week
        },
        "risk_gt_0.5": {
            "actions": ["SEND_SMS_STERN", "SEND_EMAIL_STERN", "SEND_PUSH_STERN", "THROTTLE_SERVICE_1MBPS"],
            "next_action_wait_days": 3 # High risk, check again soon
        }
    },
    "HardSuspend": {
        "risk_lt_0.5": {
            "actions": ["SEND_SMS_FINAL", "SEND_EMAIL_FINAL", "SUSPEND_SERVICE"],
            "next_action_wait_days": 10 # Give them 10 days to pay
        },
        "risk_gt_0.5": {
            "actions": ["SEND_SMS_FINAL", "SEND_EMAIL_FINAL", "SUSPEND_SERVICE", "FLAG_FOR_LEGAL_REVIEW"],
            "next_action_wait_days": 5 # High risk, check for payment again in 5 days
        }
    },
    "LegalCollection": {
         "default": {
            "actions": ["SEND_TO_COLLECTIONS_AGENCY"],
            "next_action_wait_days": 30 # Only check this account once a month
        }
    },
    "Current": {
         "default": {
            "actions": [], # No actions needed
            "next_action_wait_days": 999 # Effectively, sleep forever (until next webhook)
        }
    }
}


@app.route('/', methods=['GET'])
def index():
    return jsonify({"status": "DunningPolicyEngine is running"}), 200

@app.route('/get-policy', methods=['POST'])
def get_policy():
    """
    Takes a customer profile and returns a list of dunning actions.
    """
    try:
        profile = request.json
        
        user_id = profile.get('user_id')
        status = profile.get('current_dunning_status')
        risk_prob = profile.get('risk_probability', 0) # Default to 0 risk
        
        if not user_id or not status:
            return jsonify({"error": "Missing user_id or current_dunning_status"}), 400
            
        # --- Policy Logic ---
        policy_group = DUNNING_POLICIES.get(status)
        
        if not policy_group:
            return jsonify({"error": f"No policy found for status: {status}"}), 404
        
        policy = None
        if "default" in policy_group:
            policy = policy_group["default"]
        elif risk_prob > 0.5:
            policy = policy_group.get("risk_gt_0.5")
        else:
            policy = policy_group.get("risk_lt_0.5")
            
        if not policy:
             return jsonify({"error": f"No sub-policy found for status {status} and risk {risk_prob}"}), 404

        # --- V3 RESPONSE: Includes wait time ---
        response = {
            "user_id": user_id,
            "policy_actions": policy.get("actions", []),
            "next_action_wait_days": policy.get("next_action_wait_days", 7) # Default 7 day wait
        }
        
        return jsonify(response), 200
        
    except Exception as e:
        print(f"❌ Error in /get-policy: {e}")
        return jsonify({"error": "Internal server error"}), 500

if __name__ == "__main__":
    print("Starting Dunning Policy Engine (V3)...")
    # Run on port 3009
    app.run(port=3009, debug=True)

