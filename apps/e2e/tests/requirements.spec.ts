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

test("AC-PUR-05, 06, 31, AC-INV-12 what is missing becomes a purchase order", async ({
  browser,
}) => {
  test.setTimeout(150_000);
  const ann = person("Ann");
  const ops = await operator(browser);
  const page = await newPage(browser, { viewport: { width: 1280, height: 800 } });
  await createAccount(page, await openCompany(ops, unique("Company"), ann.email), ann);

  const load = async (kind: string, table: string, missing?: RegExp) => {
    await page.goto(page.url().replace(/(\/c\/[^/]+).*/, `$1/import/${kind}`));
    const file = { name: `${kind}.csv`, mimeType: "text/csv", buffer: Buffer.from(table) };
    await page.getByLabel("Choose a file").setInputFiles(file);
    if (missing) await page.getByRole("checkbox", { name: missing }).check();
    await page.getByRole("button", { name: "Check" }).click();
    await page.getByRole("button", { name: /^Import \d+ rows/ }).click();
    await expect(page.getByRole("link", { name: "To the list" })).toBeVisible();
  };
  await menu(page, "Items");
  const items =
    "Name,Group,Unit,Source,Reorder point\nTable top,Parts,pcs,purchased,\n" +
    "Varnish,Parts,l,purchased,10\n";
  await load("items", items, /Create groups/);
  await load("vendors", "Name\nWood Inc.\nChemicals Inc.\n");
  await load(
    "purchase-terms",
    "Item,Vendor,Price,Lead time\nTable top,Wood Inc.,5,3\nVarnish,Chemicals Inc.,3,1\n",
  );
  await load("customers", "Name\nFurniture World\n");

  await menu(page, "Customers");
  await page.getByRole("link", { name: "Furniture World" }).click();
  await page.getByRole("button", { name: "New order" }).click();
  await page.getByRole("button", { name: "Add a product" }).click();
  await page.getByRole("combobox", { name: "Item" }).click();
  await page
    .getByTitle(/Table top$/)
    .last()
    .click();
  await page.getByLabel("Quantity", { exact: true }).fill("50");
  await page.getByLabel("Price", { exact: true }).fill("9");
  const saved = page.waitForResponse((response) => response.request().method() === "PATCH");
  await page.getByRole("button", { name: "Save order" }).click();
  expect((await saved).status()).toBe(200);
  await page.getByRole("button", { name: "Confirm order" }).click();
  await inDialog(page, "Confirm order");
  await closed(page);
  await page.getByRole("button", { name: "Book goods" }).click();
  await expect(page.getByRole("region", { name: "Goods" })).toContainText("Missing");

  await menu(page, "Requirements");
  await expect(page.getByRole("row", { name: /Table top.*CO00001.*Late.*50 pcs/ })).toBeVisible();
  expect(await fits(page)).toBe(true);
  await page.getByRole("checkbox", { name: "Choose Table top" }).check();
  await page.getByRole("tab", { name: /^Below the reorder point/ }).click();
  await page.getByRole("checkbox", { name: "Choose Varnish" }).check();
  await page.getByRole("button", { name: "Make purchase orders (2 vendors)" }).click();
  await expect(page.getByRole("link", { name: "PO00002" })).toBeVisible();
  await page.getByRole("tab", { name: /^For orders/ }).click();
  // it is still missing, but nobody buys it twice
  await expect(page.getByLabel("To buy: Table top")).toHaveValue("0");

  for (const code of ["PO00001", "PO00002"]) {
    await menu(page, "Purchase orders");
    await page.getByRole("link", { name: code }).click();
    await page.getByRole("button", { name: "Mark as ordered" }).click();
    await inDialog(page, "Mark as ordered");
    await closed(page);
  }
  await menu(page, "Requirements");
  await expect(page.getByText("Nothing is missing for orders")).toBeVisible();
  await page.getByRole("tab", { name: /^Below the reorder point/ }).click();
  await expect(page.getByText("Nothing is below its reorder point")).toBeVisible();
  await menu(page, "Customer orders");
  await expect(page.getByRole("row", { name: /CO00001.*Preparing/ })).toBeVisible();
});
