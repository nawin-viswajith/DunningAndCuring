-- MySQL dump 10.13  Distrib 8.0.43, for Win64 (x86_64)
--
-- Host: localhost    Database: telecom_dunning
-- ------------------------------------------------------
-- Server version	8.0.43

/*!40101 SET @OLD_CHARACTER_SET_CLIENT=@@CHARACTER_SET_CLIENT */;
/*!40101 SET @OLD_CHARACTER_SET_RESULTS=@@CHARACTER_SET_RESULTS */;
/*!40101 SET @OLD_COLLATION_CONNECTION=@@COLLATION_CONNECTION */;
/*!50503 SET NAMES utf8mb4 */;
/*!40103 SET @OLD_TIME_ZONE=@@TIME_ZONE */;
/*!40103 SET TIME_ZONE='+00:00' */;
/*!40014 SET @OLD_UNIQUE_CHECKS=@@UNIQUE_CHECKS, UNIQUE_CHECKS=0 */;
/*!40014 SET @OLD_FOREIGN_KEY_CHECKS=@@FOREIGN_KEY_CHECKS, FOREIGN_KEY_CHECKS=0 */;
/*!40101 SET @OLD_SQL_MODE=@@SQL_MODE, SQL_MODE='NO_AUTO_VALUE_ON_ZERO' */;
/*!40111 SET @OLD_SQL_NOTES=@@SQL_NOTES, SQL_NOTES=0 */;

--
-- Table structure for table `corporateaccounts`
--

DROP TABLE IF EXISTS `corporateaccounts`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `corporateaccounts` (
  `corporate_account_id` varchar(36) NOT NULL COMMENT 'UUID for the company',
  `company_name` varchar(255) NOT NULL,
  `primary_contact_user_id` varchar(36) DEFAULT NULL COMMENT 'Admin/manager user. FK added via ALTER TABLE due to circular dependency.',
  `payment_terms` enum('Prepaid','NET_15','NET_30','NET_60') NOT NULL DEFAULT 'NET_30',
  `credit_limit` decimal(12,2) DEFAULT NULL,
  `is_active` tinyint(1) DEFAULT '1',
  `created_at` timestamp NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`corporate_account_id`),
  KEY `fk_corp_contact_user` (`primary_contact_user_id`),
  CONSTRAINT `fk_corp_contact_user` FOREIGN KEY (`primary_contact_user_id`) REFERENCES `users` (`user_id`) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `dunninglog`
--

DROP TABLE IF EXISTS `dunninglog`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `dunninglog` (
  `log_id` bigint NOT NULL AUTO_INCREMENT,
  `user_id` varchar(36) NOT NULL,
  `invoice_id` varchar(36) DEFAULT NULL COMMENT 'The overdue invoice that triggered this action',
  `action_taken` varchar(100) NOT NULL,
  `communication_template_id` varchar(100) DEFAULT NULL COMMENT 'ID of the message template used',
  `log_timestamp` timestamp NULL DEFAULT CURRENT_TIMESTAMP,
  `status_code` varchar(50) DEFAULT NULL COMMENT 'e.g., SMS_DELIVERED, EMAIL_OPENED, CALL_FAILED',
  PRIMARY KEY (`log_id`),
  KEY `user_id` (`user_id`),
  KEY `invoice_id` (`invoice_id`),
  CONSTRAINT `dunninglog_ibfk_1` FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`),
  CONSTRAINT `dunninglog_ibfk_2` FOREIGN KEY (`invoice_id`) REFERENCES `invoices` (`invoice_id`)
) ENGINE=InnoDB AUTO_INCREMENT=74668 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `dunningstatus`
--

DROP TABLE IF EXISTS `dunningstatus`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `dunningstatus` (
  `dunning_status_id` int NOT NULL AUTO_INCREMENT,
  `status_name` varchar(100) NOT NULL COMMENT 'e.g., Current, GracePeriod_Level1, SoftSuspend, HardSuspend, LegalCollection',
  `description` text,
  `is_service_impacted` tinyint(1) NOT NULL DEFAULT '0' COMMENT 'TRUE if data/voice is blocked',
  PRIMARY KEY (`dunning_status_id`),
  UNIQUE KEY `status_name` (`status_name`)
) ENGINE=InnoDB AUTO_INCREMENT=6 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `familyplanmembers`
--

DROP TABLE IF EXISTS `familyplanmembers`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `familyplanmembers` (
  `member_id` int NOT NULL AUTO_INCREMENT,
  `subscription_id` int NOT NULL COMMENT 'The subscription this member belongs to',
  `user_id` varchar(36) NOT NULL COMMENT 'The user ID of the family member.',
  `role` enum('Primary','AddOn') NOT NULL,
  `added_at` timestamp NULL DEFAULT CURRENT_TIMESTAMP,
  `is_active` tinyint(1) DEFAULT '1',
  PRIMARY KEY (`member_id`),
  UNIQUE KEY `subscription_id` (`subscription_id`,`user_id`),
  KEY `user_id` (`user_id`),
  CONSTRAINT `familyplanmembers_ibfk_1` FOREIGN KEY (`subscription_id`) REFERENCES `usersubscriptions` (`subscription_id`) ON DELETE CASCADE,
  CONSTRAINT `familyplanmembers_ibfk_2` FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `invoicelineitems`
--

DROP TABLE IF EXISTS `invoicelineitems`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `invoicelineitems` (
  `line_item_id` int NOT NULL AUTO_INCREMENT,
  `invoice_id` varchar(36) NOT NULL,
  `description` varchar(255) NOT NULL COMMENT 'e.g., Monthly Plan: Unlimited Gold, Data Overage: 2.5GB',
  `quantity` decimal(10,2) NOT NULL DEFAULT '1.00',
  `unit_price` decimal(10,2) NOT NULL,
  `total_price` decimal(10,2) GENERATED ALWAYS AS ((`quantity` * `unit_price`)) STORED,
  PRIMARY KEY (`line_item_id`),
  KEY `invoice_id` (`invoice_id`),
  CONSTRAINT `invoicelineitems_ibfk_1` FOREIGN KEY (`invoice_id`) REFERENCES `invoices` (`invoice_id`) ON DELETE CASCADE
) ENGINE=InnoDB AUTO_INCREMENT=12850 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `invoices`
--

DROP TABLE IF EXISTS `invoices`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `invoices` (
  `invoice_id` varchar(36) NOT NULL COMMENT 'UUID for unique, non-sequential ID',
  `user_id` varchar(36) NOT NULL COMMENT 'The user responsible for payment',
  `corporate_account_id` varchar(36) DEFAULT NULL COMMENT 'FK to CorporateAccounts for B2B billing',
  `subscription_id` int DEFAULT NULL COMMENT 'The primary subscription this invoice is for',
  `invoice_number` varchar(100) NOT NULL COMMENT 'Human-readable invoice number (e.g., INV-2025-10-0001)',
  `status` enum('Draft','Sent','Paid','Overdue','Void','WriteOff') NOT NULL DEFAULT 'Draft',
  `issue_date` date NOT NULL,
  `due_date` date NOT NULL,
  `total_amount` decimal(10,2) NOT NULL,
  `amount_paid` decimal(10,2) NOT NULL DEFAULT '0.00',
  `amount_due` decimal(10,2) GENERATED ALWAYS AS ((`total_amount` - `amount_paid`)) STORED,
  `created_at` timestamp NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at` timestamp NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`invoice_id`),
  UNIQUE KEY `invoice_number` (`invoice_number`),
  KEY `user_id` (`user_id`),
  KEY `corporate_account_id` (`corporate_account_id`),
  KEY `idx_status_due_date` (`status`,`due_date`),
  KEY `invoices_ibfk_2` (`subscription_id`),
  CONSTRAINT `invoices_ibfk_1` FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`),
  CONSTRAINT `invoices_ibfk_2` FOREIGN KEY (`subscription_id`) REFERENCES `usersubscriptions` (`subscription_id`),
  CONSTRAINT `invoices_ibfk_3` FOREIGN KEY (`corporate_account_id`) REFERENCES `corporateaccounts` (`corporate_account_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `payments`
--

DROP TABLE IF EXISTS `payments`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `payments` (
  `payment_id` varchar(36) NOT NULL COMMENT 'UUID, can also be the payment gateway txn_id',
  `invoice_id` varchar(36) DEFAULT NULL COMMENT 'Which invoice this payment is for',
  `user_id` varchar(36) NOT NULL COMMENT 'Which user made the payment',
  `payment_date` timestamp NOT NULL,
  `amount` decimal(10,2) NOT NULL,
  `method` enum('CreditCard','DebitCard','UPI','NetBanking','Wallet','AutoDebit') DEFAULT NULL,
  `status` enum('Pending','Succeeded','Failed','Refunded') NOT NULL,
  `gateway_transaction_id` varchar(255) DEFAULT NULL,
  PRIMARY KEY (`payment_id`),
  KEY `invoice_id` (`invoice_id`),
  KEY `idx_user_payment_date` (`user_id`,`payment_date`),
  CONSTRAINT `payments_ibfk_1` FOREIGN KEY (`invoice_id`) REFERENCES `invoices` (`invoice_id`),
  CONSTRAINT `payments_ibfk_2` FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `perks`
--

DROP TABLE IF EXISTS `perks`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `perks` (
  `perk_id` int NOT NULL AUTO_INCREMENT,
  `perk_name` varchar(255) NOT NULL,
  `perk_type` enum('OTT','Music','Data','Utility','Other') NOT NULL,
  `description` text,
  PRIMARY KEY (`perk_id`),
  UNIQUE KEY `perk_name` (`perk_name`)
) ENGINE=InnoDB AUTO_INCREMENT=6 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `plancategory`
--

DROP TABLE IF EXISTS `plancategory`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `plancategory` (
  `category_id` int NOT NULL AUTO_INCREMENT,
  `category_name` varchar(100) NOT NULL,
  `description` text,
  PRIMARY KEY (`category_id`),
  UNIQUE KEY `category_name` (`category_name`)
) ENGINE=InnoDB AUTO_INCREMENT=5 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `planclassification`
--

DROP TABLE IF EXISTS `planclassification`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `planclassification` (
  `classification_id` int NOT NULL AUTO_INCREMENT,
  `classification_name` varchar(50) NOT NULL COMMENT 'e.g., Prepaid, Postpaid, Corporate',
  PRIMARY KEY (`classification_id`),
  UNIQUE KEY `classification_name` (`classification_name`)
) ENGINE=InnoDB AUTO_INCREMENT=4 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `planperksmapping`
--

DROP TABLE IF EXISTS `planperksmapping`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `planperksmapping` (
  `mapping_id` int NOT NULL AUTO_INCREMENT,
  `plan_id` int NOT NULL,
  `perk_id` int NOT NULL,
  `perk_validity_description` varchar(255) DEFAULT NULL COMMENT 'e.g., 3 Months, 1 Year, Same as plan',
  `applies_to` enum('PrimaryOnly','AllMembers') DEFAULT 'PrimaryOnly' COMMENT 'Specifies if perk is for all family members',
  PRIMARY KEY (`mapping_id`),
  UNIQUE KEY `plan_id` (`plan_id`,`perk_id`),
  KEY `perk_id` (`perk_id`),
  CONSTRAINT `planperksmapping_ibfk_1` FOREIGN KEY (`plan_id`) REFERENCES `plans` (`plan_id`) ON DELETE CASCADE,
  CONSTRAINT `planperksmapping_ibfk_2` FOREIGN KEY (`perk_id`) REFERENCES `perks` (`perk_id`) ON DELETE CASCADE
) ENGINE=InnoDB AUTO_INCREMENT=9 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `plans`
--

DROP TABLE IF EXISTS `plans`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `plans` (
  `plan_id` int NOT NULL AUTO_INCREMENT,
  `classification_id` int NOT NULL,
  `category_id` int NOT NULL,
  `plan_name` varchar(255) NOT NULL,
  `description` text,
  `price` decimal(10,2) NOT NULL COMMENT 'Base price of the plan',
  `validity_days` int NOT NULL,
  `daily_data_gb` decimal(6,2) DEFAULT NULL,
  `data_quota_gb` decimal(6,2) DEFAULT NULL COMMENT 'Total bulk data for the plan',
  `post_fup_speed_kbps` int DEFAULT NULL,
  `voice_type` enum('Unlimited','Fixed') DEFAULT 'Unlimited',
  `voice_minutes` int DEFAULT NULL,
  `daily_sms` int DEFAULT NULL,
  `total_sms` int DEFAULT NULL,
  `is_family_plan` tinyint(1) DEFAULT '0',
  `max_members` int DEFAULT NULL COMMENT 'Total number of members allowed (incl. primary)',
  `add_on_member_price` decimal(10,2) DEFAULT NULL COMMENT 'Price per additional member, if any',
  `data_sharing_model` enum('Pooled','PerMember','PrimaryOnly') DEFAULT NULL COMMENT 'How data is shared in a family plan',
  `is_active` tinyint(1) DEFAULT '1',
  `created_at` timestamp NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`plan_id`),
  KEY `classification_id` (`classification_id`),
  KEY `category_id` (`category_id`),
  CONSTRAINT `plans_ibfk_1` FOREIGN KEY (`classification_id`) REFERENCES `planclassification` (`classification_id`),
  CONSTRAINT `plans_ibfk_2` FOREIGN KEY (`category_id`) REFERENCES `plancategory` (`category_id`)
) ENGINE=InnoDB AUTO_INCREMENT=10 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `usagedata`
--

DROP TABLE IF EXISTS `usagedata`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `usagedata` (
  `usage_id` bigint NOT NULL AUTO_INCREMENT,
  `subscription_id` int NOT NULL,
  `user_id` varchar(36) NOT NULL,
  `usage_date` date NOT NULL,
  `data_used_billable_mb` decimal(10,2) DEFAULT '0.00',
  `voice_used_billable_seconds` int DEFAULT '0',
  `sms_used_billable` int DEFAULT '0',
  `data_overage_mb` decimal(10,2) DEFAULT '0.00',
  `voice_overage_seconds` int DEFAULT '0',
  PRIMARY KEY (`usage_id`),
  UNIQUE KEY `subscription_id` (`subscription_id`,`user_id`,`usage_date`),
  KEY `user_id` (`user_id`),
  CONSTRAINT `usagedata_ibfk_1` FOREIGN KEY (`subscription_id`) REFERENCES `usersubscriptions` (`subscription_id`) ON DELETE CASCADE,
  CONSTRAINT `usagedata_ibfk_2` FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`)
) ENGINE=InnoDB AUTO_INCREMENT=3347558 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `useraddresses`
--

DROP TABLE IF EXISTS `useraddresses`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `useraddresses` (
  `address_id` int NOT NULL AUTO_INCREMENT,
  `user_id` varchar(36) NOT NULL,
  `corporate_account_id` varchar(36) DEFAULT NULL COMMENT 'Link if this is a company address',
  `address_type` enum('Billing','Service','Shipping') NOT NULL,
  `line1` varchar(255) NOT NULL,
  `line2` varchar(255) DEFAULT NULL,
  `city` varchar(100) NOT NULL,
  `state` varchar(100) NOT NULL,
  `postal_code` varchar(20) NOT NULL,
  `country` varchar(50) NOT NULL,
  `is_default` tinyint(1) DEFAULT '0',
  PRIMARY KEY (`address_id`),
  KEY `user_id` (`user_id`),
  KEY `corporate_account_id` (`corporate_account_id`),
  CONSTRAINT `useraddresses_ibfk_1` FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`) ON DELETE CASCADE,
  CONSTRAINT `useraddresses_ibfk_2` FOREIGN KEY (`corporate_account_id`) REFERENCES `corporateaccounts` (`corporate_account_id`) ON DELETE CASCADE
) ENGINE=InnoDB AUTO_INCREMENT=1001 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `users`
--

DROP TABLE IF EXISTS `users`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `users` (
  `user_id` varchar(36) NOT NULL COMMENT 'Primary Key, can be a UUID.',
  `name` varchar(255) NOT NULL,
  `phone_number` varchar(20) NOT NULL,
  `email_id` varchar(255) NOT NULL,
  `aadhaar_number` varchar(12) DEFAULT NULL COMMENT 'MUST be encrypted in production.',
  `corporate_account_id` varchar(36) DEFAULT NULL,
  `dunning_status_id` int NOT NULL DEFAULT '1',
  `last_login_date` datetime DEFAULT NULL,
  `created_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `updated_at` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  `next_action_due_at` datetime DEFAULT NULL,
  PRIMARY KEY (`user_id`),
  UNIQUE KEY `phone_number` (`phone_number`),
  UNIQUE KEY `email_id` (`email_id`),
  UNIQUE KEY `aadhaar_number` (`aadhaar_number`),
  KEY `corporate_account_id` (`corporate_account_id`),
  KEY `idx_dunning_next_action` (`dunning_status_id`,`next_action_due_at`),
  CONSTRAINT `users_ibfk_1` FOREIGN KEY (`corporate_account_id`) REFERENCES `corporateaccounts` (`corporate_account_id`),
  CONSTRAINT `users_ibfk_2` FOREIGN KEY (`dunning_status_id`) REFERENCES `dunningstatus` (`dunning_status_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `usersubscriptions`
--

DROP TABLE IF EXISTS `usersubscriptions`;
/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE `usersubscriptions` (
  `subscription_id` int NOT NULL AUTO_INCREMENT,
  `primary_user_id` varchar(36) NOT NULL,
  `plan_id` int NOT NULL,
  `activation_date` datetime NOT NULL,
  `expiry_date` datetime NOT NULL COMMENT 'For prepaid, this is fixed. For postpaid, end of billing cycle.',
  `is_active` tinyint(1) DEFAULT '1',
  `price_at_activation` decimal(10,2) NOT NULL,
  `validity_at_activation` int NOT NULL COMMENT 'Validity in days at time of purchase',
  `generating_invoice_id` varchar(36) DEFAULT NULL,
  PRIMARY KEY (`subscription_id`),
  KEY `primary_user_id` (`primary_user_id`),
  KEY `plan_id` (`plan_id`),
  KEY `fk_sub_invoice` (`generating_invoice_id`),
  CONSTRAINT `fk_sub_invoice` FOREIGN KEY (`generating_invoice_id`) REFERENCES `invoices` (`invoice_id`) ON DELETE SET NULL,
  CONSTRAINT `usersubscriptions_ibfk_1` FOREIGN KEY (`primary_user_id`) REFERENCES `users` (`user_id`),
  CONSTRAINT `usersubscriptions_ibfk_2` FOREIGN KEY (`plan_id`) REFERENCES `plans` (`plan_id`)
) ENGINE=InnoDB AUTO_INCREMENT=5292 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40103 SET TIME_ZONE=@OLD_TIME_ZONE */;

/*!40101 SET SQL_MODE=@OLD_SQL_MODE */;
/*!40014 SET FOREIGN_KEY_CHECKS=@OLD_FOREIGN_KEY_CHECKS */;
/*!40014 SET UNIQUE_CHECKS=@OLD_UNIQUE_CHECKS */;
/*!40101 SET CHARACTER_SET_CLIENT=@OLD_CHARACTER_SET_CLIENT */;
/*!40101 SET CHARACTER_SET_RESULTS=@OLD_CHARACTER_SET_RESULTS */;
/*!40101 SET COLLATION_CONNECTION=@OLD_COLLATION_CONNECTION */;
/*!40111 SET SQL_NOTES=@OLD_SQL_NOTES */;

-- Dump completed on 2025-11-02 18:17:33
