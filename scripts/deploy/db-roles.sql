-- Database accounts. Idempotent; run by a superuser before migrations, on servers by
-- remote-deploy.sh and locally by `pnpm dev`. Passwords come from the environment of psql,
-- so they never appear on a command line.
--   mrp_migrator  owns the schema and everything in it; runs Alembic
--   mrp_app       the backend at runtime; reads and writes the rows of the current company
--   mrp_dispatcher  the worker, only to claim and finish jobs of all companies; it cannot
--                 read business data (FR-PLAT-16, granted by migration 0002)
\set ON_ERROR_STOP on
\set migrate_password ''
\set app_password ''
\set dispatcher_password ''
\getenv migrate_password DB_MIGRATE_PASSWORD
\getenv app_password DB_PASSWORD
\getenv dispatcher_password DB_DISPATCHER_PASSWORD
SELECT '' IN (:'migrate_password', :'app_password', :'dispatcher_password') AS missing \gset
\if :missing
  \warn 'db-roles: DB_MIGRATE_PASSWORD, DB_PASSWORD or DB_DISPATCHER_PASSWORD is empty'
  SELECT 1 / 0;
\endif

SELECT format('CREATE ROLE %I', name)
FROM unnest(ARRAY['mrp_migrator', 'mrp_app', 'mrp_dispatcher']) AS name
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = name) \gexec
ALTER ROLE mrp_migrator LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS
  PASSWORD :'migrate_password';
ALTER ROLE mrp_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS
  PASSWORD :'app_password';
ALTER ROLE mrp_dispatcher LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS
  PASSWORD :'dispatcher_password';

SELECT format('REVOKE ALL ON DATABASE %I FROM PUBLIC', current_database()) \gexec
SELECT format('GRANT CONNECT, CREATE ON DATABASE %I TO mrp_migrator', current_database()) \gexec
SELECT format('GRANT CONNECT ON DATABASE %I TO mrp_app, mrp_dispatcher', current_database()) \gexec
