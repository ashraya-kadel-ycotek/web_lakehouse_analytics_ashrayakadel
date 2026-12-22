-- 1. Create separate application roles

CREATE ROLE airflow_user LOGIN PASSWORD :'airflow_password';
CREATE ROLE lakekeeper_user LOGIN PASSWORD :'lakekeeper_password';
CREATE ROLE ducklake_user LOGIN PASSWORD :'ducklake_password';

CREATE ROLE serving_owner NOLOGIN;
CREATE ROLE serving_writer LOGIN PASSWORD :'serving_writer_password';
CREATE ROLE powerbi_reader LOGIN PASSWORD :'powerbi_reader_password';


-- 2. Create four separate databases

CREATE DATABASE airflow_metadata OWNER airflow_user;
CREATE DATABASE lakekeeper_metadata OWNER lakekeeper_user;
CREATE DATABASE ducklake_catalog OWNER ducklake_user;
CREATE DATABASE analytics_serving OWNER serving_owner;


-- 3. Restrict access to the serving database

REVOKE CONNECT ON DATABASE analytics_serving FROM PUBLIC;

GRANT CONNECT ON DATABASE analytics_serving
TO serving_writer, powerbi_reader;


-- 4. Configure the Power BI serving schema

\connect analytics_serving

CREATE SCHEMA gold AUTHORIZATION serving_owner;


-- 5. Give the publishing account permission to manage Gold tables

GRANT USAGE, CREATE ON SCHEMA gold TO serving_writer;


-- 6. Give Power BI read-only access

GRANT USAGE ON SCHEMA gold TO powerbi_reader;


-- 7. Automatically grant Power BI read access to future tables
-- created by serving_writer

ALTER DEFAULT PRIVILEGES
FOR ROLE serving_writer
IN SCHEMA gold
GRANT SELECT ON TABLES TO powerbi_reader;
