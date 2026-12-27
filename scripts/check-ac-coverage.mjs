// Every scenario of the current specs is named by a test, or listed here with its reason
// (platform-skeleton plan §4): `node scripts/check-ac-coverage.mjs`.
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";

const MANUAL = {
  "AC-PLAT-21": "needs GitHub and the test server; recorded in verification.md",
  "AC-PLAT-26": "needs the test server; recorded in verification.md",
  "AC-PLAT-30": "timed by hand on a fresh clone; recorded in verification.md",
  "AC-PLAT-32": "needs the OSS bucket; recorded in verification.md",
};
const PENDING = {
  "AC-PLAT-24": "remote-deploy.sh, plan task 14",
  "AC-PLAT-29": "remote-deploy.sh, plan task 14",
};

const files = execFileSync("git", ["ls-files"], { encoding: "utf8" }).split("\n");
const ids = (file) => readFileSync(file, "utf8").matchAll(/ac[-_][a-z]+[-_]\d{2,}/gi);
const normal = (match) => match[0].toUpperCase().replaceAll("_", "-");

const required = new Map();
for (const file of files.filter((f) => /^openspec\/(?!changes\/archive).*\/spec\.md$/.test(f)))
  for (const [, id] of readFileSync(file, "utf8").matchAll(/^#### Scenario: (AC-[A-Z]+-\d+)/gm))
    required.set(id, file);

const tested = new Set();
const isTest = (f) =>
  /(^|\/)test_\w+\.py$|\.(test|spec)\.tsx?$|^scripts\/tests\/[\w.-]+\.sh$/.test(f);
for (const file of files.filter(isTest)) for (const match of ids(file)) tested.add(normal(match));

const problems = [];
for (const [id, file] of required) {
  const excused = id in MANUAL || id in PENDING;
  if (!tested.has(id) && !excused) problems.push(`${id} has no test (${file})`);
  if (tested.has(id) && excused) problems.push(`${id} has a test; remove it from the exceptions`);
}
for (const id of tested) if (!required.has(id)) problems.push(`${id} is tested but in no spec`);
for (const problem of problems) console.error(problem);
console.log(`scenarios: ${required.size}, tested: ${tested.size}, problems: ${problems.length}`);
process.exit(problems.length ? 1 : 0);
