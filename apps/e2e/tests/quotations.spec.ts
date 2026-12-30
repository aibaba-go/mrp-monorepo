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

/** One red point. */
const DOT =
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFBQIAX8jx0gAAAABJRU5ErkJggg==";

/** The PDF of the version that is shown; only the image has the software to make it. */
async function paper(page: Page, where?: "dialog"): Promise<Buffer | undefined> {
  if (!process.env.E2E_APP_URL) return undefined;
  const loaded = page.waitForEvent("download");
  const button = where ? page.getByRole(where).getByRole("button", { name: "PDF" }) : undefined;
  await (button ?? page.getByRole("button", { name: "PDF" })).click();
  const download = await loaded;
  expect(download.suggestedFilename()).toBe("QT00001-v1.pdf");
  const file = readFileSync(await download.path());
  expect(file.subarray(0, 5).toString()).toBe("%PDF-");
  return file;
}

/** Waits for the answer: the message of an earlier save may still be there. */
async function save(page: Page) {
  const saved = page.waitForResponse((response) => response.request().method() === "PATCH");
  await page.getByRole("button", { name: "Save quotation" }).click();
  expect((await saved).status()).toBe(200);
}

test("AC-INQ-13, 18, 21, 22, 24, 26, 27, AC-SET-15, 16, AC-DOC-15 two versions of an offer", async ({
  browser,
}) => {
  test.setTimeout(120_000);
  const ann = person("Ann");
  const ops = await operator(browser);
  const page = await newPage(browser, { viewport: { width: 1280, height: 800 } });
  await createAccount(page, await openCompany(ops, unique("Company"), ann.email), ann);

  await menu(page, "Company settings");
  await page.getByRole("button", { name: "Edit: About the company" }).click();
  await page.getByLabel("Name in Thai").fill("บริษัท ตัวอย่าง จำกัด");
  await page.getByLabel("Tax ID").fill("0105536000313");
  await page.getByLabel("Choose a logo").setInputFiles({
    name: "logo.png",
    mimeType: "image/png",
    buffer: Buffer.from(DOT, "base64"),
  });
  await expect(page.getByRole("dialog").getByRole("img", { name: "Logo" })).toBeVisible();
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect(page.getByText("บริษัท ตัวอย่าง จำกัด")).toBeVisible();
  await page.getByRole("button", { name: "Edit: New documents" }).click();
  await page.getByLabel("Tax for customers in Thailand").fill("10");
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect(page.getByText("10 %")).toBeVisible();

  await menu(page, "Customers");
  await page.getByRole("button", { name: "New customer" }).click();
  await page.getByRole("textbox", { name: "Name", exact: true }).fill("Furniture World");
  await page.getByRole("button", { name: "Save customer" }).click();
  await page.getByRole("button", { name: "New inquiry" }).click();
  await page.getByLabel("Title").fill("Oak tables");
  await page.getByLabel("Description").fill("Oak table");
  await page.getByLabel("Quantities").fill("100, 200");
  await page.getByRole("button", { name: "Save inquiry" }).click();
  await expect(page.getByRole("heading", { name: "IQ00001 Oak tables" })).toBeVisible();

  await page.getByRole("button", { name: "New quotation" }).click();
  await expect(page.getByRole("heading", { name: "QT00001 Oak tables" })).toBeVisible();
  await page.getByLabel("Price 1").fill("10");
  await page.getByLabel("Price 2").fill("9");
  await expect(page.getByText("1,800.00 THB")).toBeVisible();
  await expect(page.getByText(/There is a total as soon as/)).toBeVisible();
  expect(await fits(page)).toBe(true);
  await save(page);
  await page.getByRole("button", { name: "Mark as sent" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Mark as sent" }).click();
  await expect(page.getByLabel("Price 1")).toHaveCount(0);
  expect(await fits(page)).toBe(true);

  const first = await paper(page);
  await page.getByRole("button", { name: "New version" }).click();
  await page.getByLabel("Price 2").fill("8.50");
  await save(page);
  await page.getByRole("button", { name: "Mark as sent" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Mark as sent" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.getByRole("button", { name: "Version 1" }).click();
  await expect(page.getByRole("dialog").getByRole("cell", { name: "1,800.00" })).toBeVisible();
  // the same file as when it was the current one (AC-DOC-15)
  expect((await paper(page, "dialog"))?.equals(first!) ?? true).toBe(true);
  await page.getByRole("dialog").getByRole("button", { name: "Close" }).last().click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  await page.getByRole("button", { name: "Accepted", exact: true }).click();
  await page.getByRole("radio", { name: /^200 pcs/ }).check();
  await page.getByRole("dialog").getByRole("button", { name: "Accepted" }).click();
  await expect(page.getByText("1,870.00 THB")).toBeVisible(); // 1,700 and 10 %

  await page.getByRole("link", { name: "IQ00001" }).click();
  await expect(page.getByRole("region", { name: "Quotations" })).toContainText("1,870.00 THB");
  await expect(page.getByText("Won", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Delete inquiry" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete inquiry" }).click();
  await expect(page.getByText(/still in use: QT00001 Oak tables/)).toBeVisible();
  await page.getByRole("button", { name: "Cancel" }).click();

  await menu(page, "Quotations");
  await expect(
    page.getByRole("row", { name: /QT00001.*2.*Accepted.*1,870\.00 THB/ }),
  ).toBeVisible();
  await menu(page, "Action log");
  await expect(
    page.getByRole("row", { name: /Quotation: QT00001 Oak tables.*Sent → Accepted/ }),
  ).toBeVisible();
});
