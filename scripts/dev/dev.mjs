// `pnpm dev`: database, migrations, API, one worker and both frontends (FR-PLAT-11).
// Ctrl+C stops everything except the database container, which keeps its data.
import { execFileSync, spawn } from "node:child_process";
import { readFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const api = join(root, "services/api");
const windows = process.platform === "win32";
const compose = ["compose", "-p", "mrp-dev", "-f", join(root, "scripts/dev/compose.yaml")];
const password = "local-only"; // the throwaway local database of compose.yaml
const URLS = {
  "web-pc": "http://127.0.0.1:5184",
  "web-admin": "http://127.0.0.1:5185",
};

const database = (user) => ({
  ...process.env,
  DB_HOST: "127.0.0.1",
  DB_PORT: "25434",
  DB_NAME: "mrp_dev",
  DB_USER: user,
  DB_PASSWORD: password,
  APP_VERSION: "local",
  PYTHONUNBUFFERED: "1",
});

function step(title, command, args, options = {}) {
  console.log(`[dev] ${title}`);
  try {
    execFileSync(command, args, { cwd: root, stdio: ["pipe", "inherit", "inherit"], ...options });
  } catch (error) {
    const hint =
      error.code === "ENOENT"
        ? `"${command}" was not found. Install it (see README.md) and open a new terminal.`
        : `"${command} ${args.join(" ")}" failed.`;
    console.error(`[dev] ${hint}`);
    process.exit(1);
  }
}

step("database", "docker", [...compose, "up", "--detach", "--wait"]);
step(
  "database accounts",
  "docker",
  [
    ...[...compose, "exec", "-T"],
    ...["DB_PASSWORD", "DB_MIGRATE_PASSWORD", "DB_DISPATCHER_PASSWORD", "DB_AUTH_PASSWORD"].flatMap((name) => [
      "-e",
      `${name}=${password}`,
    ]),
    ...["db", "psql", "-qtX", "-U", "mrp_admin", "-d", "mrp_dev"],
  ],
  { input: readFileSync(join(root, "scripts/deploy/db-roles.sql")) },
);
step("backend packages", "uv", ["sync", "--frozen"], { cwd: api });
const migrate = ["run", "--no-sync", "alembic", "upgrade", "head"];
step("migrations", "uv", migrate, { cwd: api, env: database("mrp_migrator") });

const children = new Map();
let stopping = false;

function stop(code) {
  if (stopping) return;
  stopping = true;
  for (const child of children.values()) {
    if (child.exitCode !== null) continue;
    // Each service starts processes of its own; stop the whole tree.
    if (windows) spawn("taskkill", ["/pid", String(child.pid), "/T", "/F"], { stdio: "ignore" });
    else process.kill(-child.pid, "SIGTERM");
  }
  process.exitCode = code;
}

function start(name, command, args, options) {
  const child = spawn(command, args, {
    ...options,
    stdio: ["ignore", "pipe", "pipe"],
    detached: !windows,
  });
  children.set(name, child);
  for (const stream of [child.stdout, child.stderr]) {
    let rest = "";
    stream.setEncoding("utf8").on("data", (chunk) => {
      const lines = (rest + chunk).split(/\r?\n/);
      rest = lines.pop();
      for (const line of lines) if (line) console.log(`[${name}] ${line}`);
    });
  }
  child.on("exit", (code) => {
    if (stopping) return;
    console.error(`[dev] ${name} stopped (${code}); stopping everything`);
    stop(1);
  });
}

const run = ["run", "--no-sync"];
const backend = { cwd: api, env: database("mrp_app") };
const uvicorn = ["uvicorn", "app.main:app", "--port", "8020", "--no-access-log"];
const apiEnv = { ...backend.env, DB_AUTH_PASSWORD: password, APP_HOST: URLS["web-pc"] };
const reload = ["--reload", "--reload-dir", "app"];
start("api", "uv", [...run, ...uvicorn, ...reload], { cwd: api, env: apiEnv });
const worker = { cwd: api, env: { ...backend.env, DB_DISPATCHER_PASSWORD: password } };
start("worker", "uv", [...run, "python", "-m", "app.cli", "worker"], worker);
for (const app of Object.keys(URLS)) {
  const cwd = join(root, "apps", app);
  start(app, process.execPath, [join(cwd, "node_modules/vite/bin/vite.js")], { cwd });
}

process.on("SIGINT", () => stop(0));
process.on("SIGTERM", () => stop(0));

async function ready(url) {
  try {
    const status = await fetch(`${url}/api/v1/health/ready`);
    return status.ok && (await fetch(url)).ok;
  } catch {
    return false;
  }
}

for (const url of Object.values(URLS)) {
  while (!stopping && !(await ready(url))) await new Promise((done) => setTimeout(done, 500));
}
if (!stopping) {
  console.log("\n[dev] ready");
  for (const [app, url] of Object.entries(URLS)) console.log(`[dev]   ${app}: ${url}`);
}
