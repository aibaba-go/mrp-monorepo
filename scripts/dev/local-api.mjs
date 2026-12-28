// How the backend on this computer reaches the throwaway database of compose.yaml.
//   node scripts/dev/local-api.mjs operator create ops     any command of app.cli
import { spawnSync } from "node:child_process";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

export const root = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
export const api = resolve(root, "services/api");
export const password = "local-only";
export const URLS = {
  "web-pc": "http://127.0.0.1:5184",
  "web-admin": "http://127.0.0.1:5185",
};

export const database = (user) => ({
  ...process.env,
  DB_HOST: "127.0.0.1",
  DB_PORT: "25434",
  DB_NAME: "mrp_dev",
  DB_USER: user,
  DB_PASSWORD: password,
  APP_VERSION: "local",
  PYTHONUNBUFFERED: "1",
});

export const apiEnv = {
  ...database("mrp_app"),
  DB_AUTH_PASSWORD: password,
  APP_HOST: URLS["web-pc"],
};

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const args = ["run", "--no-sync", "python", "-m", "app.cli", ...process.argv.slice(2)];
  const { status } = spawnSync("uv", args, { cwd: api, env: apiEnv, stdio: "inherit" });
  process.exitCode = status ?? 1;
}
