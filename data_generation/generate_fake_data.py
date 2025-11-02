import mysql.connector
from mysql.connector import errorcode
import os
from dotenv import load_dotenv
from faker import Faker
from datetime import datetime, timedelta
import random
import uuid

# --- CONFIGURATION ---
load_dotenv()

DB_CONFIG = {
    'user': os.getenv('DB_USER', 'root'),
    'password': os.getenv('DB_PASSWORD', 'your_password'),
    'host': os.getenv('DB_HOST', '127.0.0.1'),
    'database': os.getenv('DB_NAME', 'telecom_dunning'),
    'auth_plugin': 'mysql_native_password' 
}

# --- CONSTANTS ---
NUM_CORPORATIONS = 50
NUM_USERS = 1000
START_DATE = datetime.now() - timedelta(days=3*365) # 3 years of data
fake = Faker()
# NEW CONSTANT: Batch size for large inserts
USAGE_DATA_BATCH_SIZE = 10000 

# --- HELPER FUNCTIONS ---
def get_connection():
    """Establishes a connection to the MySQL database."""
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        print("✅ Database connection established.")
        return conn
    except mysql.connector.Error as err:
        if err.errno == errorcode.ER_ACCESS_DENIED_ERROR:
            print("❌ Access denied. Check your username/password in .env")
        elif err.errno == errorcode.ER_BAD_DB_ERROR:
            print(f"❌ Database '{DB_CONFIG['database']}' does not exist.")
        elif 'auth_plugin' in err.msg:
            # FIXED: Used DB_CONFIG['host'] and DB_CONFIG['password'] instead of undefined variables
            print(f"❌ Authentication plugin error. Run this in MySQL Workbench:")
            print(f"    ALTER USER '{DB_CONFIG['user']}'@'{DB_CONFIG['host']}' IDENTIFIED WITH 'mysql_native_password' BY '{DB_CONFIG['password']}';")
            print(f"    FLUSH PRIVILEGES;")
        else:
            print(f"❌ Database connection error: {err}")
        return None

def clear_all_data(cursor):
    """Clears all data from tables in the correct order."""
    print("Clearing all existing data...")
    tables_in_order = [
        'DunningLog', 'Payments', 'InvoiceLineItems', 'Invoices', 'UsageData', 
        'FamilyPlanMembers', 'UserSubscriptions', 'UserAddresses', 'Users', 
        'CorporateAccounts', 'PlanPerksMapping', 'Plans', 'DunningStatus', 
        'Perks', 'PlanCategory', 'PlanClassification'
    ]
    
    cursor.execute("SET FOREIGN_KEY_CHECKS = 0;")
    for table in tables_in_order:
        try:
            cursor.execute(f"TRUNCATE TABLE {table};")
            print(f"  - Cleared table: {table}")
        except mysql.connector.Error as err:
            if err.errno == 1146: # Table doesn't exist
                pass # Ignore if table doesn't exist
            else:
                raise
    cursor.execute("SET FOREIGN_KEY_CHECKS = 1;")
    print("✅ All tables cleared.")

# --- PHASE 1: CREATE STATIC DATA ---

def create_plan_classifications(cursor):
    print("Creating PlanClassifications...")
    classifications = [('Prepaid',), ('Postpaid',), ('Corporate',)]
    cursor.executemany(
        "INSERT INTO PlanClassification (classification_name) VALUES (%s)",
        classifications
    )

def create_plan_categories(cursor):
    print("Creating PlanCategories...")
    categories = [
        ('Standard', 'Basic plans for regular use.'),
        ('Unlimited', 'Plans with unlimited data/voice.'),
        ('Data-Only', 'Plans for tablets, IoT, and data cards.'),
        ('Family', 'Plans that support multiple members.')
    ]
    cursor.executemany(
        "INSERT INTO PlanCategory (category_name, description) VALUES (%s, %s)",
        categories
    )

def create_perks(cursor):
    print("Creating Perks...")
    perks = [
        ('Netflix Mobile', 'OTT', 'Netflix Mobile subscription.'),
        ('Amazon Prime', 'OTT', 'Amazon Prime subscription.'),
        ('Spotify Premium', 'Music', 'Spotify Premium subscription.'),
        ('10GB Bonus Data', 'Data', 'One-time 10GB data voucher.'),
        ('Free Caller Tune', 'Utility', 'Free caller tune service.')
    ]
    cursor.executemany(
        "INSERT INTO Perks (perk_name, perk_type, description) VALUES (%s, %s, %s)",
        perks
    )
    return cursor.lastrowid

def create_dunning_statuses(cursor):
    print("Creating DunningStatuses...")
    statuses = [
        ('Current', 'Account is in good standing.', 0),
        ('GracePeriod', 'Payment failed, in grace period.', 0),
        ('SoftSuspend', 'Service partially suspended (e.g., data speed reduced).', 1),
        ('HardSuspend', 'Service fully suspended (no calls/data).', 1),
        ('LegalCollection', 'Account passed to a legal collections agency.', 1)
    ]
    cursor.executemany(
        "INSERT INTO DunningStatus (status_name, description, is_service_impacted) VALUES (%s, %s, %s)",
        statuses
    )

def create_plans(cursor):
    print("Creating Plans...")
    plans = [
        # (classification_id, category_id, name, price, validity, daily_data_gb, data_quota_gb, voice_type, daily_sms, is_family, max_members, add_on_member_price, data_sharing_model)
        # Prepaid (Class 1)
        (1, 1, 'Prepaid 199', 199.00, 28, 1.5, None, 'Unlimited', 100, 0, None, None, None), # FIXED: NULL -> None
        (1, 2, 'Prepaid 499', 499.00, 56, 2.0, None, 'Unlimited', 100, 0, None, None, None), # FIXED: NULL -> None
        (1, 2, 'Prepaid 699', 699.00, 84, 2.5, None, 'Unlimited', 100, 0, None, None, None), # FIXED: NULL -> None
        (1, 3, 'Prepaid Data 150', 150.00, 28, None, 50.0, 'Fixed', 0, 0, None, None, None), # FIXED: NULL -> None
        
        # Postpaid (Class 2)
        (2, 1, 'Postpaid 599', 599.00, 30, None, 75.0, 'Unlimited', 100, 0, None, None, None), # FIXED: NULL -> None
        (2, 2, 'Postpaid 799', 799.00, 30, None, 150.0, 'Unlimited', 100, 0, None, None, None), # FIXED: NULL -> None
        (2, 4, 'Family 999', 999.00, 30, None, 200.0, 'Unlimited', 100, 1, 4, 199.00, 'Pooled'), # FIXED: NULL -> None
        
        # Corporate (Class 3)
        (3, 1, 'Corporate 399', 399.00, 30, None, 50.0, 'Unlimited', 100, 0, None, None, None), # FIXED: NULL -> None
        (3, 2, 'Corporate 599', 599.00, 30, None, 100.0, 'Unlimited', 100, 0, None, None, None), # FIXED: NULL -> None
    ]
    cursor.executemany(
        """
        INSERT INTO Plans (classification_id, category_id, plan_name, price, validity_days, 
                            daily_data_gb, data_quota_gb, voice_type, daily_sms, is_family_plan, 
                            max_members, add_on_member_price, data_sharing_model)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        plans
    )

def map_perks_to_plans(cursor):
    print("Mapping Perks to Plans...")
    # Get all plan_ids and all perk_ids
    cursor.execute("SELECT plan_id, plan_name FROM Plans")
    plans = {name: pid for (pid, name) in cursor.fetchall()}
    
    cursor.execute("SELECT perk_id, perk_name FROM Perks")
    perks = {name: pid for (pid, name) in cursor.fetchall()}
    
    mappings = [
        (plans['Prepaid 499'], perks['Free Caller Tune'], '56 Days', 'PrimaryOnly'),
        (plans['Prepaid 699'], perks['Amazon Prime'], '84 Days', 'PrimaryOnly'),
        (plans['Postpaid 599'], perks['Netflix Mobile'], 'Monthly', 'PrimaryOnly'),
        (plans['Postpaid 799'], perks['Amazon Prime'], 'Monthly', 'PrimaryOnly'),
        (plans['Postpaid 799'], perks['Spotify Premium'], 'Monthly', 'PrimaryOnly'),
        (plans['Family 999'], perks['Netflix Mobile'], 'Monthly', 'PrimaryOnly'),
        (plans['Family 999'], perks['Amazon Prime'], 'Monthly', 'AllMembers'),
        (plans['Corporate 599'], perks['Spotify Premium'], 'Monthly', 'PrimaryOnly'),
    ]
    cursor.executemany(
        """
        INSERT INTO PlanPerksMapping (plan_id, perk_id, perk_validity_description, applies_to)
        VALUES (%s, %s, %s, %s)
        """,
        mappings
    )

# --- PHASE 2: CREATE USERS AND ACCOUNTS ---

def create_corporate_accounts(cursor):
    print("Creating Corporate Accounts...")
    accounts = []
    for _ in range(NUM_CORPORATIONS):
        accounts.append((
            str(uuid.uuid4()), # corporate_account_id
            fake.company(),
            random.choice(['NET_15', 'NET_30', 'NET_60']),
            random.choice([10000.00, 50000.00, 100000.00])
        ))
    cursor.executemany(
        """
        INSERT INTO CorporateAccounts (corporate_account_id, company_name, payment_terms, credit_limit)
        VALUES (%s, %s, %s, %s)
        """,
        accounts
    )
    # Fetch and return all IDs for user assignment
    cursor.execute("SELECT corporate_account_id FROM CorporateAccounts")
    return [row[0] for row in cursor.fetchall()]

def create_users(conn, corporate_account_ids):
    """
    Creates fake user data, assigns them to Prepaid, Postpaid, or Corporate 
    classifications, and links primary contacts for corporate accounts.
    
    Args:
        conn (mysql.connector.connection.MySQLConnection): The active database connection.
        corporate_account_ids (list): List of existing corporate UUIDs.
        
    Returns:
        list: A list of user dictionaries including their generated classification.
    """
    # Create the primary cursor for INSERTs and SELECTs in this function
    cursor = conn.cursor()
    
    print("Creating Users...")
    users = []
    
    # Get classification IDs
    cursor.execute("SELECT classification_id, classification_name FROM PlanClassification")
    class_map = {name: cid for (cid, name) in cursor.fetchall()}
    
    # Get DunningStatus ID for 'Current'
    cursor.execute("SELECT dunning_status_id FROM DunningStatus WHERE status_name = 'Current'")
    current_dunning_status_id = cursor.fetchone()[0]
    
    for _ in range(NUM_USERS):
        name = fake.name()
        email = f"{name.lower().replace(' ', '.')}{random.randint(100,999)}@gmail.com"
        phone = fake.unique.numerify(text='98#######') # Simple 10-digit
        
        # Assign user type based on initial probability split
        rand = random.random()
        corporate_id = None
        if rand < 0.15: # 15% Corporate
            classification_id = class_map['Corporate']
            corporate_id = random.choice(corporate_account_ids)
        elif rand < 0.55: # 40% Postpaid 
            classification_id = class_map['Postpaid']
        else: # 45% Prepaid
            classification_id = class_map['Prepaid']
            
        join_date = fake.date_time_between(START_DATE, datetime.now())
        
        users.append((
            str(uuid.uuid4()), # user_id
            name,
            phone,
            email,
            corporate_id, # None for non-corporate users
            current_dunning_status_id, 
            join_date
        ))
    
    # Bulk insert users
    cursor.executemany(
        """
        INSERT INTO Users (user_id, name, phone_number, email_id, corporate_account_id, dunning_status_id, created_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        """,
        users
    )
    
    # 1. Fetch all users for linking corporate contacts (SELECT)
    cursor.execute("SELECT user_id, corporate_account_id FROM Users")
    user_list = [{"user_id": row[0], "corporate_account_id": row[1]} for row in cursor.fetchall()]
    
    # 2. Perform UPDATE operation using a dedicated cursor (FIX: isolates DML)
    print("  - Linking primary contacts to Corporate Accounts...")
    
    update_cursor = conn.cursor() 
    
    updates = []
    corp_users = [u for u in user_list if u['corporate_account_id']]
    # Group users by corporate_id
    grouped_corp_users = {}
    for u in corp_users:
        cid = u['corporate_account_id']
        if cid not in grouped_corp_users:
            grouped_corp_users[cid] = []
        grouped_corp_users[cid].append(u['user_id'])
    
    for cid, user_ids in grouped_corp_users.items():
        primary_user_id = random.choice(user_ids)
        updates.append((primary_user_id, cid))
        
    update_cursor.executemany(
        "UPDATE CorporateAccounts SET primary_contact_user_id = %s WHERE corporate_account_id = %s",
        updates
    )
    
    update_cursor.close() # Close the dedicated update cursor
    
    # 3. Re-fetch all users to classify them for subscription simulation (SELECT)
    cursor.execute("SELECT user_id, name, corporate_account_id, created_at FROM Users")
    all_users = cursor.fetchall()
    
    classified_users = []
    for (user_id, name, corp_id, created_at) in all_users:
        if corp_id:
            classification_name = 'Corporate'
        # Re-apply the classification split for non-corporate users (40% Postpaid / 45% Prepaid)
        elif random.random() < 0.40 / 0.85: 
             classification_name = 'Postpaid'
        else:
             classification_name = 'Prepaid'
        
        classified_users.append({
            "user_id": user_id,
            "name": name,
            "corporate_account_id": corp_id,
            "created_at": created_at,
            "classification_name": classification_name
        })

    cursor.close() # Close the main cursor
    
    return classified_users

def create_user_addresses(cursor, users):
    print("Creating UserAddresses...")
    addresses = []
    for user in users:
        addresses.append((
            user['user_id'],
            user['corporate_account_id'],
            'Billing',
            fake.street_address(),
            fake.city(),
            fake.state_abbr(),
            fake.zipcode(),
            'USA' # Keep simple for now
        ))
    cursor.executemany(
        """
        INSERT INTO UserAddresses (user_id, corporate_account_id, address_type, line1, city, state, postal_code, country)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """,
        addresses
    )

# --- PHASE 3: SIMULATE USER JOURNEYS ---
# (Simulate functions are unchanged as they only prepare data in memory)

def simulate_prepaid_journey(user, plans):
    """Simulates 3 years of sequential plan purchases for a prepaid user."""
    subscriptions = []
    payments = []
    usage_data_list = []
    
    current_date = user['created_at']
    end_simulation_date = datetime.now()
    
    while current_date < end_simulation_date:
        # User waits for some time before buying a plan (or recharging)
        wait_days = random.randint(0, 15)
        current_date += timedelta(days=wait_days)
        if current_date > end_simulation_date:
            break
            
        plan = random.choice(plans)
        expiry_date = current_date + timedelta(days=plan['validity_days'])
        is_active = expiry_date > end_simulation_date
        
        subscriptions.append((
            user['user_id'],
            plan['plan_id'],
            current_date, # activation_date
            expiry_date,
            is_active,
            plan['price'],
            plan['validity_days']
        ))
        
        payments.append((
            str(uuid.uuid4()),
            None, # no invoice_id for prepaid (Using None, which is correct)
            user['user_id'],
            current_date,
            plan['price'],
            random.choice(['UPI', 'Wallet', 'CreditCard']),
            'Succeeded'
        ))
        
        # Simulate some usage data
        for i in range(plan['validity_days']):
            usage_date = current_date + timedelta(days=i)
            if usage_date > end_simulation_date:
                break
            usage_data_list.append((
                -1, # subscription_id (will be updated later)
                user['user_id'],
                usage_date,
                random.uniform(100, 2000), # data_used_mb
                random.randint(0, 3600), # voice_seconds_used
                random.randint(0, 10), # sms_used
                # --- FIXED: ADDING ZERO VALUES for overage fields to match the 8-field query ---
                0, # data_overage_mb
                0  # voice_overage_seconds
            ))
        
        current_date = expiry_date
        
    return subscriptions, payments, usage_data_list

def simulate_postpaid_journey(user, plan_map, dunning_statuses, user_dunning_updates):
    """Simulates 3 years of monthly billing, payments, failures, and dunning."""
    subscriptions = []
    invoices = []
    invoice_items = []
    payments = []
    dunning_logs = []
    usage_data_list = []
    
    # Pick a plan for the user for their lifetime
    plan = random.choice(plan_map)
    plan_id = plan['plan_id']
    price = float(plan['price']) # Convert from Decimal for math
    
    current_date = user['created_at']
    end_simulation_date = datetime.now()
    
    # Create the one and only subscription
    subscription_start = current_date
    subscription_expiry = end_simulation_date + timedelta(days=30) # Always active
    subscriptions.append((
        user['user_id'],
        plan_id,
        subscription_start,
        subscription_expiry,
        True, # is_active
        price,
        plan['validity_days']
    ))
    
    dunning_status_id = 1 # Start as 'Current'
    
    # Loop through each billing cycle
    while current_date < end_simulation_date:
        issue_date = current_date
        due_date = issue_date + timedelta(days=15)
        
        # 1. Simulate Usage
        data_overage_mb = 0
        if random.random() < 0.2: # 20% chance of overage
            data_overage_mb = random.uniform(500, 5000)
            
        for i in range(plan['validity_days']):
            usage_date = current_date + timedelta(days=i)
            if usage_date > end_simulation_date:
                break
            usage_data_list.append((
                -1, # subscription_id (will be updated later)
                user['user_id'],
                usage_date,
                random.uniform(1000, 3000), # data_used_mb
                random.randint(0, 1000), # voice_seconds_used
                random.randint(0, 5), # sms_used
                data_overage_mb / plan['validity_days'] if data_overage_mb > 0 else 0, # overage
                0 # voice overage
            ))
            
        # 2. Create Invoice
        invoice_id = str(uuid.uuid4())
        overage_cost = round(data_overage_mb * 0.1, 2) # Assume 10 cents per MB
        total_amount = price + overage_cost
        
        # 3. Simulate Payment (or failure)
        payment_succeeded = True
        payment_status = 'Draft'
        amount_paid = 0.00
        
        # If user is in dunning, they can't pay automatically
        if dunning_status_id != 1:
            payment_succeeded = False
        elif random.random() < 0.1: # 10% chance of payment failure for current users
            payment_succeeded = False
            
        payment_date = fake.date_time_between(issue_date, due_date + timedelta(days=5))
        
        if payment_succeeded:
            payment_status = 'Paid'
            amount_paid = total_amount
            payments.append((
                str(uuid.uuid4()), invoice_id, user['user_id'], payment_date,
                total_amount, 'AutoDebit', 'Succeeded'
            ))
        else: # Payment failed
            payment_status = 'Overdue'
            payments.append((
                str(uuid.uuid4()), invoice_id, user['user_id'], payment_date,
                total_amount, 'AutoDebit', 'Failed'
            ))

        # 4. Handle Dunning State Machine
        if not payment_succeeded and dunning_status_id == 1: # Just failed
            dunning_status_id = 2 # Set to GracePeriod
            dunning_logs.append((user['user_id'], invoice_id, 'DUNNING_STARTED_PAYMENT_FAILED', payment_date))
        elif payment_succeeded and dunning_status_id != 1: # Just cured
            dunning_status_id = 1 # Set to Current
            dunning_logs.append((user['user_id'], invoice_id, 'CUSTOMER_SELF_CURE_PAID_INVOICE', payment_date))
        elif not payment_succeeded and dunning_status_id != 1: # Still in dunning
            # Advance dunning state
            if dunning_status_id < len(dunning_statuses):
                dunning_status_id += 1
            dunning_logs.append((
                user['user_id'], invoice_id, 
                f"DUNNING_ADVANCED_{dunning_statuses[dunning_status_id-1].upper()}", 
                payment_date
            ))

        # 5. Create Invoice & Line Items
        invoices.append((
            invoice_id, user['user_id'], user['corporate_account_id'],
            -1, # subscription_id (will be updated later)
            # FIX: Use the first 8 characters of the unique invoice_id (UUID)
            # instead of the user_id prefix to prevent duplicate invoice numbers.
            f"INV-{issue_date.year}-{issue_date.month}-{invoice_id[:8]}", 
            payment_status,
            issue_date, due_date, total_amount, amount_paid
        ))
        
        # Line item for plan
        invoice_items.append((invoice_id, f"Monthly Plan: {plan['plan_name']}", 1, price))
        # Line item for overage
        if overage_cost > 0:
            invoice_items.append((invoice_id, f"Data Overage: {data_overage_mb:.2f} MB", 1, overage_cost))
            
        # Move to next billing cycle
        current_date += timedelta(days=plan['validity_days'])

    # Add final user dunning status
    if dunning_status_id != 1:
        # User ended in a dunning state. Set a next_action time for them.
        next_action_time = fake.date_time_between(start_date='-3d', end_date='now')
        user_dunning_updates.append((dunning_status_id, next_action_time, user['user_id']))
    else:
        # User ended in a 'Current' state, clear the next_action time.
        user_dunning_updates.append((dunning_status_id, None, user['user_id']))
    
    return subscriptions, invoices, invoice_items, payments, dunning_logs, usage_data_list

# --- MAIN EXECUTION ---
def main():
    conn = None
    setup_cursor = None # Define cursors to handle them in finally if needed
    dml_cursor = None
    select_cursor = None
    reapply_cursor = None

    try:
        conn = get_connection()
        if not conn:
            return

        setup_cursor = conn.cursor()
        
        # --- PRE-FLIGHT CHECKS ---
        # Temporarily drop FK on Invoices to UserSubscriptions to allow out-of-order inserts
        try:
            setup_cursor.execute("ALTER TABLE Invoices DROP FOREIGN KEY invoices_ibfk_2;")
        except mysql.connector.Error as err:
            if "check that column/key exists" in err.msg:
                print("  - (Info) Foreign key invoices_ibfk_2 does not exist, skipping drop.")
            else:
                raise

        # --- PHASE 0: CLEAR DATA ---
        clear_all_data(setup_cursor)
        
        # --- PHASE 1: STATIC DATA ---
        create_plan_classifications(setup_cursor)
        create_plan_categories(setup_cursor)
        create_perks(setup_cursor)
        create_dunning_statuses(setup_cursor)
        create_plans(setup_cursor)
        map_perks_to_plans(setup_cursor)
        
        # Get plan data for simulations
        setup_cursor.execute("""
            SELECT p.plan_id, p.price, p.validity_days, pc.classification_name, p.plan_name
            FROM Plans p
            JOIN PlanClassification pc ON p.classification_id = pc.classification_id
        """)
        all_plans = setup_cursor.fetchall()
        prepaid_plans = [{
            "plan_id": r[0], "price": r[1], "validity_days": r[2], "plan_name": r[4]
        } for r in all_plans if r[3] == 'Prepaid']
        
        postpaid_plans = [{
            "plan_id": r[0], "price": r[1], "validity_days": r[2], "plan_name": r[4]
        } for r in all_plans if r[3] in ['Postpaid', 'Corporate']]
        
        # Get dunning statuses
        setup_cursor.execute("SELECT status_name FROM DunningStatus ORDER BY dunning_status_id")
        dunning_statuses = [r[0] for r in setup_cursor.fetchall()]

        # --- PHASE 2: USERS & ACCOUNTS ---
        # create_corporate_accounts and create_user_addresses still use a cursor
        corporate_account_ids = create_corporate_accounts(setup_cursor)
        
        # FIXED CALL: Pass conn instead of setup_cursor
        users = create_users(conn, corporate_account_ids) 
        
        create_user_addresses(setup_cursor, users) 
        
        # --- PHASE 3: SIMULATE USER JOURNEYS ---
        print(f"Starting simulation for {len(users)} users...")
        all_subscriptions = []
        all_payments = []
        all_invoices = []
        all_invoice_items = []
        all_dunning_logs = []
        all_usage_data = []
        all_user_dunning_updates = []
        
        user_subscription_map = {} # { user_id: [temp_sub_id_1, temp_sub_id_2] }
        
        # We need to insert subscriptions first to get their IDs
        print("  - Simulating and inserting Subscriptions...")
        temp_sub_id = 1
        
        for i, user in enumerate(users):
            if (i+1) % 100 == 0:
                print(f"  - Simulating user {i+1}/{len(users)} ({user['classification_name']})...")
            
            user_id = user['user_id']
            user_subscription_map[user_id] = []
            
            if user['classification_name'] == 'Prepaid':
                subs, pays, usage = simulate_prepaid_journey(user, prepaid_plans)
                
                # Store subs with a temporary ID to link usage data
                for s in subs:
                    all_subscriptions.append(s)
                    user_subscription_map[user_id].append(temp_sub_id)
                    # Link usage data
                    for u in usage:
                        # u is a tuple created in simulate_prepaid_journey
                        if u[0] == -1: # Unlinked usage
                            u = (temp_sub_id,) + u[1:]
                            all_usage_data.append(u)
                    temp_sub_id += 1
                
                all_payments.extend(pays)

            elif user['classification_name'] in ['Postpaid', 'Corporate']:
                subs, invs, items, pays, dlogs, usage = simulate_postpaid_journey(
                    user, 
                    postpaid_plans, 
                    dunning_statuses,
                    all_user_dunning_updates
                )
                
                # Store sub with temp ID
                for s in subs:
                    all_subscriptions.append(s)
                    user_subscription_map[user_id].append(temp_sub_id)
                    # Link usage, invoices
                    for u in usage:
                        u = (temp_sub_id,) + u[1:]
                        all_usage_data.append(u)
                    for inv in invs:
                        inv = inv[:3] + (temp_sub_id,) + inv[4:]
                        all_invoices.append(inv)
                    temp_sub_id += 1
                
                all_invoice_items.extend(items)
                all_payments.extend(pays)
                all_dunning_logs.extend(dlogs)
        
        # --- PHASE 4: BULK INSERTS ---
        print("Executing bulk inserts...")
        
        # FIXED: Use a dedicated DML cursor for bulk inserts
        dml_cursor = conn.cursor()
        
        # 1. UserSubscriptions
        print(f"  - Inserting {len(all_subscriptions)} UserSubscriptions...")
        sub_query = """
        INSERT INTO UserSubscriptions (primary_user_id, plan_id, activation_date, expiry_date, is_active, price_at_activation, validity_at_activation)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        """
        dml_cursor.executemany(sub_query, all_subscriptions)
        
        # Now we need to get the *real* subscription IDs to update Invoices and UsageData
        # Use a temporary SELECT cursor to avoid conflict with dml_cursor
        select_cursor = conn.cursor()
        print("  - Mapping real subscription IDs...")
        select_cursor.execute("SELECT subscription_id, primary_user_id FROM UserSubscriptions ORDER BY subscription_id")
        real_sub_ids = select_cursor.fetchall()
        select_cursor.close()
        
        # Re-create the map: { user_id: [real_sub_id_1, real_sub_id_2] }
        real_user_sub_map = {}
        for sub_id, user_id in real_sub_ids:
            if user_id not in real_user_sub_map:
                real_user_sub_map[user_id] = []
            real_user_sub_map[user_id].append(sub_id)
            
        # Map temp_sub_id -> real_sub_id
        temp_to_real_map = {}
        for user_id, temp_ids in user_subscription_map.items():
            real_ids = real_user_sub_map.get(user_id, [])
            for i, temp_id in enumerate(temp_ids):
                if i < len(real_ids):
                    # We are mapping the temporary ID (which is sequential 1, 2, 3...) to the real auto-incremented ID
                    # We rely on the fact that the original insert order (which respects user ID grouping) matches the fetch order.
                    temp_to_real_map[temp_id] = real_ids[i]
        
        updated_invoices = []
        for inv in all_invoices:
            temp_sub_id = inv[3]
            real_sub_id = temp_to_real_map.get(temp_sub_id)
            if real_sub_id:
                updated_invoices.append(inv[:3] + (real_sub_id,) + inv[4:])
        
        updated_usage = []
        for usage in all_usage_data:
            temp_sub_id = usage[0]
            real_sub_id = temp_to_real_map.get(temp_sub_id)
            if real_sub_id:
                updated_usage.append((real_sub_id,) + usage[1:])

        all_invoices = updated_invoices
        all_usage_data = updated_usage
        
        # 2. Invoices
        print(f"  - Inserting {len(all_invoices)} Invoices...")
        inv_query = """
        INSERT INTO Invoices (invoice_id, user_id, corporate_account_id, subscription_id, 
                               invoice_number, status, issue_date, due_date, total_amount, amount_paid)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """
        dml_cursor.executemany(inv_query, all_invoices)
        
        # 3. InvoiceLineItems
        print(f"  - Inserting {len(all_invoice_items)} InvoiceLineItems...")
        item_query = "INSERT INTO InvoiceLineItems (invoice_id, description, quantity, unit_price) VALUES (%s, %s, %s, %s)"
        dml_cursor.executemany(item_query, all_invoice_items)
        
        # 4. Payments
        print(f"  - Inserting {len(all_payments)} Payments...")
        pay_query = "INSERT INTO Payments (payment_id, invoice_id, user_id, payment_date, amount, method, status) VALUES (%s, %s, %s, %s, %s, %s, %s)"
        dml_cursor.executemany(pay_query, all_payments)
        
        # 5. DunningLog
        print(f"  - Inserting {len(all_dunning_logs)} DunningLogs...")
        dlog_query = "INSERT INTO DunningLog (user_id, invoice_id, action_taken, log_timestamp) VALUES (%s, %s, %s, %s)"
        dml_cursor.executemany(dlog_query, all_dunning_logs)
        
        # 6. UsageData
        # FIXED: Batch insert UsageData to prevent connection timeout (HY000: Lost connection to MySQL server)
        print(f"  - Inserting {len(all_usage_data)} UsageData records (in batches)...")
        usage_query = """
        INSERT INTO UsageData (subscription_id, user_id, usage_date, data_used_billable_mb, 
                               voice_used_billable_seconds, sms_used_billable, data_overage_mb, voice_overage_seconds)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """
        
        # Perform batched insert
        for i in range(0, len(all_usage_data), USAGE_DATA_BATCH_SIZE):
            batch = all_usage_data[i:i + USAGE_DATA_BATCH_SIZE]
            dml_cursor.executemany(usage_query, batch)
            # Commit the batch to free up resources and reset timeout (optional, but helps with large data)
            conn.commit()
            print(f"    -> Inserted batch ending at record {i + len(batch)}")
        
        # 7. Update User Dunning Statuses
        if all_user_dunning_updates:
            print(f"  - Updating {len(all_user_dunning_updates)} User dunning statuses...")
            update_user_query = "UPDATE Users SET dunning_status_id = %s, next_action_due_at = %s WHERE user_id = %s"
            dml_cursor.executemany(update_user_query, all_user_dunning_updates)

        # Close the DML cursor
        dml_cursor.close()

        # Final Commit (mostly for User Dunning Status updates)
        conn.commit()
        
        print("\n🎉 --- Data generation complete! --- 🎉")
        print(f"  - Generated {NUM_CORPORATIONS} corporations.")
        print(f"  - Generated {NUM_USERS} users.")
        print(f"  - Simulated 3 years of subscriptions, invoices, payments, and dunning.")

    except mysql.connector.Error as err:
        print(f"\n❌ An unexpected error occurred: {err}")
        if conn:
            print("Rolling back changes...")
            conn.rollback()
    except Exception as e:
        print(f"\n❌ An unexpected error occurred: {e}")
        if conn:
            print("Rolling back changes...")
            conn.rollback()
    finally:
        # Re-apply the foreign key constraint
        if conn and conn.is_connected():
            reapply_cursor = conn.cursor()
            try:
                reapply_cursor.execute("""
                    ALTER TABLE Invoices 
                    ADD CONSTRAINT invoices_ibfk_2 
                    FOREIGN KEY (subscription_id) 
                    REFERENCES UserSubscriptions(subscription_id);
                """)
            except mysql.connector.Error as err:
                if "Duplicate" in err.msg:
                    pass # Already exists, which is fine
                else:
                    print(f"  - (Warning) Could not re-add foreign key: {err}")
            finally:
                reapply_cursor.close()
            
            conn.close()
            print("Database connection closed.")

if __name__ == "__main__":
    main()
