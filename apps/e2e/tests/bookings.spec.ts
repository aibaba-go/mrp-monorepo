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

test("AC-SAL-02, 03, 36, AC-INV-08, 43, 44 goods are kept for orders", async ({ browser }) => {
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
  await load("Items", "items.csv", "Name,Group,Unit\nTable,Tables,pcs\n", /Create groups/);
  await load("Lots", "stock.csv", "Item,Quantity,Unit cost\nTable,20,5\n");
  await menu(page, "Customers");
  await page.getByRole("button", { name: "New customer" }).click();
  await page.getByRole("textbox", { name: "Name", exact: true }).fill("Furniture World");
  await page.getByRole("button", { name: "Save customer" }).click();
  await expect(page.getByRole("heading", { name: "CU00001 Furniture World" })).toBeVisible();

  const order = async (quantity: string) => {
    await menu(page, "Customers");
    await page.getByRole("link", { name: "Furniture World" }).click();
    await page
      .getByRole("region", { name: "Customer orders" })
      .getByRole("button", { name: "New order" })
      .click();
    await page.getByRole("button", { name: "Add a product" }).click();
    await page.getByRole("combobox", { name: "Item" }).click();
    await page
      .getByTitle(/Table$/)
      .last()
      .click();
    await page.getByLabel("Quantity", { exact: true }).fill(quantity);
    await page.getByLabel("Price", { exact: true }).fill("70");
    const saved = page.waitForResponse((response) => response.request().method() === "PATCH");
    await page.getByRole("button", { name: "Save order" }).click();
    expect((await saved).status()).toBe(200);
    await page.getByRole("button", { name: "Confirm order" }).click();
    await inDialog(page, "Confirm order");
    await closed(page);
    await page.getByRole("button", { name: "Book goods" }).click();
  };
  await order("15");
  await expect(page.getByText("Ready to ship")).toBeVisible();
  await expect(goods(page).getByRole("row", { name: /15 from L00001 \(MAIN\)/ })).toBeVisible();
  await order("8");
  await expect(goods(page).getByRole("row", { name: /5 from L00001.*3.*Missing/ })).toBeVisible();
  expect(await fits(page)).toBe(true);

  // more is promised than there is; new goods go to who waits
  await menu(page, "Stock");
  await expect(page.getByRole("row", { name: /Table.*20 pcs.*20.*3.*-3/ })).toBeVisible();
  expect(await fits(page)).toBe(true);
  // as when an answer comes at once: the icon that says "loading" has to go all the same
  const still = ".ant-btn-loading-icon-motion { transition: none !important }";
  await page.addStyleTag({ content: still });
  await page.getByRole("button", { name: "Count: Table" }).click();
  await page.getByLabel("Counted quantity").fill("18");
  await inDialog(page, "Save count");
  await expect(
    page.getByText(/2 of what is not there are booked for orders: CO0000/),
  ).toBeVisible();
  await page.getByRole("checkbox", { name: "Let these orders wait" }).check();
  await inDialog(page, "Save count");
  await closed(page);
  await page.getByRole("button", { name: "Enter stock" }).click();
  await page.getByRole("dialog").getByRole("combobox", { name: "Item" }).click();
  await page
    .getByTitle(/Table$/)
    .last()
    .click();
  await page.getByLabel("Quantity").fill("5");
  await inDialog(page, "Save lot");
  await closed(page);
  await menu(page, "Customer orders");
  for (const code of ["CO00001", "CO00002"])
    await expect(
      page.getByRole("row", { name: new RegExp(`${code}.*Ready to ship`) }),
    ).toBeVisible();
  expect(await fits(page)).toBe(true);

  await page.getByRole("link", { name: "CO00001" }).click();
  await page.getByRole("button", { name: "Release all" }).click();
  await expect(goods(page).getByText("Not booked")).toBeVisible();
  await expect(page.getByText("Confirmed", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Choose lot: Table" }).click();
  await page.getByRole("dialog").getByRole("combobox", { name: "Lot" }).click();
  await page.getByTitle(/^L00001/).click();
  await inDialog(page, "Book");
  await closed(page);
  await expect(goods(page).getByRole("row", { name: /from L00001/ })).toBeVisible();
});
