import pandas as pd
import mysql.connector
from mysql.connector import errorcode
import os
from dotenv import load_dotenv
import joblib
from datetime import datetime
from flask import Flask, jsonify
from flask_cors import CORS  # <-- 1. Import CORS
from sqlalchemy import create_engine, text

# --- CONFIGURATION & MODEL LOADING ---
load_dotenv(dotenv_path='../../.env') # Load .env from the root folder

# Build the SQLAlchemy Connection String
DB_USER = os.getenv('DB_USER', 'root')
DB_PASS = os.getenv('DB_PASSWORD', 'your_password')
DB_HOST = os.getenv('DB_HOST', '127.0.0.1')
DB_NAME = os.getenv('DB_NAME', 'telecom_dunning')

DATABASE_URL = f"mysql+mysqlconnector://{DB_USER}:{DB_PASS}@{DB_HOST}/{DB_NAME}"

# --- MODEL CONFIGURATION ---
MODEL_PATH = '../../ml_model/dunning_model.joblib'
HIGH_RISK_STATUSES = ['SoftSuspend', 'HardSuspend', 'LegalCollection']
FEATURES = [
    'total_lifetime_value', 'avg_invoice_amount', 'total_invoices',
    'on_time_payments', 'late_payments', 'failed_payment_attempts',
    'on_time_payment_percentage', 'days_since_join', 'days_since_last_payment'
]

# --- CREATE DB ENGINE (CONNECTION POOL) ON STARTUP ---
try:
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    print(f"✅ SQLAlchemy Connection Pool established.")
except Exception as e:
    print(f"❌ CRITICAL: Failed to create SQLAlchemy engine: {e}")
    engine = None

# --- LOAD MODEL ON STARTUP ---
try:
    model_pipeline = joblib.load(MODEL_PATH)
    print(f"✅ Model loaded successfully from {MODEL_PATH}")
except FileNotFoundError:
    print(f"❌ CRITICAL: Model file not found at {MODEL_PATH}")
    model_pipeline = None
except Exception as e:
    print(f"❌ CRITICAL: Error loading model: {e}")
    model_pipeline = None

# --- DATABASE & FEATURE HELPERS ---

def fetch_user_data(conn, user_id):
    """Fetches and engineers features for a SINGLE user."""
    
    query = """
    SELECT 
        u.user_id,
        u.created_at AS join_date,
        ds.status_name AS current_dunning_status,
        
        -- Monetary Features
        COALESCE(SUM(inv.total_amount), 0) AS total_lifetime_value,
        COALESCE(AVG(inv.total_amount), 0) AS avg_invoice_amount,
        
        -- Frequency & Recency Features
        COUNT(DISTINCT inv.invoice_id) AS total_invoices,
        
        SUM(CASE 
            WHEN p_paid.status = 'Succeeded' AND p_paid.payment_date <= inv.due_date 
            THEN 1 ELSE 0 
        END) AS on_time_payments,
        
        SUM(CASE 
            WHEN p_paid.status = 'Succeeded' AND p_paid.payment_date > inv.due_date 
            THEN 1 ELSE 0 
        END) AS late_payments,
        
        (SELECT COUNT(*) FROM Payments p_fail 
         WHERE p_fail.user_id = u.user_id AND p_fail.status = 'Failed') AS failed_payment_attempts,
         
        MAX(p_paid.payment_date) as last_payment_date

    FROM 
        Users u
    JOIN 
        DunningStatus ds ON u.dunning_status_id = ds.dunning_status_id
    LEFT JOIN 
        (SELECT DISTINCT primary_user_id FROM UserSubscriptions sub
         JOIN Plans p ON sub.plan_id = p.plan_id
         JOIN PlanClassification pc ON p.classification_id = pc.classification_id
         WHERE pc.classification_name IN ('Postpaid', 'Corporate')) AS eligible_users
        ON u.user_id = eligible_users.primary_user_id
    LEFT JOIN
        Invoices inv ON u.user_id = inv.user_id
    LEFT JOIN 
        Payments p_paid ON inv.invoice_id = p_paid.invoice_id AND p_paid.status = 'Succeeded'
        
    WHERE 
        eligible_users.primary_user_id IS NOT NULL
        AND u.user_id = :user_id 
        
    GROUP BY 
        u.user_id, u.created_at, ds.status_name;
    """
    
    sql_query = text(query)
    df = pd.read_sql(sql_query, conn, params={"user_id": user_id})
    
    if df.empty:
        return None 
        
    return df

def engineer_features(df):
    """
    Engineers the final features from the raw data.
    This MUST match the logic from train_model.py
    """
    # Convert dates
    df['join_date'] = pd.to_datetime(df['join_date'])
    df['last_payment_date'] = pd.to_datetime(df['last_payment_date'])
    
    # Payment percentage
    df['on_time_payment_percentage'] = df.apply(
        lambda row: (row['on_time_payments'] / (row['on_time_payments'] + row['late_payments'])) * 100
        if (row['on_time_payments'] + row['late_payments']) > 0 else 100,
        axis=1
    )
    
    # Time-based features
    now = datetime.now()
    df['days_since_join'] = (now - df['join_date']).dt.days
    df['days_since_last_payment'] = (now - df['last_payment_date']).dt.days
    
    # Handle NaT/NaN for users who have never paid
    df['days_since_last_payment'] = df['days_since_last_payment'].fillna(df['days_since_join'])
    
    # Ensure all features are present
    X = df[FEATURES]
    return X, df.iloc[0].to_dict() # Return features for model, and all data for JSON

# --- FLASK API DEFINITION ---
app = Flask(__name__)
CORS(app) # <-- 2. Apply CORS to the entire app

@app.route('/', methods=['GET']) # <-- 3. The index route we added for testing
def index():
    return jsonify({"status": "CustomerProfileService is running"}), 200

@app.route('/profile/<string:user_id>', methods=['GET'])
def get_user_profile(user_id):
    """
    Generates a real-time risk profile for a given user.
    """
    if not model_pipeline:
        return jsonify({"error": "Model not loaded"}), 500
    if not engine:
        return jsonify({"error": "Database engine not initialized"}), 500

    try:
        with engine.connect() as conn:
            
            # 1. Fetch user data from DB
            raw_data_df = fetch_user_data(conn, user_id)
            
            if raw_data_df is None:
                return jsonify({"error": f"User '{user_id}' not found or is not a Postpaid/Corporate customer"}), 404
                
            # 2. Engineer features (must match training)
            features_df, all_data = engineer_features(raw_data_df)
            
            # 3. Make prediction
            prediction = model_pipeline.predict(features_df)
            probabilities = model_pipeline.predict_proba(features_df)
            
            is_high_risk = int(prediction[0])
            risk_probability = float(probabilities[0][1])

            # 4. Return the complete profile
            profile = {
                "user_id": user_id,
                "is_high_risk": is_high_risk,
                "risk_probability": round(risk_probability, 4),
                "current_dunning_status": all_data.get('current_dunning_status'),
                "features": {
                    "total_lifetime_value": float(all_data.get('total_lifetime_value')),
                    "avg_invoice_amount": float(all_data.get('avg_invoice_amount')),
                    "total_invoices": int(all_data.get('total_invoices', 0)),
                    "on_time_payment_percentage": round(all_data.get('on_time_payment_percentage'), 2),
                    "days_since_join": int(all_data.get('days_since_join', 0)),
                    "days_since_last_payment": int(all_data.get('days_since_last_payment', 0)),
                    "failed_payment_attempts": int(all_data.get('failed_payment_attempts', 0))
                }
            }
            
            return jsonify(profile)

    except Exception as e:
        print(f"❌ Error during prediction for user {user_id}: {e}")
        return jsonify({"error": f"An internal error occurred: {e}"}), 500

# --- MAIN EXECUTION ---
if __name__ == "__main__":
    print("Starting Customer Profile Service...")
    # Run on port 3008
    app.run(port=3008, debug=True)

