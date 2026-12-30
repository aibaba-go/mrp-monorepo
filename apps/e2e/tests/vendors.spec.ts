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
  await page.getByRole("combobox", { name: field }).press("ArrowDown"); // opens the list
  await page.locator(".ant-select-item-option").filter({ hasText: option }).click();
}

const menu = (page: Page, name: string) =>
  page.getByRole("menuitem", { name, exact: true }).getByRole("link").click();

test("AC-VEN-01, 03, 07, 10, 13, AC-ITM-24 a vendor and what it asks", async ({ browser }) => {
  test.setTimeout(120_000);
  const ann = person("Ann");
  const ops = await operator(browser);
  const page = await newPage(browser, { viewport: { width: 1280, height: 800 } });
  await createAccount(page, await openCompany(ops, unique("Company"), ann.email), ann);

  await menu(page, "Vendors");
  await page.getByRole("button", { name: "New vendor" }).click();
  await page.getByRole("textbox", { name: "Name", exact: true }).fill("Wood Inc.");
  await page.getByLabel("Name in another language").fill("บริษัท ไม้ จำกัด");
  await page.getByLabel("Tax ID").fill("0105536000316");
  await page.getByLabel("Lead time").fill("3");
  await page.getByRole("button", { name: "Add a contact" }).click();
  await page.getByLabel("Name of the contact 1").fill("Mali");
  await page.getByRole("button", { name: "Save vendor" }).click();
  await expect(page.getByText(/the last one must fit the others/)).toBeVisible();
  await page.getByLabel("Tax ID").fill("0105536000313");
  await page.getByRole("button", { name: "Save vendor" }).click();
  await expect(page.getByRole("heading", { name: /^V0000\d Wood Inc\.$/ })).toBeVisible();
  expect(await fits(page)).toBe(true);

  await menu(page, "Items");
  await page.getByRole("button", { name: "New item" }).click();
  await page.getByRole("textbox", { name: "Name", exact: true }).fill("Table top");
  await choose(page, "Unit", "pcs");
  await choose(page, "Source", "Purchased");
  await page.getByRole("button", { name: "Save item" }).click();

  const term = async (fields: Record<string, string>) => {
    await page.getByRole("button", { name: "New purchase terms" }).click();
    await choose(page, "Vendor", "Wood Inc.");
    for (const [label, value] of Object.entries(fields)) await page.getByLabel(label).fill(value);
    await page.getByRole("button", { name: "Save terms" }).click();
    await expect(page.getByRole("dialog")).toHaveCount(0);
  };
  await term({ "Purchase price": "12" });
  await term({ "Purchase price": "400", "Unit of the vendor": "box", "1 box is": "40" });
  const best = page.getByRole("row").filter({ hasText: "Preferred" });
  await expect(best).toContainText("10.00 THB for 1 pcs");
  await expect(best).toContainText("3 days");
  expect(await fits(page)).toBe(true);

  await choose(page, "Unit", "kg");
  await page.getByRole("button", { name: "Save item" }).click();
  await expect(page.getByText(/The unit cannot change/)).toBeVisible();
  await page.reload();

  await page.getByRole("link", { name: "Wood Inc." }).first().click();
  await expect(page.getByRole("link", { name: /Table top/ })).toHaveCount(2);
  await page.getByRole("button", { name: "Delete vendor" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete vendor" }).click();
  await expect(page.getByText(/still in use: A00001 Table top/)).toBeVisible();
  await page.getByRole("button", { name: "Cancel" }).click();

  await menu(page, "Vendors");
  await page.getByRole("searchbox").fill("ไม้");
  await page.getByRole("searchbox").press("Enter");
  await expect(page.getByRole("link", { name: "Wood Inc." })).toBeVisible();

  await menu(page, "Action log");
  await expect(
    page.getByRole("row", {
      name: /Purchase terms: A00001 Table top – Wood Inc\..*Purchase price: changed/,
    }),
  ).toHaveCount(2);
});
