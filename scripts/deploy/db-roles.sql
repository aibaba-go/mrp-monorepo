-- Database accounts. Idempotent; run by a superuser before migrations, on servers by
-- remote-deploy.sh and locally by `pnpm dev`. Passwords come from the environment of psql,
-- so they never appear on a command line.
--   mrp_migrator  owns the schema and everything in it; runs Alembic
--   mrp_app       the backend at runtime; reads and writes the rows of the current company
--   mrp_dispatcher  the worker, only to claim and finish jobs of all companies; it cannot
--                 read business data (FR-PLAT-16, granted by migration 0002)
--   mrp_auth      the API, for sign-in, sessions and opening companies; it cannot read
--                 business data, and mrp_app cannot read its tables (migration 0003)
\set ON_ERROR_STOP on
\set migrate_password ''
\set app_password ''
\set dispatcher_password ''
\set auth_password ''
\getenv migrate_password DB_MIGRATE_PASSWORD
\getenv app_password DB_PASSWORD
\getenv dispatcher_password DB_DISPATCHER_PASSWORD
\getenv auth_password DB_AUTH_PASSWORD
SELECT '' IN (:'migrate_password', :'app_password', :'dispatcher_password', :'auth_password')
  AS missing \gset
\if :missing
  \warn 'db-roles: a password is empty: DB_MIGRATE_, DB_, DB_DISPATCHER_ or DB_AUTH_PASSWORD'
  SELECT 1 / 0;
\endif

SELECT format('CREATE ROLE %I', name)
FROM unnest(ARRAY['mrp_migrator', 'mrp_app', 'mrp_dispatcher', 'mrp_auth']) AS name
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = name) \gexec
ALTER ROLE mrp_migrator LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS
  PASSWORD :'migrate_password';
ALTER ROLE mrp_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS
  PASSWORD :'app_password';
ALTER ROLE mrp_dispatcher LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS
  PASSWORD :'dispatcher_password';
ALTER ROLE mrp_auth LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS
  PASSWORD :'auth_password';

SELECT format('REVOKE ALL ON DATABASE %I FROM PUBLIC', current_database()) \gexec
SELECT format('GRANT CONNECT, CREATE ON DATABASE %I TO mrp_migrator', current_database()) \gexec
SELECT format('GRANT CONNECT ON DATABASE %I TO mrp_app, mrp_dispatcher, mrp_auth',
  current_database()) \gexec
