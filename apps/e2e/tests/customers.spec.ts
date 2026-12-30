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

const menu = (page: Page, name: string) =>
  page.getByRole("menuitem", { name, exact: true }).getByRole("link").click();

test("AC-CRM-01, 02, 08, 14, 16, 19 a customer and a call", async ({ browser }) => {
  test.setTimeout(120_000);
  const ann = person("Ann");
  const ops = await operator(browser);
  const page = await newPage(browser, {
    viewport: { width: 1280, height: 800 },
  });
  await createAccount(page, await openCompany(ops, unique("Company"), ann.email), ann);

  await menu(page, "Customers");
  await page.getByRole("button", { name: "New customer" }).click();
  await page.getByRole("textbox", { name: "Name", exact: true }).fill("Furniture World");
  await page.getByLabel("Next contact").fill("2026-01-05");
  await page.getByRole("button", { name: "Add an address" }).click();
  await page
    .getByRole("group", { name: "Address 1" })
    .getByLabel("Address", { exact: true })
    .fill("99/1 Bang Na-Trat Road");
  await page.getByRole("button", { name: "Add a contact" }).click();
  await page.getByLabel("Name of the contact 1").fill("Mali");
  await page.getByRole("button", { name: "Save customer" }).click();
  await expect(page.getByRole("heading", { name: "CU00001 Furniture World" })).toBeVisible();
  await expect(page.getByRole("checkbox", { name: "Default of its kind" })).toBeChecked();
  expect(await fits(page)).toBe(true);

  await menu(page, "To contact today");
  await expect(page.getByRole("row", { name: /Furniture World/ })).toContainText("Ann");
  await page.getByRole("link", { name: "Furniture World" }).click();

  await page.getByLabel("Notes").fill("Pays late");
  await page.getByRole("button", { name: "Write down a contact" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("What was said").fill("Wants 200 tables");
  await dialog.getByRole("button", { name: "In a week" }).click();
  await dialog.getByRole("button", { name: "Save contact" }).click();
  await expect(dialog).toHaveCount(0);
  await expect(page.getByRole("row", { name: /Phone call.*Wants 200 tables.*Ann/ })).toBeVisible();
  // not the message: that of the first save may still be there
  const saved = page.waitForResponse((response) => response.request().method() === "PATCH");
  await page.getByRole("button", { name: "Save customer" }).click();
  expect((await saved).status()).toBe(200);
  await page.reload();
  await expect(page.getByLabel("Notes")).toHaveValue("Pays late");

  await menu(page, "To contact today");
  await expect(page.getByText("Nobody is waiting for you today")).toBeVisible();

  await menu(page, "Contacts");
  await page.getByRole("searchbox").fill("mali");
  await page.getByRole("searchbox").press("Enter");
  await page
    .getByRole("row", { name: /Mali/ })
    .getByRole("link", { name: "Furniture World" })
    .click();

  await page.getByRole("button", { name: "Delete customer" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete customer" }).click();
  await expect(page.getByText("There are no customers yet")).toBeVisible();

  await menu(page, "Action log");
  await expect(
    page.getByRole("row", {
      name: /CU00001 Furniture World.*Wants 200 tables/,
    }),
  ).toBeVisible();
});
