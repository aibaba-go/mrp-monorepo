import { expect } from "@playwright/test";

import { test } from "./system";

const APP = process.env.E2E_APP_URL ?? "http://127.0.0.1:5184";
const APPS = {
  "web-pc": `${APP}/status`,
  "web-admin": `${process.env.E2E_ADMIN_URL ?? "http://127.0.0.1:5185"}/status`,
};

for (const [app, url] of Object.entries(APPS)) {
  test(`${app}: AC-PLAT-11 the status page shows that the system runs`, async ({ page }) => {
    const errors: string[] = [];
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("console", (message) => {
      if (message.type() === "error") errors.push(message.text());
    });
    await page.goto(url);
    await expect(page.getByText("The system is running")).toBeVisible();
    await expect(page.getByText(/^Version \S+/)).toBeVisible();
    expect(errors).toEqual([]);
  });

  test(`${app}: AC-PLAT-12 the backend cannot be reached`, async ({ page }) => {
    await page.route("**/api/**", (route) => route.abort());
    await page.goto(url);
    await expect(page.getByText("Cannot reach the server")).toBeVisible();
    await page.unroute("**/api/**");
    await page.getByRole("button", { name: "Retry" }).click();
    await expect(page.getByText("The system is running")).toBeVisible();
  });

  test(`${app}: AC-PLAT-13 Thai stays after a reload`, async ({ page }) => {
    await page.goto(url);
    await page.getByRole("combobox", { name: "Language" }).press("ArrowDown"); // opens the list
    await page.getByTitle("ไทย").click();
    await expect(page.getByText("ระบบทำงานปกติ")).toBeVisible();
    await page.reload();
    await expect(page.getByText("ระบบทำงานปกติ")).toBeVisible();
  });
}

test("the first visit uses the browser language", async ({ browser }) => {
  const context = await browser.newContext({ locale: "zh-CN", ignoreHTTPSErrors: true });
  const page = await context.newPage();
  await page.goto(APPS["web-pc"]);
  await expect(page.getByText("系统运行正常")).toBeVisible();
  await context.close();
});
