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
  const word = new RegExp(`${option}(?! ?\\w)`); // Wood, not Wooden table
  await list.locator(".ant-select-item-option").filter({ hasText: word }).click();
}

const menu = (page: Page, name: string) =>
  page.getByRole("menuitem", { name, exact: true }).getByRole("link").click();

test("AC-MFD-02, 06, 12, 15, 19, 23, AC-ITM-25 how a table is made", async ({ browser }) => {
  test.setTimeout(150_000);
  const ann = person("Ann");
  const ops = await operator(browser);
  const page = await newPage(browser, { viewport: { width: 1280, height: 900 } });
  await createAccount(page, await openCompany(ops, unique("Company"), ann.email), ann);

  const item = async (name: string, unit: string, source?: string) => {
    await menu(page, "Items");
    await page.getByRole("button", { name: "New item" }).click();
    await page.getByRole("textbox", { name: "Name", exact: true }).fill(name);
    await choose(page, "Unit", unit);
    if (source) await choose(page, "Source", source);
    await page.getByRole("button", { name: "Save item" }).click();
    await expect(page.getByRole("heading", { name: new RegExp(`^A\\d+ ${name}$`) })).toBeVisible();
  };
  await item("Wood", "kg", "Purchased");
  await item("Table leg", "pcs");
  await page.getByRole("button", { name: "New BOM" }).click();
  await choose(page, "Part 1", "Wood");
  await page.getByLabel("Quantity 1").fill("0.5");
  await page.getByRole("button", { name: "Save BOM" }).click();
  await expect(page.getByRole("heading", { name: "BO00001 Table leg" })).toBeVisible();

  await menu(page, "Work centers");
  await page.getByRole("button", { name: "New work center" }).click();
  await page.getByLabel("Name", { exact: true }).fill("Assembling");
  await page.getByLabel("Hourly rate").fill("90");
  await page.getByRole("button", { name: "Save work center" }).click();
  await expect(page.getByRole("cell", { name: "90.00" })).toBeVisible();

  await item("Wooden table", "pcs");
  await page.getByRole("button", { name: "New routing" }).click();
  await choose(page, "Work center", "Assembling");
  await page.getByLabel("What is done").fill("Assemble");
  await page.getByLabel("Cycle time").fill("2");
  await page.getByRole("button", { name: "Save routing" }).click();
  await expect(page.getByRole("heading", { name: "R00001 Wooden table" })).toBeVisible();
  expect(await fits(page)).toBe(true);

  await menu(page, "BOMs");
  await page.getByRole("button", { name: "New BOM" }).click();
  await choose(page, "Product", "Wooden table");
  await choose(page, "Part 1", "Table leg");
  await page.getByLabel("Quantity 1").fill("4");
  await page.getByRole("button", { name: "Add a part" }).click();
  await choose(page, "Part 2", "Wood");
  await choose(page, "Routings", "R00001 Wooden table");
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Save BOM" }).click();
  await expect(page.getByRole("heading", { name: "BO00002 Wooden table" })).toBeVisible();
  await page.getByLabel("Pieces of the product").fill("10");
  await page.getByRole("button", { name: "Show", exact: true }).click();
  await expect(page.getByRole("cell", { name: "40 pcs" })).toBeVisible();
  // its name is in the language of the person, which is Thai at first
  await page
    .getByRole("row", { name: /Table leg .*40 pcs/ })
    .getByRole("button")
    .click();
  await expect(page.getByRole("cell", { name: "20 kg" })).toBeVisible();
  expect(await fits(page)).toBe(true);

  await page.getByLabel("Quantity 1").fill("5");
  await page.getByRole("button", { name: "Save BOM" }).click();
  await expect(page.getByText("2 (present)")).toBeVisible();
  await page.getByRole("button", { name: "Show: 1" }).click();
  await page.getByRole("button", { name: "Use this version again" }).click();
  await expect(page.getByText("3 (present)")).toBeVisible();
  await expect(page.getByLabel("Quantity 1")).toHaveValue("4");

  await test.step("a loop", async () => {
    await menu(page, "BOMs");
    await page.getByRole("link", { name: "Table leg", exact: true }).click();
    await choose(page, "Part 1", "Wooden table");
    await page.getByRole("button", { name: "Save BOM" }).click();
    const way = "A product cannot contain itself: Table leg → Wooden table → Table leg.";
    await expect(page.getByText(way)).toBeVisible();
    await page.reload();
  });
  await test.step("a part that is used stays", async () => {
    await menu(page, "Items");
    await page.getByRole("link", { name: "Table leg" }).click();
    await expect(page.getByRole("link", { name: "BO00002 Wooden table" })).toBeVisible();
    await page.getByRole("button", { name: "Delete item" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Delete item" }).click();
    await expect(page.getByText(/still in use: .*BO00002 Wooden table/)).toBeVisible();
    await page.getByRole("button", { name: "Cancel" }).click();
  });
  await test.step("another part", async () => {
    await item("Steel", "kg", "Purchased");
    await menu(page, "BOMs");
    await page.getByRole("button", { name: "Replace a part" }).click();
    await choose(page, "Old part", "Wood");
    await choose(page, "New part", "Steel");
    await expect(page.getByRole("dialog").getByRole("checkbox", { name: /BO00002/ })).toBeChecked();
    await page.getByRole("button", { name: "Replace", exact: true }).click();
    await expect(page.getByText("Replaced in 2 BOMs.")).toBeVisible();
  });
});
