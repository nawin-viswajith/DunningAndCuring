@echo off
REM Batch script to create the directory structure for the
REM Intelligent Dunning & Curing System (v2 Architecture)

echo Creating project root directories...

REM Database folder
mkdir database
echo. > database\telecom_dunning_schema.sql
echo -- Your SQL schema (telecom_dunning_schema.sql) goes here. > database\README.md
echo. > database\.gitkeep

REM Data Generation
mkdir data_generation
echo. > data_generation\generate_fake_data.py
echo # Script to generate 3+ years of fake data for all v4 schema tables. > data_generation\README.md
echo. > data_generation\__init__.py

REM Machine Learning Model
mkdir ml_model
echo. > ml_model\train_model.py
echo. > ml_model\predict.py
echo # Scripts for training (train_model.py) and serving (predict.py) the churn/RFM model. > ml_model\README.md
echo. > ml_model\__init__.py
mkdir ml_model\notebooks
echo. > ml_model\notebooks\.gitkeep
mkdir ml_model\trained_models
echo # Trained .joblib models will be saved here. > ml_model\trained_models\README.md

REM Documentation
mkdir docs
echo # Project documentation, architecture diagrams, and business rules. > docs\README.md
echo. > docs\architecture_v2.md

REM Common libraries (if any)
mkdir common
echo. > common\__init__.py
echo # Shared Python utilities, e.g., database connectors, logging config. > common\README.md

REM --- Microservices ---
echo Creating microservice directories...

REM 1. Customer API (The "Curing" Service)
mkdir src\customer_api
echo. > src\customer_api\main.py
echo. > src\customer_api\__init__.py
echo. > src\customer_api\requirements.txt
echo # FastAPI/Flask app for customer self-service (Pay Invoice, Subscribe). > src\customer_api\README.md

REM 2. Webhook Ingestor
mkdir src\webhook_ingestor
echo. > src\webhook_ingestor\main.py
echo. > src\webhook_ingestor\__init__.py
echo. > src\webhook_ingestor\requirements.txt
echo # Listens for payment gateway webhooks (e.g., payment_failed). > src\webhook_ingestor\README.md

REM 3. Customer Profile Service (The "AI Brain")
mkdir src\customer_profile_service
echo. > src\customer_profile_service\main.py
echo. > src\customer_profile_service\__init__.py
echo. > src\customer_profile_service\requirements.txt
echo # Serves the ML model. Takes a customer_id, returns a profile. > src\customer_profile_service\README.md

REM 4. Dunning Policy Engine (The "Business Brain")
mkdir src\dunning_policy_engine
echo. > src\dunning_policy_engine\main.py
echo. > src\dunning_policy_engine\__init__.py
echo. > src\dunning_policy_engine\requirements.txt
echo # Takes a customer profile, returns a list of actions based on if-else rules. > src\dunning_policy_engine\README.md

REM 5. Dunning Scheduler (Postpaid Worker)
mkdir src\dunning_scheduler
echo. > src\dunning_scheduler\main.py
echo. > src\dunning_scheduler\__init__.py
echo. > src\dunning_scheduler\requirements.txt
echo # Postpaid worker. Finds jobs in DunningStatus, calls Policy Engine, executes actions. > src\dunning_scheduler\README.md

REM 6. Prepaid Reminder Service (Prepaid Worker)
mkdir src\prepaid_reminder_service
echo. > src\prepaid_reminder_service\main.py
echo. > src\prepaid_reminder_service\__init__.py
echo. > src\prepaid_reminder_service\requirements.txt
echo # Prepaid worker. Finds expiring subscriptions and sends reminders. > src\prepaid_reminder_service\README.md

REM 7. Notification Service
mkdir src\notification_service
echo. > src\notification_service\main.py
echo. > src\notification_service\__init__.py
echo. > src\notification_service\requirements.txt
echo # Central service to send SMS, Email, Push Notifications. > src\notification_service\README.md

REM --- Frontend ---
echo Creating frontend directory...
mkdir frontend\admin_dashboard
echo. > frontend\admin_dashboard\index.html
echo. > frontend\admin_dashboard\main.js
echo. > frontend\admin_dashboard\styles.css
echo # React/Vue/HTML for the admin dashboard. > frontend\admin_dashboard\README.md

echo.
echo Project directory structure created successfully!
echo You can copy your telecom_dunning_schema.sql into the 'database' folder.
pause
