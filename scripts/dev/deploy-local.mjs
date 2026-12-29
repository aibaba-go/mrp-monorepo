// The test environment on this computer's Docker Desktop, while there is no test server:
//   pnpm deploy:local            deploy the newest commit of develop
//   pnpm deploy:local <commit>   deploy another commit, e.g. origin/feat/x before its merge
// Builds the images from a clean copy of that commit, so uncommitted work is never deployed,
// then runs the same remote-deploy.sh as a server. CI must have passed for the commit.
import { execFileSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import {
  appendFileSync,
  copyFileSync,
  existsSync,
  mkdirSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { homedir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const target = process.env.MRP_TEST_DIR ?? join(homedir(), "mrp-test");
const source = join(root, "temp/deploy-source");
const windows = process.platform === "win32";
const SITES = { "web-pc": "http://mrp.localhost:8090", "web-admin": "http://mrp-admin.localhost:8090" };

const run = (command, args, options) =>
  execFileSync(command, args, { cwd: root, stdio: "inherit", ...options });
const read = (command, args) => execFileSync(command, args, { cwd: root, encoding: "utf8" }).trim();

// On Windows `bash` may be WSL's; use the one that comes with Git.
const bash = windows ? resolve(read("git", ["--exec-path"]), "../../../bin/bash.exe") : "bash";
const env = {
  ...process.env,
  COMPOSE_PROJECT_NAME: "mrp-test",
  DEPLOY_DIR: target,
  PYTHON: windows ? "python" : "python3",
};

function removeSource() {
  if (existsSync(source)) run("git", ["worktree", "remove", "--force", source]);
}

function deploy(ref) {
  run("git", ["fetch", "--quiet", "origin"]);
  const commit = read("git", ["rev-parse", "--verify", `${ref}^{commit}`]);
  console.log(`[deploy] ${read("git", ["log", "-1", "--format=%h %s", commit])}`);
  run(bash, ["scripts/require-ci-success.sh", commit], { env });

  removeSource();
  run("git", ["worktree", "add", "--quiet", "--detach", source, commit]);
  const image = (name) => `ghcr.io/aibaba-go/${name}:${commit}`;
  const build = (name, ...args) =>
    run("docker", ["build", "--quiet", "--tag", image(name), ...args], { cwd: source });
  console.log("[deploy] building images");
  // where the usual server for Debian packages is slow: DEBIAN_MIRROR=http://…
  const mirror = process.env.DEBIAN_MIRROR;
  const fast = mirror ? ["--build-arg", `DEBIAN_MIRROR=${mirror}`] : [];
  build("mrp-be-api", "--build-arg", `APP_VERSION=${commit}`, ...fast, "services/api");
  build("mrp-backup", "--file", "scripts/docker/backup.Dockerfile", "scripts/docker");
  for (const app of Object.keys(SITES)) {
    const file = "scripts/docker/frontend.Dockerfile";
    build(`mrp-fe-${app}`, "--file", file, "--build-arg", `APP=${app}`, ".");
  }

  mkdirSync(join(target, "backups"), { recursive: true });
  const files = [
    "compose.yaml",
    "Caddyfile",
    "db-roles.sql",
    "pg_hba.conf",
    "replace-api.sh",
    "remote-deploy.sh",
  ];
  for (const file of files) copyFileSync(join(source, "scripts/deploy", file), join(target, file));
  const override = join(source, "scripts/deploy/compose.local-test.yaml");
  copyFileSync(override, join(target, "compose.override.yaml"));
  // Values that are already there stay: the database was created with them. A later version may
  // need another one.
  const envFile = join(target, ".env");
  if (!existsSync(envFile)) writeFileSync(envFile, "", { mode: 0o600 });
  const current = readFileSync(envFile, "utf8");
  const password = () => randomBytes(24).toString("hex");
  const values = {
    POSTGRES_PASSWORD: password(),
    DB_PASSWORD: password(),
    DB_MIGRATE_PASSWORD: password(),
    DB_DISPATCHER_PASSWORD: password(),
    DB_AUTH_PASSWORD: password(),
    APP_HOST: SITES["web-pc"],
    ADMIN_HOST: SITES["web-admin"],
    BACKUP_LOCAL_ONLY: "1",
  };
  for (const [name, value] of Object.entries(values))
    if (!new RegExp(`^${name}=`, "m").test(current)) appendFileSync(envFile, `${name}=${value}\n`);
  // Git Bash must not rewrite the paths that are meant for a container.
  const deployEnv = { ...env, MSYS_NO_PATHCONV: "1" };
  run(bash, ["remote-deploy.sh", commit], { cwd: target, env: deployEnv });
  for (const site of Object.values(SITES))
    run(bash, ["scripts/smoke-check.sh", site, commit], { env });

  console.log("\n[deploy] ready");
  for (const [app, site] of Object.entries(SITES)) console.log(`[deploy]   ${app}: ${site}`);
}

try {
  deploy(process.argv[2] ?? "origin/develop");
} catch (error) {
  console.error(`[deploy] failed: ${error.message.split("\n")[0]}`);
  process.exitCode = 1;
} finally {
  removeSource();
  rmSync(source, { recursive: true, force: true });
}
