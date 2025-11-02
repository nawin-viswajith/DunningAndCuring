-- Telecom Dunning & Curing System - Database Schema
-- Dialect: MySQL 8.0+
-- Sprint 0: Initial Schema Definition

-- --------------------------------------------------------------------------
-- Setup
-- --------------------------------------------------------------------------
DROP DATABASE IF EXISTS telecom_dunning;
CREATE DATABASE telecom_dunning;
USE telecom_dunning;

SET NAMES utf8mb4;
SET @OLD_UNIQUE_CHECKS=@@UNIQUE_CHECKS, UNIQUE_CHECKS=0;
SET @OLD_FOREIGN_KEY_CHECKS=@@FOREIGN_KEY_CHECKS, FOREIGN_KEY_CHECKS=0;
SET @OLD_SQL_MODE=@@SQL_MODE, SQL_MODE='TRADITIONAL,ALLOW_INVALID_DATES';

-- --------------------------------------------------------------------------
-- Drop Tables (in reverse dependency order)
-- --------------------------------------------------------------------------
DROP TABLE IF EXISTS DunningLog;
DROP TABLE IF EXISTS Payments;
DROP TABLE IF EXISTS InvoiceLineItems;
DROP TABLE IF EXISTS Invoices;
DROP TABLE IF EXISTS UsageData;
DROP TABLE IF EXISTS FamilyPlanMembers;
DROP TABLE IF EXISTS UserSubscriptions;
DROP TABLE IF EXISTS UserAddresses;
DROP TABLE IF EXISTS Users;
DROP TABLE IF EXISTS CorporateAccounts;
DROP TABLE IF EXISTS PlanPerksMapping;
DROP TABLE IF EXISTS Plans;
DROP TABLE IF EXISTS DunningStatus;
DROP TABLE IF EXISTS Perks;
DROP TABLE IF EXISTS PlanCategory;
DROP TABLE IF EXISTS PlanClassification;

-- --------------------------------------------------------------------------
-- Phase 1: Core Definitions (Plans, Perks, Dunning States)
-- --------------------------------------------------------------------------

-- 1. Plan Classification: The top-level type (Prepaid, Postpaid, etc.)
CREATE TABLE PlanClassification (
    classification_id INT AUTO_INCREMENT PRIMARY KEY,
    classification_name VARCHAR(50) NOT NULL UNIQUE COMMENT 'e.g., Prepaid, Postpaid, Corporate'
);

-- 2. Plan Category: The marketing category (Unlimited, Data, Roaming, etc.)
CREATE TABLE PlanCategory (
    category_id INT AUTO_INCREMENT PRIMARY KEY,
    category_name VARCHAR(100) NOT NULL UNIQUE,
    description TEXT
);

-- 3. Perks: Master list of all "freebies" (OTT, Music, etc.)
CREATE TABLE Perks (
    perk_id INT AUTO_INCREMENT PRIMARY KEY,
    perk_name VARCHAR(255) NOT NULL UNIQUE,
    perk_type ENUM('OTT', 'Music', 'Data', 'Utility', 'Other') NOT NULL,
    description TEXT
);

-- 4. DunningStatus: Defines the "dunning journey"
CREATE TABLE DunningStatus (
    dunning_status_id INT AUTO_INCREMENT PRIMARY KEY,
    status_name VARCHAR(100) NOT NULL UNIQUE COMMENT 'e.g., Current, GracePeriod_Level1, SoftSuspend, HardSuspend, LegalCollection',
    description TEXT,
    is_service_impacted BOOLEAN NOT NULL DEFAULT FALSE COMMENT 'TRUE if data/voice is blocked'
);

-- --------------------------------------------------------------------------
-- Phase 2: Plan Composition
-- --------------------------------------------------------------------------

-- 5. Plans: The core table for all available service plans
CREATE TABLE Plans (
    plan_id INT AUTO_INCREMENT PRIMARY KEY,
    classification_id INT NOT NULL,
    category_id INT NOT NULL,
    plan_name VARCHAR(255) NOT NULL,
    description TEXT,
    price DECIMAL(10, 2) NOT NULL COMMENT 'Base price of the plan',
    validity_days INT NOT NULL,
    daily_data_gb DECIMAL(6, 2) NULL,
    data_quota_gb DECIMAL(6, 2) NULL COMMENT 'Total bulk data for the plan',
    post_fup_speed_kbps INT NULL,
    voice_type ENUM('Unlimited', 'Fixed') DEFAULT 'Unlimited',
    voice_minutes INT NULL,
    daily_sms INT NULL,
    total_sms INT NULL,
    is_family_plan BOOLEAN DEFAULT FALSE,
    max_members INT NULL COMMENT 'Total number of members allowed (incl. primary)',
    add_on_member_price DECIMAL(10, 2) NULL COMMENT 'Price per additional member, if any',
    data_sharing_model ENUM('Pooled', 'PerMember', 'PrimaryOnly') NULL COMMENT 'How data is shared in a family plan',
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (classification_id) REFERENCES PlanClassification(classification_id),
    FOREIGN KEY (category_id) REFERENCES PlanCategory(category_id)
);

-- 6. Plan-Perks Mapping (Junction Table)
CREATE TABLE PlanPerksMapping (
    mapping_id INT AUTO_INCREMENT PRIMARY KEY,
    plan_id INT NOT NULL,
    perk_id INT NOT NULL,
    perk_validity_description VARCHAR(255) COMMENT 'e.g., 3 Months, 1 Year, Same as plan',
    applies_to ENUM('PrimaryOnly', 'AllMembers') DEFAULT 'PrimaryOnly' COMMENT 'Specifies if perk is for all family members',
    
    FOREIGN KEY (plan_id) REFERENCES Plans(plan_id) ON DELETE CASCADE,
    FOREIGN KEY (perk_id) REFERENCES Perks(perk_id) ON DELETE CASCADE,
    UNIQUE(plan_id, perk_id)
);

-- --------------------------------------------------------------------------
-- Phase 3: B2B & User Entities
-- --------------------------------------------------------------------------

-- 7. CorporateAccounts: The master table for B2B clients.
CREATE TABLE CorporateAccounts (
    corporate_account_id VARCHAR(36) PRIMARY KEY COMMENT 'UUID for the company',
    company_name VARCHAR(255) NOT NULL,
    primary_contact_user_id VARCHAR(36) NULL COMMENT 'Admin/manager user. FK added via ALTER TABLE due to circular dependency.',
    payment_terms ENUM('Prepaid', 'NET_15', 'NET_30', 'NET_60') NOT NULL DEFAULT 'NET_30',
    credit_limit DECIMAL(12, 2) NULL,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    -- FK to Users (primary_contact_user_id) added at the end
);

-- 8. Users: Master list of all customers
CREATE TABLE Users (
    user_id VARCHAR(36) PRIMARY KEY COMMENT 'Primary Key, can be a UUID.',
    name VARCHAR(255) NOT NULL,
    phone_number VARCHAR(20) NOT NULL UNIQUE,
    email_id VARCHAR(255) NOT NULL UNIQUE,
    aadhaar_number VARCHAR(12) UNIQUE NULL COMMENT 'MUST be encrypted in production.',

    corporate_account_id VARCHAR(36) NULL, 
    dunning_status_id INT NOT NULL DEFAULT 1, 

    last_login_date DATETIME NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    
    FOREIGN KEY (corporate_account_id) REFERENCES CorporateAccounts(corporate_account_id),
    FOREIGN KEY (dunning_status_id) REFERENCES DunningStatus(dunning_status_id)
);

-- 9. UserAddresses: Essential for billing and communication.
CREATE TABLE UserAddresses (
    address_id INT AUTO_INCREMENT PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL,
    corporate_account_id VARCHAR(36) NULL COMMENT 'Link if this is a company address',
    address_type ENUM('Billing', 'Service', 'Shipping') NOT NULL,
    line1 VARCHAR(255) NOT NULL,
    line2 VARCHAR(255) NULL,
    city VARCHAR(100) NOT NULL,
    state VARCHAR(100) NOT NULL,
    postal_code VARCHAR(20) NOT NULL,
    country VARCHAR(50) NOT NULL,
    is_default BOOLEAN DEFAULT FALSE,
    
    FOREIGN KEY (user_id) REFERENCES Users(user_id) ON DELETE CASCADE,
    FOREIGN KEY (corporate_account_id) REFERENCES CorporateAccounts(corporate_account_id) ON DELETE CASCADE
);

-- --------------------------------------------------------------------------
-- Phase 4: Subscriptions & Usage
-- --------------------------------------------------------------------------

-- 10. User Subscriptions: Tracks the primary subscription purchase
CREATE TABLE UserSubscriptions (
    subscription_id INT AUTO_INCREMENT PRIMARY KEY,
    primary_user_id VARCHAR(36) NOT NULL,
    plan_id INT NOT NULL,
    activation_date DATETIME NOT NULL,
    expiry_date DATETIME NOT NULL COMMENT 'For prepaid, this is fixed. For postpaid, end of billing cycle.',
    is_active BOOLEAN DEFAULT TRUE,
    price_at_activation DECIMAL(10, 2) NOT NULL,
    validity_at_activation INT NOT NULL COMMENT 'Validity in days at time of purchase',
    generating_invoice_id VARCHAR(36) NULL,
    
    FOREIGN KEY (primary_user_id) REFERENCES Users(user_id),
    FOREIGN KEY (plan_id) REFERENCES Plans(plan_id)
);

-- 11. Family Plan Members: Links users to an active family subscription
CREATE TABLE FamilyPlanMembers (
    member_id INT AUTO_INCREMENT PRIMARY KEY,
    subscription_id INT NOT NULL COMMENT 'The subscription this member belongs to',
    user_id VARCHAR(36) NOT NULL COMMENT 'The user ID of the family member.',
    role ENUM('Primary', 'AddOn') NOT NULL,
    added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    is_active BOOLEAN DEFAULT TRUE,
    
    FOREIGN KEY (subscription_id) REFERENCES UserSubscriptions(subscription_id) ON DELETE CASCADE,
    FOREIGN KEY (user_id) REFERENCES Users(user_id),
    UNIQUE(subscription_id, user_id)
);

-- 12. Usage Data: Tracks consumption per user, per subscription
CREATE TABLE UsageData (
    usage_id BIGINT AUTO_INCREMENT PRIMARY KEY,
    subscription_id INT NOT NULL,
    user_id VARCHAR(36) NOT NULL,
    usage_date DATE NOT NULL,
    
    data_used_billable_mb DECIMAL(10, 2) DEFAULT 0.0,
    voice_used_billable_seconds INT DEFAULT 0,
    sms_used_billable INT DEFAULT 0,
    data_overage_mb DECIMAL(10, 2) DEFAULT 0.0,
    voice_overage_seconds INT DEFAULT 0,
    
    FOREIGN KEY (subscription_id) REFERENCES UserSubscriptions(subscription_id) ON DELETE CASCADE,
    FOREIGN KEY (user_id) REFERENCES Users(user_id),
    UNIQUE(subscription_id, user_id, usage_date)
);

-- --------------------------------------------------------------------------
-- Phase 5: Billing & Payments
-- --------------------------------------------------------------------------

-- 13. Invoices: The master record of what a user owes.
CREATE TABLE Invoices (
    invoice_id VARCHAR(36) PRIMARY KEY COMMENT 'UUID for unique, non-sequential ID',
    user_id VARCHAR(36) NOT NULL COMMENT 'The user responsible for payment',
    corporate_account_id VARCHAR(36) NULL COMMENT 'FK to CorporateAccounts for B2B billing',
    subscription_id INT NULL COMMENT 'The primary subscription this invoice is for',
    invoice_number VARCHAR(100) NOT NULL UNIQUE COMMENT 'Human-readable invoice number (e.g., INV-2025-10-0001)',
    status ENUM('Draft', 'Sent', 'Paid', 'Overdue', 'Void', 'WriteOff') NOT NULL DEFAULT 'Draft',
    issue_date DATE NOT NULL,
    due_date DATE NOT NULL,
    total_amount DECIMAL(10, 2) NOT NULL,
    amount_paid DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    amount_due DECIMAL(10, 2) GENERATED ALWAYS AS (total_amount - amount_paid) STORED,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    
    FOREIGN KEY (user_id) REFERENCES Users(user_id),
    FOREIGN KEY (subscription_id) REFERENCES UserSubscriptions(subscription_id),
    FOREIGN KEY (corporate_account_id) REFERENCES CorporateAccounts(corporate_account_id),
    INDEX idx_status_due_date (status, due_date) -- Critical for finding overdue invoices
);

-- 14. InvoiceLineItems: The details of an invoice (e.g., "Plan Fee", "Data Overage").
CREATE TABLE InvoiceLineItems (
    line_item_id INT AUTO_INCREMENT PRIMARY KEY,
    invoice_id VARCHAR(36) NOT NULL,
    description VARCHAR(255) NOT NULL COMMENT 'e.g., Monthly Plan: Unlimited Gold, Data Overage: 2.5GB',
    quantity DECIMAL(10, 2) NOT NULL DEFAULT 1,
    unit_price DECIMAL(10, 2) NOT NULL,
    total_price DECIMAL(10, 2) GENERATED ALWAYS AS (quantity * unit_price) STORED,
    
    FOREIGN KEY (invoice_id) REFERENCES Invoices(invoice_id) ON DELETE CASCADE
);

-- 15. Payments: A log of all payment attempts.
CREATE TABLE Payments (
    payment_id VARCHAR(36) PRIMARY KEY COMMENT 'UUID, can also be the payment gateway txn_id',
    invoice_id VARCHAR(36) NULL COMMENT 'Which invoice this payment is for',
    user_id VARCHAR(36) NOT NULL COMMENT 'Which user made the payment',
    payment_date TIMESTAMP NOT NULL,
    amount DECIMAL(10, 2) NOT NULL,
    method ENUM('CreditCard', 'DebitCard', 'UPI', 'NetBanking', 'Wallet', 'AutoDebit') NULL,
    status ENUM('Pending', 'Succeeded', 'Failed', 'Refunded') NOT NULL,
    gateway_transaction_id VARCHAR(255) NULL,
    
    FOREIGN KEY (invoice_id) REFERENCES Invoices(invoice_id),
    FOREIGN KEY (user_id) REFERENCES Users(user_id),
    INDEX idx_user_payment_date (user_id, payment_date) -- For RFM
);

-- --------------------------------------------------------------------------
-- Phase 6: Dunning Actions
-- --------------------------------------------------------------------------

-- 16. DunningLog: A complete history of all dunning actions taken.
CREATE TABLE DunningLog (
    log_id BIGINT AUTO_INCREMENT PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL,
    invoice_id VARCHAR(36) NULL COMMENT 'The overdue invoice that triggered this action',
    action_taken ENUM('SMS_Sent', 'Email_Sent', 'PushNotification_Sent', 'Robocall_Made', 'Service_Suspended', 'Service_Restored', 'Payment_Promise_Received') NOT NULL,
    communication_template_id VARCHAR(100) NULL COMMENT 'ID of the message template used',
    log_timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    status_code VARCHAR(50) NULL COMMENT 'e.g., SMS_DELIVERED, EMAIL_OPENED, CALL_FAILED',
    
    FOREIGN KEY (user_id) REFERENCES Users(user_id),
    FOREIGN KEY (invoice_id) REFERENCES Invoices(invoice_id)
);

-- --------------------------------------------------------------------------
-- Phase 7: Resolve Circular Dependencies
-- --------------------------------------------------------------------------
-- Add the FK from CorporateAccounts -> Users
ALTER TABLE CorporateAccounts 
    ADD CONSTRAINT fk_corp_contact_user
    FOREIGN KEY (primary_contact_user_id) REFERENCES Users(user_id) ON DELETE SET NULL;

-- Add the FK from UserSubscriptions -> Invoices
ALTER TABLE UserSubscriptions 
    ADD CONSTRAINT fk_sub_invoice
    FOREIGN KEY (generating_invoice_id) REFERENCES Invoices(invoice_id) ON DELETE SET NULL;

-- --------------------------------------------------------------------------
-- Cleanup
-- --------------------------------------------------------------------------
SET SQL_MODE=@OLD_SQL_MODE;
SET FOREIGN_KEY_CHECKS=@OLD_FOREIGN_KEY_CHECKS;
SET UNIQUE_CHECKS=@OLD_UNIQUE_CHECKS;
