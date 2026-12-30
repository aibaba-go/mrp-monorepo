import { expect, type Page } from "@playwright/test";

import {
  createAccount,
  fits,
  newPage,
  openCompany,
  operator,
  person,
  test,
  unique,
} from "./system";

async function choose(page: Page, field: string, option: string) {
  await page.getByRole("combobox", { name: field }).press("ArrowDown"); // opens the list
  await page.locator(".ant-select-item-option").filter({ hasText: option }).click();
}

const menu = (page: Page, name: string) =>
  page.getByRole("menuitem", { name, exact: true }).getByRole("link").click();

/** Waits for the answer: the message of an earlier save may still be there. */
async function save(page: Page, button: string) {
  const saved = page.waitForResponse((response) => response.request().method() === "PATCH");
  await page.getByRole("button", { name: button }).click();
  expect((await saved).status()).toBe(200);
}

test("AC-INQ-01, 03, 05, 07, 09, 10 from an inquiry to a draft with a BOM", async ({ browser }) => {
  test.setTimeout(120_000);
  const ann = person("Ann");
  const ops = await operator(browser);
  const page = await newPage(browser, { viewport: { width: 1280, height: 800 } });
  await createAccount(page, await openCompany(ops, unique("Company"), ann.email), ann);

  await menu(page, "Customers");
  await page.getByRole("button", { name: "New customer" }).click();
  await page.getByRole("textbox", { name: "Name", exact: true }).fill("Furniture World");
  await page.getByRole("button", { name: "Save customer" }).click();
  await expect(page.getByRole("heading", { name: "CU00001 Furniture World" })).toBeVisible();

  await page.getByRole("button", { name: "New inquiry" }).click();
  await page.getByLabel("Title").fill("Oak tables");
  await page.getByLabel("Description").fill("Oak table 120 × 60");
  await page.getByLabel("Quantities").fill("500, 100, 200");
  await page.getByRole("button", { name: "Save inquiry" }).click();
  await expect(page.getByRole("heading", { name: "IQ00001 Oak tables" })).toBeVisible();
  await expect(page.getByLabel("Quantities")).toHaveValue("100, 200, 500");
  expect(await fits(page)).toBe(true);

  await page.getByRole("button", { name: "New draft item" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Make draft" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByRole("link", { name: /^A00001 Oak table 120 × 60$/ })).toBeVisible();
  await choose(page, "Status", "In evaluation");
  await save(page, "Save inquiry");
  await page.getByRole("link", { name: "New BOM" }).click();
  await expect(page.getByRole("heading", { name: "New BOM" })).toBeVisible();
  await page.goBack();
  await expect(page.getByText("Draft", { exact: true })).toBeVisible();

  await choose(page, "Status", "Lost");
  await page.getByLabel("Why it was lost").fill("Price");
  await save(page, "Save inquiry");

  await page.getByRole("link", { name: "CU00001 Furniture World" }).click();
  const inquiries = page.getByRole("region", { name: "Inquiries" });
  await expect(inquiries.getByRole("row", { name: /IQ00001.*Lost/ })).toBeVisible();
  await page.getByRole("button", { name: "Delete customer" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete customer" }).click();
  await expect(page.getByText(/still in use: IQ00001 Oak tables/)).toBeVisible();
  await page.getByRole("button", { name: "Cancel" }).click();

  await menu(page, "Action log");
  await expect(
    page.getByRole("row", { name: /Inquiry: IQ00001 Oak tables.*In evaluation → Lost/ }),
  ).toBeVisible();
});
