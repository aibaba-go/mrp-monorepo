import { execSync } from "node:child_process";
import { fileURLToPath } from "node:url";

import { test as base, expect, type Browser, type Page } from "@playwright/test";

/** Addresses of the running system; `pnpm dev` by default, the container stack in CI. */
export const APP = process.env.E2E_APP_URL ?? "http://127.0.0.1:5184";
export const ADMIN = process.env.E2E_ADMIN_URL ?? "http://127.0.0.1:5185";
const CLI = process.env.E2E_CLI ?? "node scripts/dev/local-api.mjs";

const PASSWORD = "e2e-long-enough";
/** The tests leave their companies behind, so every run uses names of its own. */
export const unique = (name: string) =>
  `${name}-${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}`;

export interface Person {
  name: string;
  email: string;
  password: string;
}
export function person(name: string): Person {
  return { name, email: `${unique(name.toLowerCase())}@example.com`, password: PASSWORD };
}

const pages: Page[] = [];

/** Like that of Playwright. When a test fails it prints what every window showed: the report of
 * Playwright has only the first one, which is mostly that of the operator. */
export const test = base.extend<{ windows: void }>({
  windows: [
    // eslint-disable-next-line no-empty-pattern -- Playwright wants a pattern here
    async ({}, use, info) => {
      pages.length = 0;
      await use();
      if (info.status === info.expectedStatus) return;
      for (const page of pages.filter((one) => !one.isClosed())) {
        const shown = await page.locator("body").ariaSnapshot({ timeout: 2000 }).catch(String);
        const log = await page
          .evaluate(() => (window as unknown as { log: string[] }).log.slice(-14).join("\n"))
          .catch(String);
        console.log(`EVENTS ${page.url()}\n${log}\nEVENTS-END`);
        console.log(`---- ${page.url().replace(/#.*/, "")}
${shown}`);
      }
    },
    { auto: true },
  ],
});

export async function newPage(browser: Browser, options: object = {}): Promise<Page> {
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    locale: "en-US",
    ...options,
  });
  context.on("page", (page) => pages.push(page)); // also those that a test opens itself
  await context.addInitScript(() => {
    const log: string[] = ((window as unknown as { log: string[] }).log = []);
    const name = (target: EventTarget | null) => {
      const one = target as HTMLElement | null;
      const button = one?.closest?.("button");
      return button
        ? `button:${button.textContent}`
        : `${one?.tagName}.${String(one?.className).slice(0, 60)}`;
    };
    for (const kind of ["mousedown", "mouseup", "click", "submit"])
      window.addEventListener(
        kind,
        (event) => {
          const { clientX: x, clientY: y } = event as MouseEvent;
          const modal = document.querySelector(".ant-modal");
          const box = modal?.getBoundingClientRect();
          log.push(
            `${kind} ${Math.round(performance.now())} at ${x},${y} ${name(event.target)}` +
              ` modal=${modal?.className ?? ""} ${box ? [box.x, box.y, box.width, box.height].map(Math.round).join(",") : ""}` +
              ` page=${document.documentElement.scrollHeight}`,
          );
        },
        true,
      );
  });
  return context.newPage();
}

/** A signed-in operator of the platform. */
export async function operator(browser: Browser): Promise<Page> {
  const username = unique("e2e");
  execSync(`${CLI} operator create ${username}`, {
    cwd: fileURLToPath(new URL("../../..", import.meta.url)),
    input: `${PASSWORD}\n`,
    stdio: ["pipe", "ignore", "inherit"],
  });
  const page = await newPage(browser);
  await page.goto(ADMIN);
  await page.getByLabel("User name").fill(username);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  // checking a password is slow on purpose, and all tests begin with it at once
  await expect(page.getByRole("heading", { name: "Companies" })).toBeVisible({ timeout: 20_000 });
  return page;
}

/** Reads the link that is shown once, and closes its dialog. */
export async function takeLink(page: Page): Promise<string> {
  const link = new URL(await page.getByLabel("Link", { exact: true }).inputValue());
  await page.getByRole("button", { name: "Close" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  return APP + link.pathname + link.hash; // the stack in CI does not know its port
}

export async function openCompany(ops: Page, company: string, email: string): Promise<string> {
  await ops.getByRole("button", { name: "Open company" }).click();
  await ops.getByLabel("Company name").fill(company);
  await ops.getByLabel("Email of the administrator").fill(email);
  await ops.getByRole("dialog").getByRole("button", { name: "Open company" }).click();
  return takeLink(ops);
}

export async function createAccount(page: Page, link: string, who: Person) {
  await page.goto(link);
  await page.getByLabel("Your name").fill(who.name);
  await page.getByLabel("New password").fill(who.password);
  await page.getByLabel("Repeat the password").fill(who.password);
  await page.getByRole("button", { name: "Create account and join" }).click();
  await expect(page.getByText(`Hello, ${who.name}`)).toBeVisible();
}

export async function signIn(page: Page, who: Person, password = who.password) {
  await page.goto(`${APP}/sign-in`);
  await page.getByLabel("Email").fill(who.email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}

/** True when the page can be used without scrolling sideways. */
export const fits = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
