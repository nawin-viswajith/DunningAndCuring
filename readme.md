# Intelligent Dunning & Curing System (V3)

A production-grade microservice backend for an intelligent telecommunications dunning system. Built on an event-driven, state-aware architecture for efficiency and low cost. It identifies high-risk overdue customers, runs them through an AI-powered policy engine, executes dunning actions (notifications, throttling), and provides a "curing" API for payments to exit the workflow.

## System architecture

The system consists of 7 microservices and 2 worker scripts:

- **WebhookIngestor** (Port 3012) — front door; listens for `payment_failed` webhooks and starts dunning.
- **CustomerProfileService** (Port 3008) — AI Brain; loads trained ML model (`.joblib`) and returns risk profiles.
- **DunningPolicyEngine** (Port 3009) — Business Brain; returns actions and wait times (e.g., `["SEND_SMS_STERN"]`, `wait_days: 3`).
- **DunningScheduler** (Worker) — Postpaid worker; polls DB for due users and orchestrates Profile → Policy → Action.
- **PrepaidReminderService** (Worker) — Prepaid worker; finds prepaid users with expiring plans and calls NotificationService.
- **NotificationService** (Port 3010) — Messenger; receives action requests (e.g., `SEND_SMS_STERN`) and simulates vendor calls.
- **CustomerAPI** (Port 3011) — Curing API; endpoints for customers to pay (`/pay-invoice`) and for admin dashboard.

## Prerequisites

- Python 3.10+
- MySQL Server 8.0+ (with `mysql-connector-python`)
- An API testing tool (Postman, curl, etc.)

## Initial setup

1. Clone the repository.

2. Create and activate a virtual environment:

    - macOS / Linux:
      ```
      python -m venv venv
      source venv/bin/activate
      ```
    - Windows (PowerShell/CMD):
      ```
      python -m venv venv
      venv\Scripts\activate
      ```

3. Install dependencies (each microservice has its own `requirements.txt`):

```
pip install -r data_generation/requirements.txt
pip install -r ml_model/requirements.txt
pip install -r microservices/customer_api/requirements.txt
pip install -r microservices/customer_profile_service/requirements.txt
pip install -r microservices/dunning_policy_engine/requirements.txt
pip install -r microservices/dunning_scheduler/requirements.txt
pip install -r microservices/notification_service/requirements.txt
pip install -r microservices/prepaid_reminder_service/requirements.txt
pip install -r microservices/webhook_ingestor/requirements.txt
pip install -r tests/requirements.txt
```

4. Create a `.env` file in the repository root (copy from `.env.example` if present). Example contents:

```
DB_USER=root
DB_PASSWORD=your_mysql_password
DB_HOST=127.0.0.1
DB_NAME=telecom_dunning
```

## Database setup

1. Log in to MySQL as root and create the database:

```sql
CREATE DATABASE telecom_dunning;
```

2. Import the schema:

```
mysql -u root -p telecom_dunning < database/telecom_dunning_schema.sql
```

3. Generate fake data (3 years):

```
python data_generation/generate_fake_data.py
```

## Train the AI model

Run the training script to produce `dunning_model.joblib`:

```
python ml_model/train_model.py
```

## Running the full system (7 terminals)

Start each service in its own terminal:

1. AI Brain (CustomerProfileService)
```
cd microservices/customer_profile_service
python app.py
# http://127.0.0.1:3008
```

2. Business Brain (DunningPolicyEngine)
```
cd microservices/dunning_policy_engine
python app.py
# http://127.0.0.1:3009
```

3. Messenger (NotificationService)
```
cd microservices/notification_service
python app.py
# http://127.0.0.1:3010
```

4. Cure API (CustomerAPI)
```
cd microservices/customer_api
python app.py
# http://127.0.0.1:3011
```

5. Webhook Ingestor
```
cd microservices/webhook_ingestor
python app.py
# http://127.0.0.1:3012
```

6. Postpaid Worker (DunningScheduler)
```
cd microservices/dunning_scheduler
python app.py
# Worker (no HTTP port)
```

7. Prepaid Worker (PrepaidReminderService)
```
cd microservices/prepaid_reminder_service
python app.py
# Worker (no HTTP port)
```

## Running integration tests

With all services running, run tests from the repository root:

- Run all tests:
```
pytest tests/
```

- Run a specific test file:
```
pytest tests/test_customer_api.py
```

## Notes

- Adjust ports and environment variables in the appropriate service config files if needed.
- For development convenience, consider using tmux / terminal tabs or a process manager (e.g., `honcho`, `pm2`, or Docker Compose) to manage multiple services.

