-- Runs once, the first time the database volume is created.
-- A separate database for the test suite, so tests never touch your data.
CREATE DATABASE neo_erp_test OWNER neo;
