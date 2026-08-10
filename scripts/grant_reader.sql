DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_roles
        WHERE rolname = 'nl2sql_reader'
    ) THEN

        CREATE ROLE nl2sql_reader
        LOGIN
        PASSWORD 'changeme';

    END IF;
END
$$;


GRANT CONNECT
ON DATABASE retail
TO nl2sql_reader;


GRANT USAGE
ON SCHEMA public
TO nl2sql_reader;


GRANT SELECT
ON ALL TABLES
IN SCHEMA public
TO nl2sql_reader;


ALTER DEFAULT PRIVILEGES
FOR ROLE postgres
IN SCHEMA public
GRANT SELECT
ON TABLES
TO nl2sql_reader;


REVOKE CREATE
ON SCHEMA public
FROM nl2sql_reader;


ALTER ROLE nl2sql_reader
SET statement_timeout = '8s';


ALTER ROLE nl2sql_reader
SET default_transaction_read_only = on;