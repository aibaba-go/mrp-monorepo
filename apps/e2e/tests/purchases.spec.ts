import { readFileSync } from "node:fs";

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
const goods = (page: Page) => page.getByRole("region", { name: "Goods" });

/** Waits for the answer: the message of an earlier save may still be there. */
async function save(page: Page, button: string) {
  const saved = page.waitForResponse((response) => response.request().method() === "PATCH");
  await page.getByRole("button", { name: button }).click();
  expect((await saved).status()).toBe(200);
}

test("AC-PUR-01, 03, 04, 17, 20, 22, 24 goods are ordered and arrive in parts", async ({
  browser,
}) => {
  test.setTimeout(150_000);
  const ann = person("Ann");
  const ops = await operator(browser);
  const page = await newPage(browser, { viewport: { width: 1280, height: 800 } });
  await createAccount(page, await openCompany(ops, unique("Company"), ann.email), ann);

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
  const items = "Name,Group,Unit,Source\nTable top,Parts,pcs,purchased\n";
  await load("Items", "items.csv", items, /Create groups/);
  await load("Vendors", "vendors.csv", "Name\nWood Inc.\n");
  const terms = "Item,Vendor,Price,Lead time\nTable top,Wood Inc.,5,3\n";
  await menu(page, "Vendors");
  await page.goto(`${page.url().replace(/vendors.*/, "")}import/purchase-terms`);
  await page.getByLabel("Choose a file").setInputFiles({
    name: "terms.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(terms),
  });
  await page.getByRole("button", { name: "Check" }).click();
  await page.getByRole("button", { name: /^Import \d+ rows/ }).click();
  await expect(page.getByRole("link", { name: "To the list" })).toBeVisible();

  // somebody waits for 50
  await menu(page, "Customers");
  await page.getByRole("button", { name: "New customer" }).click();
  await page.getByRole("textbox", { name: "Name", exact: true }).fill("Furniture World");
  await page.getByRole("button", { name: "Save customer" }).click();
  await expect(page.getByRole("heading", { name: "CU00001 Furniture World" })).toBeVisible();
  await page.getByRole("button", { name: "New order" }).click();
  await page.getByRole("button", { name: "Add a product" }).click();
  await page.getByRole("combobox", { name: "Item" }).click();
  await page
    .getByTitle(/Table top$/)
    .last()
    .click();
  await page.getByLabel("Quantity", { exact: true }).fill("50");
  await page.getByLabel("Price", { exact: true }).fill("9");
  await save(page, "Save order");
  await page.getByRole("button", { name: "Confirm order" }).click();
  await inDialog(page, "Confirm order");
  await closed(page);
  await page.getByRole("button", { name: "Book goods" }).click();
  await expect(goods(page).getByText("Missing", { exact: true }).last()).toBeVisible();

  await menu(page, "Vendors");
  await page.getByRole("link", { name: "Wood Inc." }).click();
  await page.getByRole("button", { name: "New purchase order" }).click();
  await expect(page.getByRole("heading", { name: "PO00001 Wood Inc." })).toBeVisible();
  await page.getByRole("button", { name: "Add a product" }).click();
  await page.getByLabel("Quantity", { exact: true }).fill("100");
  await page.getByRole("combobox", { name: "Item" }).click();
  await page
    .getByTitle(/Table top$/)
    .last()
    .click();
  await expect(page.getByLabel("Price", { exact: true })).toHaveValue("5");
  await expect(page.getByText("535.00 THB")).toBeVisible(); // 500 and 7 %
  await save(page, "Save purchase order");
  expect(await fits(page)).toBe(true);
  await page.getByRole("button", { name: "Mark as ordered" }).click();
  await inDialog(page, "Mark as ordered");
  await closed(page);
  // only the image has the software to make it
  if (process.env.E2E_APP_URL) {
    const loaded = page.waitForEvent("download");
    await page.getByRole("button", { name: "PDF in Thai or English" }).click();
    await page.getByRole("menuitem", { name: "Thai" }).click();
    const download = await loaded;
    expect(download.suggestedFilename()).toBe("PO00001.pdf");
    expect(
      readFileSync(await download.path())
        .subarray(0, 5)
        .toString(),
    ).toBe("%PDF-");
  }
  await menu(page, "Stock");
  await expect(page.getByRole("row", { name: /Table top.* 0 pcs.*100.*50/ })).toBeVisible();
  expect(await fits(page)).toBe(true);
  await menu(page, "Customer orders");
  await expect(page.getByRole("row", { name: /CO00001.*Preparing/ })).toBeVisible();

  await menu(page, "Purchase orders");
  await page.getByRole("link", { name: "PO00001" }).click();
  await page.getByRole("button", { name: "Receive goods" }).click();
  await page.getByLabel(/^Arrived/).fill("60");
  await inDialog(page, "Receive goods");
  await closed(page);
  await expect(goods(page).getByRole("row", { name: /60 pcs.*Received on/ })).toBeVisible();
  await expect(goods(page).getByRole("row", { name: /40 pcs.*Expected on/ })).toBeVisible();
  expect(await fits(page)).toBe(true);
  await menu(page, "Customer orders");
  await expect(page.getByRole("row", { name: /CO00001.*Ready to ship/ })).toBeVisible();

  // a slip: it is taken back, and received again
  await menu(page, "Purchase orders");
  await expect(page.getByRole("row", { name: /PO00001.*1 of 2 received/ })).toBeVisible();
  await page.getByRole("link", { name: "PO00001" }).click();
  await page.getByRole("button", { name: "Undo receipt: Table top" }).click();
  await inDialog(page, "Undo receipt");
  await closed(page);
  await expect(goods(page).getByText(/^Received on/)).toHaveCount(0);
  await page.getByRole("button", { name: "Receive goods" }).click();
  await inDialog(page, "Receive goods");
  await closed(page);
  await expect(page.getByText("Received", { exact: true })).toBeVisible();
  await menu(page, "Stock movement");
  await expect(page.getByRole("row", { name: /Purchase.*800\.00.*300\.00/ })).toBeVisible();
  await menu(page, "Action log");
  await expect(
    page.getByRole("row", { name: /Purchase order: PO00001.*Ordered → Received/ }),
  ).toBeVisible();
});
