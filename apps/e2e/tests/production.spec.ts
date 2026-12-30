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
const button = (page: Page, name: string) =>
  page.getByRole("button", { name, exact: true }).click();

test("AC-MFG-01, 02, 03, 07, 15, AC-SHP-10, 12, AC-FBK-01, 02, 03, 05 an order is made, shipped and closed", async ({
  browser,
}) => {
  test.setTimeout(240_000);
  const ann = person("Ann");
  const ops = await operator(browser);
  const page = await newPage(browser, { viewport: { width: 1280, height: 800 } });
  await createAccount(page, await openCompany(ops, unique("Company"), ann.email), ann);

  const load = async (kind: string, table: string, missing?: RegExp) => {
    await page.goto(page.url().replace(/(\/c\/[^/]+).*/, `$1/import/${kind}`));
    const file = { name: `${kind}.csv`, mimeType: "text/csv", buffer: Buffer.from(table) };
    await page.getByLabel("Choose a file").setInputFiles(file);
    if (missing) await page.getByRole("checkbox", { name: missing }).check();
    await button(page, "Check");
    await page.getByRole("button", { name: /^Import \d+ rows/ }).click();
    await expect(page.getByRole("link", { name: "To the list" })).toBeVisible();
  };
  await menu(page, "Items");
  await load(
    "items",
    "Name,Group,Unit,Source\nLamp,Lamps,pcs,made\nModule,Lamps,pcs,made\nBoard,Lamps,pcs,purchased\n",
    /Create groups/,
  );
  await load("boms", "Product,Part,Quantity\nLamp,Module,1\nModule,Board,1\n");
  await load("stock", "Item,Quantity,Unit cost\nBoard,20,3\n");
  await load("customers", "Name\nFurniture World\n");

  // somebody orders 5 lamps
  await menu(page, "Customers");
  await page.getByRole("link", { name: "Furniture World" }).click();
  await button(page, "New order");
  await button(page, "Add a product");
  await page.getByRole("combobox", { name: "Item" }).click();
  await page.getByTitle(/Lamp$/).last().click();
  await page.getByLabel("Quantity", { exact: true }).fill("5");
  await page.getByLabel("Price", { exact: true }).fill("90");
  const saved = page.waitForResponse((response) => response.request().method() === "PATCH");
  await button(page, "Save order");
  expect((await saved).status()).toBe(200);
  await button(page, "Confirm order");
  await inDialog(page, "Confirm order");
  await closed(page);
  await button(page, "Book goods");
  await expect(page.getByRole("region", { name: "Goods" })).toContainText("Missing");

  await menu(page, "Requirements");
  await button(page, "Make: Lamp");
  await expect(page.getByLabel("Quantity", { exact: true })).toHaveValue("5");
  await expect(page.getByRole("region", { name: /Module/ })).toBeVisible();
  expect(await fits(page)).toBe(true);
  await button(page, "Create 2 manufacturing orders");
  await expect(page.getByRole("heading", { name: /^MO00001 Lamp/ })).toBeVisible();
  expect(await fits(page)).toBe(true);
  await menu(page, "Customer orders");
  await expect(page.getByRole("row", { name: /CO00001.*Preparing/ })).toBeVisible();

  // first the modules, then the lamps
  for (const [code, state] of [
    ["MO00002", "Ready"],
    ["MO00001", "Ready"],
  ] as const) {
    await menu(page, "Manufacturing orders");
    await expect(page.getByRole("row", { name: new RegExp(`${code}.*${state}`) })).toBeVisible();
    await page.getByRole("link", { name: code }).click();
    await button(page, "Finish");
    await inDialog(page, "Finish");
    await closed(page);
    await expect(page.getByText("Done", { exact: true })).toBeVisible();
  }
  await expect(page.getByText(/Cost: 15.00 THB/)).toBeVisible();
  await menu(page, "Customer orders");
  await expect(page.getByRole("row", { name: /CO00001.*Ready to ship/ })).toBeVisible();

  // 2 of them leave today, the rest later
  await menu(page, "Shipments");
  await page.getByRole("tab", { name: "Ready to ship (1)" }).click();
  await button(page, "New shipment: CO00001");
  await page.getByLabel(/^To ship: Lamp/).fill("2");
  await button(page, "Create shipment");
  await expect(page.getByRole("heading", { name: /^SH00001/ })).toBeVisible();
  expect(await fits(page)).toBe(true);
  await button(page, "Ship");
  await inDialog(page, "Ship");
  await closed(page);
  if (process.env.E2E_APP_URL) {
    const loaded = page.waitForEvent("download");
    await button(page, "PDF");
    expect((await loaded).suggestedFilename()).toBe("SH00001.pdf");
  }
  await button(page, "Customer has received it");
  await page.getByLabel("Received by").fill("Mali");
  await inDialog(page, "Save");
  await closed(page);
  await expect(page.getByText("(Mali)")).toBeVisible();
  await page.getByRole("link", { name: "CO00001" }).click();
  await expect(page.getByRole("region", { name: "Shipments" })).toContainText("SH00001");
  await button(page, "New shipment");
  await expect(page.getByLabel(/^To ship: Lamp/)).toHaveValue("3");
  await button(page, "Create shipment");
  await button(page, "Ship");
  await inDialog(page, "Ship");
  await closed(page);
  await menu(page, "Customer orders");
  await expect(page.getByRole("row", { name: /CO00001.*Shipped/ })).toBeVisible();

  // one of the first two is scratched: it is replaced, and the order comes to its end
  await menu(page, "Shipments");
  await page.getByRole("link", { name: "SH00001" }).click();
  await button(page, "New feedback");
  const inside = page.getByRole("dialog");
  await inside.getByLabel("What the customer says").fill("One lamp has a scratch");
  await inside.getByLabel("Goods").click();
  await page.getByTitle(/^Lamp \(L0000\d\): 2 pcs$/).click();
  await inside.getByLabel("Quantity concerned").fill("1");
  await inDialog(page, "Save feedback");
  await expect(page.getByRole("heading", { name: /^FB00001/ })).toBeVisible();
  await expect(page.getByRole("region", { name: "Goods" })).toContainText("MO00001");
  expect(await fits(page)).toBe(true);
  await button(page, "Make replacement order");
  await expect(page.getByRole("link", { name: "CO00002" })).toBeVisible();
  await button(page, "Mark as done");
  await inside.getByLabel("Result").fill("A new one is sent");
  await inDialog(page, "Mark as done");
  await closed(page);
  await page.getByRole("link", { name: "CO00001" }).click();
  await button(page, "Close order");
  await inDialog(page, "Close order");
  await expect(inside).toContainText("SH00002");
  await inDialog(page, "Cancel");
  await closed(page);
  await page.getByRole("link", { name: "SH00002" }).click();
  await button(page, "Customer has received it");
  await inDialog(page, "Save");
  await closed(page);
  await page.getByRole("link", { name: "CO00001" }).click();
  await expect(page.getByRole("region", { name: "Compared with the plan" })).toBeVisible();
  expect(await fits(page)).toBe(true);
  await button(page, "Close order");
  await inDialog(page, "Close order");
  await closed(page);
  await expect(page.getByText("Closed", { exact: true })).toBeVisible();
  await menu(page, "Stock");
  await expect(page.getByRole("row", { name: /Board.*15 pcs/ })).toBeVisible();
  await expect(page.getByRole("row", { name: /Lamp/ })).toHaveCount(0);
});
