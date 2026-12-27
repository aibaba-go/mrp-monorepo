// All backend checks against a disposable local database: `node scripts/dev/test-api.mjs`.
// Extra arguments go to pytest, e.g. `-k jobs`.
import { execFileSync } from "node:child_process";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const cwd = join(root, "services/api");
const compose = ["compose", "-p", "mrp-dev", "-f", join(root, "scripts/dev/compose.yaml")];
const name = "mrp_test_local";
const env = {
  ...process.env,
  TEST_DB_HOST: "127.0.0.1",
  TEST_DB_PORT: "25434",
  TEST_DB_NAME: name,
  TEST_DB_USER: "mrp_admin",
  TEST_DB_PASSWORD: "local-only",
  REQUIRE_INTEGRATION: "1",
};
const run = (command, ...args) => execFileSync(command, args, { cwd, env, stdio: "inherit" });

try {
  run("docker", ...compose, "up", "--detach", "--wait");
  const psql = [...compose, "exec", "-T", "db", "psql", "-U", "mrp_admin", "-d", "postgres", "-qtA"];
  run("docker", ...psql, "-c", `DROP DATABASE IF EXISTS ${name}`, "-c", `CREATE DATABASE ${name}`);
  run("uv", "sync", "--frozen");
  run("uv", "run", "ruff", "check", ".");
  run("uv", "run", "ruff", "format", "--check", ".");
  run("uv", "run", "pyright");
  run("uv", "run", "python", "tools/check_boundaries.py");
  run("uv", "run", "pytest", "-q", ...process.argv.slice(2));
} catch (error) {
  if (error.status == null) console.error(error.message);
  process.exit(1);
}
