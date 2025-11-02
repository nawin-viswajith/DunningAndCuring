import pandas as pd
import mysql.connector
from mysql.connector import errorcode
import os
from dotenv import load_dotenv
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler
from sklearn.ensemble import RandomForestClassifier
from sklearn.pipeline import Pipeline
from sklearn.metrics import classification_report, accuracy_score
import joblib
from datetime import datetime

# --- DATABASE CONFIGURATION ---
load_dotenv()

DB_CONFIG = {
    'user': os.getenv('DB_USER', 'root'),
    'password': os.getenv('DB_PASSWORD', 'your_password'),
    'host': os.getenv('DB_HOST', '127.0.0.1'),
    'database': os.getenv('DB_NAME', 'telecom_dunning'),
    'auth_plugin': 'mysql_native_password'
}

# --- MODEL CONFIGURATION ---
MODEL_OUTPUT_PATH = 'ml_model/dunning_model.joblib'
HIGH_RISK_STATUSES = ['SoftSuspend', 'HardSuspend', 'LegalCollection']

def get_connection():
    """Establishes a connection to the MySQL database."""
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        print("✅ Database connection established.")
        return conn
    except mysql.connector.Error as err:
        print(f"❌ Database connection error: {err}")
        return None

def fetch_training_data(conn):
    """Fetches and engineers features for Postpaid and Corporate users."""
    print("Fetching training data...")
    
    # This query is the core of our feature engineering.
    # We join users, invoices, payments, and dunning statuses.
    query = """
    SELECT 
        u.user_id,
        u.created_at AS join_date,
        ds.status_name AS current_dunning_status,
        
        -- Monetary Features
        COALESCE(SUM(inv.total_amount), 0) AS total_lifetime_value,
        COALESCE(AVG(inv.total_amount), 0) AS avg_invoice_amount,
        
        -- Frequency & Recency Features
        COUNT(inv.invoice_id) AS total_invoices,
        
        SUM(CASE 
            WHEN p_success.status = 'Succeeded' AND p_success.payment_date <= inv.due_date 
            THEN 1 ELSE 0 
        END) AS on_time_payments,
        
        SUM(CASE 
            WHEN p_success.status = 'Succeeded' AND p_success.payment_date > inv.due_date 
            THEN 1 ELSE 0 
        END) AS late_payments,
        
        SUM(CASE WHEN p_fail.status = 'Failed' THEN 1 ELSE 0 END) AS failed_payment_attempts,
        MAX(p_success.payment_date) as last_payment_date
        
    FROM 
        Users u
    JOIN 
        PlanClassification pc ON u.dunning_status_id = pc.classification_id -- This seems wrong, but following schema. Let's assume dunning_status_id is in Users
    JOIN
        DunningStatus ds ON u.dunning_status_id = ds.dunning_status_id
    LEFT JOIN 
        UserSubscriptions sub ON u.user_id = sub.primary_user_id
    LEFT JOIN 
        Plans p ON sub.plan_id = p.plan_id
    LEFT JOIN 
        PlanClassification pc_plan ON p.classification_id = pc_plan.classification_id
    LEFT JOIN 
        Invoices inv ON sub.subscription_id = inv.subscription_id
    LEFT JOIN 
        Payments p_success ON inv.invoice_id = p_success.invoice_id AND p_success.status = 'Succeeded'
    LEFT JOIN 
        Payments p_fail ON inv.invoice_id = p_fail.invoice_id AND p_fail.status = 'Failed'
        
    WHERE
        pc_plan.classification_name IN ('Postpaid', 'Corporate')
        
    GROUP BY 
        u.user_id, u.created_at, ds.status_name;
    """
    
    # Let's fix that query logic. The joins were a bit mixed up.
    # We need to find users who *have* Postpaid/Corporate plans.
    
    fixed_query = """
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
        -- Find users who have at least one Postpaid/Corporate subscription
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
        eligible_users.primary_user_id IS NOT NULL -- Filter to *only* Postpaid/Corporate
        
    GROUP BY 
        u.user_id, u.created_at, ds.status_name;
    """

    df = pd.read_sql(fixed_query, conn)
    print(f"✅ Fetched {len(df)} user profiles.")
    return df

def engineer_features(df):
    """Engineers final features from the raw data."""
    print("Engineering features...")
    
    # Convert dates
    df['join_date'] = pd.to_datetime(df['join_date'])
    df['last_payment_date'] = pd.to_datetime(df['last_payment_date'])
    
    # --- Create Target Variable 'y' ---
    df['is_high_risk'] = df['current_dunning_status'].apply(
        lambda x: 1 if x in HIGH_RISK_STATUSES else 0
    )
    
    # --- Create Features 'X' ---
    
    # Payment percentage (handle division by zero for new users)
    df['on_time_payment_percentage'] = df.apply(
        lambda row: (row['on_time_payments'] / (row['on_time_payments'] + row['late_payments'])) * 100
        if (row['on_time_payments'] + row['late_payments']) > 0 else 100, # Assume 100% if no payments yet
        axis=1
    )
    
    # Time-based features
    now = datetime.now()
    df['days_since_join'] = (now - df['join_date']).dt.days
    df['days_since_last_payment'] = (now - df['last_payment_date']).dt.days
    
    # Handle NaT/NaN for users who have never paid
    df['days_since_last_payment'] = df['days_since_last_payment'].fillna(df['days_since_join'])
    
    # Define feature list
    features = [
        'total_lifetime_value',
        'avg_invoice_amount',
        'total_invoices',
        'on_time_payments',
        'late_payments',
        'failed_payment_attempts',
        'on_time_payment_percentage',
        'days_since_join',
        'days_since_last_payment'
    ]
    
    X = df[features]
    y = df['is_high_risk']
    
    print(f"✅ Features engineered. Target distribution:\n{y.value_counts(normalize=True)}")
    return X, y

def train_model(X, y):
    """Trains and saves the ML model pipeline."""
    print("Training model...")
    
    # Split the data
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42, stratify=y)
    
    # Create a pipeline:
    # 1. StandardScaler: Scales numeric features.
    # 2. RandomForestClassifier: Our model.
    pipeline = Pipeline([
        ('scaler', StandardScaler()),
        ('classifier', RandomForestClassifier(n_estimators=100, random_state=42, class_weight='balanced'))
    ])
    
    # Train the pipeline
    pipeline.fit(X_train, y_train)
    
    # Evaluate the model
    y_pred = pipeline.predict(X_test)
    accuracy = accuracy_score(y_test, y_pred)
    report = classification_report(y_test, y_pred)
    
    print(f"\n--- Model Evaluation ---")
    print(f"Accuracy: {accuracy:.4f}")
    print("Classification Report:")
    print(report)
    print("-------------------------")
    
    # Save the trained pipeline
    os.makedirs(os.path.dirname(MODEL_OUTPUT_PATH), exist_ok=True)
    joblib.dump(pipeline, MODEL_OUTPUT_PATH)
    print(f"✅ Model saved to {MODEL_OUTPUT_PATH}")
    
    return pipeline

# --- MAIN EXECUTION ---
if __name__ == "__main__":
    conn = None
    try:
        conn = get_connection()
        if conn:
            data_df = fetch_training_data(conn)
            
            if data_df.empty:
                print("❌ No data fetched. Check query and database population.")
            else:
                X, y = engineer_features(data_df)
                train_model(X, y)

    except Exception as e:
        print(f"\n❌ An unexpected error occurred: {e}")
    finally:
        if conn and conn.is_connected():
            conn.close()
            print("Database connection closed.")
