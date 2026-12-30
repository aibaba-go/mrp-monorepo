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

async function choose(page: Page, label: string, option: string | RegExp) {
  await page.getByRole("dialog").getByRole("combobox", { name: label }).click();
  await page.getByTitle(option).last().click();
}
const inDialog = (page: Page, name: string) =>
  page.getByRole("dialog").getByRole("button", { name, exact: true }).click();
const closed = (page: Page) => expect(page.getByRole("dialog")).toHaveCount(0);

test("AC-INV-07, 10, 17, 23, 27, 36 a warehouse begins", async ({ browser }) => {
  test.setTimeout(150_000);
  const ann = person("Ann");
  const ops = await operator(browser);
  const page = await newPage(browser, { viewport: { width: 1280, height: 800 } });
  await createAccount(page, await openCompany(ops, unique("Company"), ann.email), ann);

  // the items, and what is there of one of them, from tables
  const load = async (list: string, name: string, table: string, missing: RegExp) => {
    await menu(page, list);
    await page.getByRole("button", { name: "Import", exact: true }).click();
    const file = { name, mimeType: "text/csv", buffer: Buffer.from(table) };
    await page.getByLabel("Choose a file").setInputFiles(file);
    await page.getByRole("checkbox", { name: missing }).check();
    await page.getByRole("button", { name: "Check" }).click();
    await page.getByRole("button", { name: /^Import \d+ rows/ }).click();
    await expect(page.getByRole("link", { name: "To the list" })).toBeVisible();
  };
  const items = "Name,Group,Unit\nTable top,Parts,pcs\nTable leg,Parts,pcs\n";
  await load("Items", "items.csv", items, /Create groups/);
  const stock = "Item,Quantity,Unit cost,Location\nTable leg,400,2,Shelf 1\n";
  await load("Lots", "stock.csv", stock, /Create locations/);

  await menu(page, "Stock");
  await expect(page.getByRole("row", { name: /Table leg/ })).toContainText("800.00");
  await page.getByRole("button", { name: "Enter stock" }).click();
  await choose(page, "Item", /Table top/);
  await page.getByLabel("Quantity").fill("300");
  await choose(page, "Location", "MAIN");
  await page.getByLabel("Unit cost").fill("5");
  await inDialog(page, "Save lot");
  await closed(page);
  await expect(page.getByRole("row", { name: /Table top/ })).toContainText("1,500.00");
  await expect(page.getByText("2,300.00 THB")).toBeVisible();
  expect(await fits(page)).toBe(true);

  await page.getByRole("link", { name: "Table top" }).click();
  await page.getByRole("region", { name: "Stock" }).getByRole("link", { name: "L00002" }).click();
  await page.getByRole("button", { name: "Write off" }).click();
  await page.getByLabel("Quantity").fill("100");
  await inDialog(page, "Write off");
  await closed(page);
  await page.getByRole("button", { name: "Move" }).click();
  await choose(page, "New location", "Shelf 1");
  await page.getByLabel("Quantity").fill("50");
  await inDialog(page, "Move");
  await expect(page.getByRole("heading", { name: "L00003 Table top" })).toBeVisible();
  await page.getByRole("link", { name: "L00002" }).click();
  await expect(page.getByRole("heading", { name: "L00002 Table top" })).toBeVisible();
  await expect(page.getByRole("row", { name: /Moved MAIN -50 pcs 150/ })).toBeVisible();

  // counted: 2 less than there should be
  await menu(page, "Stock");
  await page.getByRole("button", { name: "Count: Table top" }).click();
  await choose(page, "Location", "MAIN");
  await page.getByLabel("Counted quantity").fill("148");
  await expect(page.getByRole("dialog").getByText(/^2 pcs less/)).toBeVisible();
  await inDialog(page, "Save count");
  await closed(page);
  await expect(page.getByRole("row", { name: /Table top/ })).toContainText("198 pcs");

  await menu(page, "Write-offs");
  await page.getByRole("button", { name: "Undo: WO00001" }).click();
  await inDialog(page, "Undo");
  await closed(page);
  await expect(page.getByRole("row", { name: /WO00001/ })).toContainText("Undone");

  await menu(page, "Stock movement");
  await expect(page.getByText("2,290.00 THB")).toBeVisible();
  await page.getByRole("button", { name: "Counting" }).click();
  await expect(page.getByRole("heading", { name: "Moves: Counting" })).toBeVisible();
  await expect(page.getByRole("row", { name: /WO00002/ })).toContainText("-2 pcs");
  expect(await fits(page)).toBe(true);

  await menu(page, "Action log");
  await expect(page.getByRole("row", { name: /Write-off: WO00002/ })).toContainText("Counting");
});
