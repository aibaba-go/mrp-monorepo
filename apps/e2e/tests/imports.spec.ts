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

async function upload(page: Page, name: string, file: Buffer | string) {
  const buffer = typeof file === "string" ? Buffer.from(file) : file;
  await page.getByLabel("Choose a file").setInputFiles({ name, mimeType: "text/csv", buffer });
}

const count = (page: Page, name: string) =>
  page.getByRole("status", { name: "Result" }).locator("dt", { hasText: name }).locator("+ dd");

test("AC-COM-08, 09, 41, 48, 49 a factory brings its tables", async ({ browser }) => {
  test.setTimeout(120_000);
  const ann = person("Ann");
  const ops = await operator(browser);
  const page = await newPage(browser, { viewport: { width: 1280, height: 800 } });
  await createAccount(page, await openCompany(ops, unique("Company"), ann.email), ann);

  await menu(page, "Items");
  await page.getByRole("button", { name: "Import" }).click();
  const items = [
    "Name,Group,Unit,Selling price,Colour",
    "โต๊ะไม้,Products,pcs,70,red",
    "Table top,Parts,pcs,abc,",
    "Table leg,Parts,pcs,2,",
  ].join("\n");
  await upload(page, "items.csv", items);
  await expect(page.getByRole("cell", { name: "โต๊ะไม้" })).toBeVisible();
  await page.getByRole("checkbox", { name: /Create groups and units/ }).check();
  await page.getByRole("button", { name: "Check" }).click();
  await expect(page.getByText("What will happen")).toBeVisible();
  await expect(count(page, "Will be created")).toHaveText("2");
  await expect(page.getByRole("row", { name: /^3 With a problem.*“abc”/ })).toBeVisible();
  expect(await fits(page)).toBe(true);
  await page.getByRole("button", { name: "Import 2 rows" }).click();
  await expect(page.getByRole("link", { name: "To the list" })).toBeVisible();
  await expect(page.getByRole("row", { name: /A00001 โต๊ะไม้/ })).toBeVisible();

  // corrected in the result file, which knows the numbers
  const loaded = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download result" }).click();
  const result = readFileSync(await (await loaded).path());
  await menu(page, "Items");
  await expect(page.getByRole("link", { name: "โต๊ะไม้" })).toBeVisible();
  await page.getByRole("button", { name: "Import" }).click();
  await upload(page, "items – result.xlsx", result);
  await page.getByRole("button", { name: "Check" }).click();
  await expect(count(page, "No change")).toHaveText("2");
  await expect(count(page, "With a problem")).toHaveText("1");
  await menu(page, "Items");
  await page.getByRole("button", { name: "Import" }).click();
  await upload(page, "more.csv", "Name,Group,Unit\nTable top,Parts,pcs\n");
  await page.getByRole("button", { name: "Check" }).click();
  await page.getByRole("button", { name: "Import 1 rows" }).click();
  await expect(page.getByRole("link", { name: "To the list" })).toBeVisible();

  await menu(page, "BOMs");
  await page.getByRole("button", { name: "Import" }).click();
  await upload(page, "boms.csv", "Product,Part,Qty\nโต๊ะไม้,Table top,1\nA00001,Table leg,4\n");
  await page.getByRole("button", { name: "Check" }).click();
  await page.getByRole("button", { name: "Import 2 rows" }).click();
  await page.getByRole("link", { name: "To the list" }).click();
  await page.waitForURL(/\/boms$/);
  await expect(page.getByRole("heading", { name: "BOMs", exact: true })).toBeVisible();
  await expect(page.getByRole("row", { name: /โต๊ะไม้/ })).toHaveCount(1);

  await menu(page, "Action log");
  await expect(page.getByRole("row", { name: /Ann.*Created.*A00001 โต๊ะไม้/ }).first()).toBeVisible();
});
