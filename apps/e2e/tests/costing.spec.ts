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
  const list = page.locator(".ant-select-dropdown:not(.ant-select-dropdown-hidden)");
  await expect(list).toHaveCount(0); // the one before is still closing
  await page.getByRole("combobox", { name: field, exact: true }).press("ArrowDown"); // opens it
  await list.locator(".ant-select-item-option").filter({ hasText: option }).click();
}

const menu = (page: Page, name: string) =>
  page.getByRole("menuitem", { name, exact: true }).getByRole("link").click();

test("AC-CST-02, 06, 09, 10, 12 what a table costs", async ({ browser }) => {
  test.setTimeout(120_000);
  const ann = person("Ann");
  const ops = await operator(browser);
  const page = await newPage(browser, { viewport: { width: 1280, height: 900 } });
  await createAccount(page, await openCompany(ops, unique("Company"), ann.email), ann);

  await menu(page, "Vendors");
  await page.getByRole("button", { name: "New vendor" }).click();
  await page.getByRole("textbox", { name: "Name", exact: true }).fill("Shenzhen Hardware");
  await choose(page, "Currency", "CNY");
  await page.getByLabel("Lead time").fill("21");
  await page.getByRole("button", { name: "Save vendor" }).click();
  await expect(page.getByRole("heading", { name: /Shenzhen Hardware/ })).toBeVisible();

  const item = async (name: string, source?: string) => {
    await menu(page, "Items");
    await page.getByRole("button", { name: "New item" }).click();
    await page.getByRole("textbox", { name: "Name", exact: true }).fill(name);
    await choose(page, "Unit", "pcs");
    if (source) await choose(page, "Source", source);
    await page.getByRole("button", { name: "Save item" }).click();
    await expect(page.getByRole("heading", { name: new RegExp(`^A\\d+ ${name}$`) })).toBeVisible();
  };
  await item("Table top", "Purchased");
  await item("Wooden table");
  await page.getByRole("button", { name: "New BOM" }).click();
  await choose(page, "Part 1", "Table top");
  await page.getByRole("button", { name: "Save BOM" }).click();
  const cost = page.getByRole("region", { name: "Estimated cost" });
  await expect(cost.getByText("it has no purchase terms")).toBeVisible();

  await cost
    .getByRole("link", { name: /Table top/ })
    .first()
    .click();
  await page.getByRole("button", { name: "New purchase terms" }).click();
  await choose(page, "Vendor", "Shenzhen Hardware");
  await page.getByLabel("Purchase price").fill("400");
  await page.getByLabel("Unit of the vendor").fill("box");
  await page.getByLabel("1 box is").fill("40");
  await page.getByRole("button", { name: "Save terms" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.goBack();
  await expect(cost.getByText("there is no exchange rate for CNY")).toBeVisible();

  await menu(page, "Exchange rates");
  await page.getByRole("button", { name: "Edit: CNY" }).click();
  await page.getByLabel("1 CNY =").fill("4.85");
  await page.getByRole("button", { name: "Save rate" }).click();
  await expect(page.getByText("1 CNY = 4.85 THB")).toBeVisible();

  await menu(page, "BOMs");
  await page.getByRole("link", { name: "Wooden table", exact: true }).click();
  await cost.getByLabel("Quantities").fill("10, 250");
  await cost.getByRole("button", { name: "Calculate" }).click();
  await expect(cost.getByRole("row", { name: /^Details for 10 / })).toContainText("485.00");
  await expect(cost.getByRole("row", { name: /^Details for 250 / })).toContainText("12,125.00");
  await expect(cost.getByRole("row", { name: /^Details for 10 / })).toContainText("21 days");
  await expect(cost.getByText("Some costs are not known.")).toHaveCount(0);
  expect(await fits(page)).toBe(true);
});
