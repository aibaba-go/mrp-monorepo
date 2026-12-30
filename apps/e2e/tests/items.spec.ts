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
  // the list before is still closing: it would take the click, or move this one
  await expect(page.locator(".ant-select-dropdown:visible")).toHaveCount(0);
  await page.getByRole("combobox", { name: field }).press("ArrowDown"); // opens the list
  await page.locator(".ant-select-item-option").filter({ hasText: option }).click();
}

const menu = (page: Page, name: string) =>
  page.getByRole("menuitem", { name, exact: true }).getByRole("link").click();

test("AC-ITM-02, 09, 14, 16, 19 a new company builds up its items", async ({ browser }) => {
  test.setTimeout(120_000);
  const ann = person("Ann");
  const ops = await operator(browser);
  const page = await newPage(browser, { viewport: { width: 1280, height: 800 } });
  await createAccount(page, await openCompany(ops, unique("Company"), ann.email), ann);

  const add = async (name: string, unit: string) => {
    await menu(page, "Items");
    await page.getByRole("button", { name: "New item" }).click();
    await page.getByRole("textbox", { name: "Name", exact: true }).fill(name);
    await choose(page, "Unit", unit);
  };
  const save = () => page.getByRole("button", { name: "Save item" }).click();

  await add("Table top", "pcs");
  await choose(page, "Source", "Purchased");
  await expect(page.getByLabel("Smallest production quantity")).toHaveCount(0);
  await save();
  await expect(page.getByRole("heading", { name: "A00001 Table top" })).toBeVisible();

  await add("Wooden table", "pcs");
  await page.getByLabel("Selling price").fill("1234567890.1234");
  await page.getByLabel("Reorder point").fill("0.1");
  await page.getByLabel("Barcode").fill("4006381333932");
  await save();
  await expect(page.getByText(/last digit of this barcode/)).toBeVisible();
  await page.getByLabel("Barcode").fill("4006381333931");
  await save();
  await expect(page.getByRole("heading", { name: /^A0000\d Wooden table$/ })).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Selling price")).toHaveValue("1234567890.1234");
  await expect(page.getByLabel("Reorder point")).toHaveValue("0.1");
  expect(await fits(page)).toBe(true);

  await menu(page, "Items");
  await expect(page.getByRole("cell", { name: "1,234,567,890.1234" })).toBeVisible();
  expect(await fits(page)).toBe(true);
  await page.getByRole("searchbox").fill("table && -top");
  await page.getByRole("searchbox").press("Enter");
  await expect(page.getByRole("link", { name: "Table top" })).toHaveCount(0);
  await page.getByRole("button", { name: "Clear filters" }).click();
  await page.getByRole("columnheader", { name: "Name" }).click();
  await expect(page).toHaveURL(/sort=name/);
  // the header turns what it shows
  await expect(page.getByRole("columnheader", { name: "Name" })).toHaveAttribute(
    "aria-sort",
    "ascending",
  );
  await page.getByRole("columnheader", { name: "Name" }).click();
  await expect(page).toHaveURL(/sort=-name/);
  await expect(page.getByRole("row").nth(1)).toContainText("Wooden table");

  await page.getByRole("link", { name: "Table top" }).click();
  await page.getByRole("button", { name: "Delete item" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete item" }).click();
  await expect(page.getByRole("link", { name: "Wooden table" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Table top" })).toHaveCount(0);
  await choose(page, "State", "Deleted");
  await page.getByRole("link", { name: "Table top" }).click();
  await page.getByRole("button", { name: "Restore" }).click();
  await expect(page.getByRole("button", { name: "Delete item" })).toBeVisible();

  await test.step("AC-ITM-12, 13 units", async () => {
    await menu(page, "Units");
    await page.getByRole("button", { name: "Edit: l", exact: true }).click();
    await page.getByRole("button", { name: "Add a conversion" }).click();
    await page.getByLabel("Quantity 1").fill("1000");
    await page.getByLabel("Unit 1").fill("ml");
    await page.getByRole("button", { name: "Save unit" }).click();
    await expect(page.getByText("1 l = 1,000 ml")).toBeVisible();
    await page.getByRole("button", { name: "Delete: pcs" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Delete" }).click();
    await expect(page.getByText(/still in use: A00001 Table top/)).toBeVisible();
    await page.getByRole("button", { name: "Cancel" }).click();
  });

  await test.step("AC-SET-12 numbers", async () => {
    await menu(page, "Numbers");
    await page.getByRole("button", { name: "Change: Items" }).click();
    await page.getByLabel("Prefix").fill("ITM-");
    await page.getByRole("button", { name: "Save numbers" }).click();
    await expect(page.getByRole("cell", { name: /^ITM-0000\d$/ })).toBeVisible();
  });

  await menu(page, "Action log");
  await expect(page.getByRole("row", { name: /Numbers: Items/ })).toBeVisible();
  await expect(page.getByRole("row", { name: /Restored Item: A00001 Table top/ })).toBeVisible();
  await expect(
    page.getByRole("row", { name: /Wooden table .*Selling price: changed/ }),
  ).toBeVisible();
  await expect(page.getByText("1234567890")).toHaveCount(0);
});
