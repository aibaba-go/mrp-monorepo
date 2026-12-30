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
const inDialog = (page: Page, name: string) =>
  page.getByRole("dialog").getByRole("button", { name, exact: true }).click();
const closed = (page: Page) => expect(page.getByRole("dialog")).toHaveCount(0);

/** Waits for the answer: the message of an earlier save may still be there. */
async function save(page: Page, button: string) {
  const saved = page.waitForResponse((response) => response.request().method() === "PATCH");
  await page.getByRole("button", { name: button }).click();
  expect((await saved).status()).toBe(200);
}

test("AC-SAL-19, 21, 22, 25, 26, 28, 35 from a quotation to a confirmed order", async ({
  browser,
}) => {
  test.setTimeout(150_000);
  const ann = person("Ann");
  const ops = await operator(browser);
  const page = await newPage(browser, { viewport: { width: 1280, height: 800 } });
  await createAccount(page, await openCompany(ops, unique("Company"), ann.email), ann);

  // two items and the BOM of one of them, from tables
  const load = async (list: string, name: string, table: string, missing?: RegExp) => {
    await menu(page, list);
    await page.getByRole("button", { name: "Import", exact: true }).click();
    const file = { name, mimeType: "text/csv", buffer: Buffer.from(table) };
    await page.getByLabel("Choose a file").setInputFiles(file);
    if (missing) await page.getByRole("checkbox", { name: missing }).check();
    await page.getByRole("button", { name: "Check" }).click();
    await page.getByRole("button", { name: /^Import \d+ rows/ }).click();
    await expect(page.getByRole("link", { name: "To the list" })).toBeVisible();
  };
  const items = "Name,Group,Unit,Source\nTable,Tables,pcs,made\nTable leg,Parts,pcs,purchased\n";
  await load("Items", "items.csv", items, /Create groups/);
  await load("BOMs", "boms.csv", "Product,Part,Quantity\nTable,Table leg,4\n");

  await menu(page, "Customers");
  await page.getByRole("button", { name: "New customer" }).click();
  await page.getByRole("textbox", { name: "Name", exact: true }).fill("Furniture World");
  await page.getByRole("button", { name: "Save customer" }).click();
  await page.getByRole("button", { name: "New quotation" }).click();
  await page.getByRole("dialog").getByLabel("Title").fill("Tables");
  await inDialog(page, "Begin quotation");
  await page.getByRole("button", { name: "Add a product" }).click();
  await page.getByRole("combobox", { name: "Item" }).click();
  await page
    .getByTitle(/Table$/)
    .last()
    .click();
  await page.getByLabel("Quantity 1").fill("5");
  await page.getByLabel("Price 1").fill("70");
  await save(page, "Save quotation");
  await page.getByRole("button", { name: "Mark as sent" }).click();
  await inDialog(page, "Mark as sent");
  await closed(page);
  await page.getByRole("button", { name: "Accepted", exact: true }).click();
  await inDialog(page, "Accepted");
  await closed(page);

  // the BOM changes after it was quoted
  await menu(page, "BOMs");
  await page.getByRole("link", { name: "Table", exact: true }).click();
  await page
    .getByLabel(/^Quantity/)
    .first()
    .fill("3");
  await save(page, "Save BOM");

  await menu(page, "Quotations");
  await page.getByRole("link", { name: "Tables" }).click();
  await page.getByRole("button", { name: "Make an order" }).click();
  await expect(page.getByRole("heading", { name: "CO00001 Furniture World" })).toBeVisible();
  await page.getByLabel("Delivery date", { exact: true }).fill("2020-01-15");
  await expect(page.getByText("This day is over.")).toBeVisible();
  await expect(page.getByText("374.50 THB")).toBeVisible(); // 350 and 7 %
  await save(page, "Save order");
  expect(await fits(page)).toBe(true);
  await page.getByRole("button", { name: "Confirm order" }).click();
  await inDialog(page, "Confirm order");
  await closed(page);
  await expect(page.getByRole("link", { name: "BOM BO00001, version 1" })).toBeVisible();
  await page.getByRole("button", { name: "Use current BOMs" }).click();
  await inDialog(page, "Use current BOMs");
  await closed(page);
  await expect(page.getByRole("link", { name: "BOM BO00001, version 2" })).toBeVisible();
  await page.getByLabel("Quantity", { exact: true }).fill("6");
  await expect(page.getByText("449.40 THB")).toBeVisible();
  await save(page, "Save order");

  await page.getByRole("link", { name: "QT00001" }).click();
  await page.getByRole("button", { name: "Take back" }).click();
  await expect(page.getByText(/still in use: CO00001 Furniture World/)).toBeVisible();

  await menu(page, "Customer orders");
  const row = page.getByRole("row", { name: /CO00001/ });
  await expect(row).toContainText("Overdue");
  await expect(row).toContainText("449.40 THB");
  expect(await fits(page)).toBe(true);
  await page.getByRole("link", { name: "CO00001" }).click();
  await page.getByRole("button", { name: "Cancel order" }).click();
  await inDialog(page, "Cancel order");
  await closed(page);
  await expect(page.getByText("Canceled", { exact: true })).toBeVisible();
  await menu(page, "Customer orders");
  await expect(page.getByText("There are no orders yet")).toBeVisible();

  await menu(page, "Action log");
  await expect(
    page.getByRole("row", { name: /Customer order: CO00001.*Confirmed → Canceled/ }),
  ).toBeVisible();
});
