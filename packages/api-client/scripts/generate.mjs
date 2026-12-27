// Regenerate the API contract and the typed client from the backend (FR-PLAT-05):
// `pnpm generate:api-client`. Needs uv for the backend; no database.
import { execFileSync } from "node:child_process";
import { createRequire } from "node:module";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, "../../..");
const contract = join(root, "docs/30-design/openapi.json");
const schema = join(root, "packages/api-client/src/generated/schema.ts");

const run = (command, args, cwd) => execFileSync(command, args, { cwd, stdio: "inherit" });

run("uv", ["run", "python", "-m", "app.export_openapi", contract], join(root, "services/api"));
const manifest = createRequire(import.meta.url).resolve("openapi-typescript/package.json");
run(process.execPath, [join(dirname(manifest), "bin/cli.js"), contract, "-o", schema], root);
