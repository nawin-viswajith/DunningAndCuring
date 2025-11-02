Intelligent Dunning & Curing System (V3)

This is a complete, production-grade microservice backend for an intelligent telecommunications dunning system. The system is built on an event-driven, V3 "state-aware" architecture for high efficiency and low cost.

It automatically identifies high-risk overdue customers, runs them through an AI-powered policy engine, and executes dunning actions (like sending notifications or throttling service). It also provides a "curing" API for customers to pay bills and automatically exit the dunning workflow.

V3 System Architecture

The system consists of 7 independent microservices and 2 worker scripts:

WebhookIngestor (Port 3012): The "front door." Listens for payment_failed webhooks and starts the dunning process for a user.

CustomerProfileService (Port 3008): The "AI Brain." Loads the trained ML model (.joblib) and provides a real-time risk profile for any user.

DunningPolicyEngine (Port 3009): The "Business Brain." An API that takes a user's profile and returns a list of actions and a "wait time" (e.g., ["SEND_SMS_STERN"], wait_days: 3).

DunningScheduler (Worker): The "Postpaid Worker." Runs on a loop, queries the DB for users whose "wait time" has expired (next_action_due_at <= NOW()), and orchestrates the Profile -> Policy -> Action workflow.

PrepaidReminderService (Worker): The "Prepaid Worker." Runs on a loop, finds prepaid users whose plans are expiring soon, and calls the NotificationService.

NotificationService (Port 3010): The "Messenger." A central API that receives requests (e.g., "SEND_SMS_STERN") and simulates sending them to vendors like Twilio/SendGrid.

CustomerAPI (Port 3011): The "Curing API." Provides endpoints for customers to pay bills (/pay-invoice) and for the admin dashboard to get data.

Setup & Installation

1. Prerequisites

Python 3.10+

MySQL Server 8.0+ (with mysql-connector-python)

A tool for API testing (e.g., Postman)

2. Initial Setup

Clone the repository.

Create a virtual environment:

python -m venv venv
source venv/bin/activate  # (or venv\Scripts\activate on Windows)


Install all dependencies:
(This assumes you have a requirements.txt in each folder, as per your directory structure. A master requirements file would also work.)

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


Create your .env file:

Create a file named .env in the root DunningAndCuring/ directory.

Copy the contents of .env.example (if you have one) or add the following:

DB_USER=root
DB_PASSWORD=your_mysql_password
DB_HOST=127.0.0.1
DB_NAME=telecom_dunning


3. Database Setup

Log in to MySQL as a root user.

Create the database:

CREATE DATABASE telecom_dunning;


Create the tables:

mysql -u root -p telecom_dunning < database/telecom_dunning_schema.sql


Generate 3 years of fake data:

python data_generation/generate_fake_data.py


4. Train the AI Model

Run the training script to create the dunning_model.joblib file:

python ml_model/train_model.py


Running the System (7 Terminals)

To run the full system, you must run all 7 services simultaneously in separate terminals.

Terminal 1 (AI Brain):

cd microservices/customer_profile_service
python app.py


(Runs on http://127.0.0.1:3008)

Terminal 2 (Business Brain):

cd microservices/dunning_policy_engine
python app.py


(Runs on http://127.0.0.1:3009)

Terminal 3 (Messenger):

cd microservices/notification_service
python app.py


(Runs on http://127.0.0.1:3010)

Terminal 4 (Cure API):

cd microservices/customer_api
python app.py


(Runs on http://127.0.0.1:3011)

Terminal 5 (Start Dunning):

cd microservices/webhook_ingestor
python app.py


(Runs on http://127.0.0.1:3012)

Terminal 6 (Postpaid Worker):

cd microservices/dunning_scheduler
python app.py


(Worker, no port)

Terminal 7 (Prepaid Worker):

cd microservices/prepaid_reminder_service
python app.py


(Worker, no port)

Running the Integration Tests

With all 7 services running, you can run the full test suite from the root directory.

# Run all tests
pytest tests/

# Run a specific file
pytest tests/test_customer_api.py
