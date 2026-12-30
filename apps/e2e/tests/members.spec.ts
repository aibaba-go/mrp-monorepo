import { expect, type Page } from "@playwright/test";

import {
  APP,
  createAccount,
  fits,
  newPage,
  openCompany,
  operator,
  person,
  signIn,
  takeLink,
  test,
  unique,
} from "./system";

async function choose(page: Page, role: string) {
  await page.getByRole("combobox", { name: "Role" }).press("ArrowDown"); // opens the list
  await page.locator(".ant-select-item-option").filter({ hasText: role }).click();
}

test("from opening a company to a member who may no longer enter", async ({ browser }) => {
  test.setTimeout(120_000);
  const [ann, bob, company] = [person("Ann"), person("Bob"), unique("Company")];
  const ops = await operator(browser);
  const invitation = await openCompany(ops, company, ann.email);

  await test.step("AC-COM-33 the administrator joins on a phone", async () => {
    const phone = await newPage(browser, { viewport: { width: 390, height: 780 }, hasTouch: true });
    await phone.goto(invitation);
    await expect(phone.getByText(`You are invited to join ${company}.`)).toBeVisible();
    expect(await fits(phone)).toBe(true);
    expect(phone.url()).toBe(`${APP}/invitation`); // the secret is gone from the address
    await createAccount(phone, invitation, ann);
    await phone.context().close();
  });

  const office = await newPage(browser, { viewport: { width: 1280, height: 800 } });
  await signIn(office, ann);
  await office.getByRole("link", { name: "Members" }).first().click();
  await office.getByRole("button", { name: "Invite" }).click();
  await office.getByLabel("Email").fill(bob.email);
  await choose(office, "Sales");
  await office.getByRole("dialog").getByRole("button", { name: "Invite" }).click();
  const forBob = await takeLink(office);
  const row = office.getByRole("row").filter({ hasText: bob.email });
  await expect(row).toContainText("Invited");

  const bobs = await newPage(browser);
  await createAccount(bobs, forBob, bob);
  await expect(bobs.getByRole("menuitem", { name: "Members" })).toHaveCount(0);

  await test.step("a new role shows after the next step, without signing in again", async () => {
    await office.reload();
    await expect(row).toContainText("Active");
    expect(await fits(office)).toBe(true);
    await office.getByRole("button", { name: "Change role: Bob" }).click();
    await choose(office, "Viewer");
    await office.getByRole("button", { name: "Save role" }).click();
    await expect(row).toContainText("Viewer");
    await bobs.reload();
    await bobs.getByRole("menuitem", { name: "Members" }).getByRole("link").click();
    await expect(bobs.getByRole("cell", { name: ann.email, exact: true })).toBeVisible();
    await expect(bobs.getByRole("button", { name: "Invite" })).toHaveCount(0);
  });

  await office.getByRole("button", { name: "Deactivate: Bob" }).click();
  await office.getByRole("dialog").getByRole("button", { name: "Deactivate" }).click();
  await expect(row).toContainText("Deactivated");
  await bobs.reload();
  await expect(bobs.getByText("This company cannot be opened")).toBeVisible();
  await expect(bobs.getByRole("cell")).toHaveCount(0);

  await test.step("the action log tells about it", async () => {
    await office.getByRole("menuitem", { name: "Action log" }).getByRole("link").click();
    const newest = office.getByRole("row").nth(1);
    await expect(newest).toContainText("Member: Bob");
    await expect(newest).toContainText("Status: Active → Deactivated");
    expect(await fits(office)).toBe(true);
    await office.getByRole("searchbox").fill("bob && -example");
    await office.getByRole("searchbox").press("Enter");
    await expect(office).toHaveURL(/q=bob/);
    await expect(office.getByRole("row", { name: /Role: Sales → Viewer/ })).toBeVisible();
    await expect(office.getByText("Invitation:")).toHaveCount(0);
    await office.reload();
    await expect(office.getByRole("row", { name: /Role: Sales → Viewer/ })).toBeVisible();
  });

  await test.step("AC-IAM-45, 46 a link of the operator sets a new password, once", async () => {
    await ops.getByRole("menuitem", { name: "Password reset" }).getByRole("link").click();
    await ops.getByLabel("Email of the account").fill(ann.email);
    await ops.getByRole("button", { name: "Create link" }).click();
    const link = await takeLink(ops);
    const setPassword = async (page: Page, password: string) => {
      await page.goto(link);
      await page.getByLabel("New password").fill(password);
      await page.getByLabel("Repeat the password").fill(password);
      await page.getByRole("button", { name: "Set password" }).click();
    };
    const elsewhere = await newPage(browser);
    await setPassword(elsewhere, "another-long-one");
    await expect(elsewhere.getByText("The new password is set.")).toBeVisible();
    await setPassword(elsewhere, "third-long-enough");
    await expect(elsewhere.getByText("This link is not valid")).toBeVisible();
    // the earlier sessions have ended
    await office.getByRole("menuitem", { name: "Roles" }).getByRole("link").click();
    await expect(office.getByText("Sign in to continue")).toBeVisible();
    const again = office.getByRole("dialog");
    await again.getByLabel("Email").fill(ann.email);
    await again.getByLabel("Password").fill("another-long-one");
    await again.getByRole("button", { name: "Sign in" }).click();
    await expect(office.getByRole("cell", { name: "Administrator" })).toBeVisible();
  });
});

/** Whether somebody can see that the element with the focus has it. */
const focusShows = (page: Page) =>
  page.evaluate(async () => {
    const element = document.activeElement as HTMLElement;
    const around = [element];
    for (let i = 0; i < 4 && around.at(-1)!.parentElement; i++)
      around.push(around.at(-1)!.parentElement!);
    const looks = () =>
      around
        .map((e) => getComputedStyle(e))
        .map((s) => [s.outlineStyle, s.outlineWidth, s.boxShadow, s.borderColor].join())
        .join("|");
    const wait = () => new Promise((done) => setTimeout(done, 350)); // transitions
    await wait();
    const focused = looks();
    element.blur();
    await wait();
    const plain = looks();
    element.focus();
    return focused !== plain;
  });

/** Presses Tab until the wanted element has the focus. */
async function tabTo(page: Page, role: Parameters<Page["getByRole"]>[0], name: string) {
  const wanted = page.getByRole(role, { name, exact: true }).last();
  await expect(wanted).toBeVisible();
  // the start page has every page twice: in the menu and as a tile
  for (let i = 0; i < 100; i++) {
    if (await wanted.evaluate((element) => element === document.activeElement)) return;
    await page.keyboard.press("Tab");
  }
  throw new Error(`${role} "${name}" cannot be reached with Tab`);
}

/** Opens the menu of a button and chooses an entry, with the keyboard. */
async function pick(page: Page, button: string, entry: string) {
  await page.getByRole("button", { name: button, exact: true }).focus();
  await page.keyboard.press("Enter");
  const wanted = page.getByRole("menuitem", { name: entry });
  await expect(wanted).toBeVisible();
  // the focus is on the entry or on the link inside it, and gets there a little later
  const chosen = () => wanted.evaluate((element) => element.contains(document.activeElement));
  for (let i = 0; i < 5; i++) {
    await page.waitForTimeout(150);
    if (await chosen()) break;
    await page.keyboard.press("ArrowDown");
  }
  expect(await chosen()).toBe(true);
  await page.keyboard.press("Enter");
}

test("AC-COM-34 inviting somebody with the keyboard only", async ({ browser }) => {
  const [ann, bob] = [person("Ann"), person("Bob")];
  const ops = await operator(browser);
  const link = await openCompany(ops, unique("Company"), ann.email);
  await createAccount(await newPage(browser), link, ann);

  const page = await newPage(browser, { permissions: ["clipboard-read", "clipboard-write"] });
  await page.goto(APP);
  await tabTo(page, "textbox", "Email");
  await page.keyboard.type(ann.email);
  await tabTo(page, "textbox", "Password");
  await page.keyboard.type(ann.password);
  await page.keyboard.press("Enter");
  await expect(page.getByText("Hello, Ann")).toBeVisible();
  await tabTo(page, "link", "Members");
  expect(await focusShows(page)).toBe(true);
  await page.keyboard.press("Enter");
  await tabTo(page, "button", "Invite");
  expect(await focusShows(page)).toBe(true);
  await page.keyboard.press("Enter");
  await expect(page.getByLabel("Email")).toBeFocused();
  await page.keyboard.type(bob.email);
  await tabTo(page, "combobox", "Role");
  expect(await focusShows(page)).toBe(true);
  await page.keyboard.press("ArrowDown"); // opens the list
  await expect(page.getByTitle("Administrator")).toBeVisible();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await page.keyboard.press("Tab");
  await tabTo(page, "button", "Invite");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: "Copy" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByText("Copied")).toBeVisible();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toContain("/invitation#token=");
  await tabTo(page, "button", "Close");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Invite" })).toBeFocused();
  await expect(page.getByRole("cell", { name: bob.email, exact: true })).toBeVisible();

  // the menu of the person, from the first entry to the last
  await pick(page, "Ann", "My account");
  await expect(page.getByRole("heading", { name: "My account" })).toBeVisible();
  await pick(page, "Ann", "Sign out");
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
});

test("AC-COM-17, 34 switching the company with the keyboard; AC-COM-25 offline", async ({
  browser,
}) => {
  const ann = person("Ann");
  const ops = await operator(browser);
  const [a, b] = [unique("First"), unique("Second")];
  const page = await newPage(browser);
  await createAccount(page, await openCompany(ops, a, ann.email), ann);
  await page.goto(await openCompany(ops, b, ann.email));
  await page.getByRole("button", { name: "Join" }).click();
  await pick(page, `${b}, switch company`, a);
  await expect(page.getByRole("button", { name: `${a}, switch company` })).toBeVisible();

  const members = page.getByRole("menuitem", { name: "Members" }).getByRole("link");
  await page.context().setOffline(true);
  await members.click(); // its code was never loaded
  await expect(page.getByText("This page could not be loaded")).toBeVisible();
  await expect(members).toBeVisible();
  await page.context().setOffline(false);
  await page.getByRole("button", { name: "Retry" }).click();
  await expect(page.getByRole("cell", { name: ann.email, exact: true })).toBeVisible();
  await page.getByRole("menuitem", { name: "Roles" }).getByRole("link").click();
  await expect(page.getByRole("cell", { name: "Sales" })).toBeVisible();
  await page.waitForTimeout(500);
  await page.context().setOffline(true);
  await page.getByRole("button", { name: "New role" }).click();
  await page.getByLabel("Name").fill("Night");
  await page.getByRole("button", { name: "Save role" }).click();
  await expect(page.getByText(/Cannot reach the server/)).toBeVisible();
  await expect(page.getByLabel("Name")).toHaveValue("Night");
});

test("AC-COM-24 signing out in one tab ends the other", async ({ browser }) => {
  const ann = person("Ann");
  const ops = await operator(browser);
  const first = await newPage(browser);
  await createAccount(first, await openCompany(ops, unique("Company"), ann.email), ann);
  const second = await first.context().newPage();
  await second.goto(first.url());
  await expect(second.getByText("Hello, Ann")).toBeVisible();
  await first.getByRole("button", { name: "Ann" }).click();
  await first.getByRole("link", { name: "Sign out" }).click();
  await expect(first.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await expect(second.getByText("Sign in to continue")).toBeVisible();
});

test("AC-COM-05 two people edit the same role", async ({ browser }) => {
  const ann = person("Ann");
  const ops = await operator(browser);
  const first = await newPage(browser);
  await createAccount(first, await openCompany(ops, unique("Company"), ann.email), ann);
  await first.goto(`${first.url()}/settings/roles`);
  await first.getByRole("link", { name: "Sales" }).click();
  await expect(first.getByLabel("Name")).toHaveValue("Sales");
  const second = await first.context().newPage();
  await second.goto(first.url());
  await second.getByLabel("Members and invitations: View").check();
  await second.getByRole("button", { name: "Save role" }).click();
  await expect(second.getByRole("heading", { name: "Roles" })).toBeVisible();
  await first.getByLabel("Name").fill("Sellers");
  await first.getByRole("button", { name: "Save role" }).click();
  await expect(first.getByText(/Ann saved this at/)).toBeVisible();
  await first.getByRole("button", { name: "Keep mine and save" }).click();
  await expect(
    first.getByRole("row", { name: /^Sellers .*Members and invitations: View/ }),
  ).toBeVisible();
});

test("AC-ADM-18, 24 an operator enters a company, changes a role and leaves", async ({
  browser,
}) => {
  const ann = person("Ann");
  const company = unique("Company");
  const ops = await operator(browser);
  const office = await newPage(browser);
  await createAccount(office, await openCompany(ops, company, ann.email), ann);

  // the stack in CI does not know its port; the browser takes the part behind "#" along
  await ops.context().route(
    ({ origin, pathname }) => pathname === "/visit" && origin !== new URL(APP).origin,
    (route) => route.fulfill({ status: 302, headers: { location: `${APP}/visit` } }),
  );
  const opened = ops.context().waitForEvent("page");
  await ops.getByRole("button", { name: `Enter: ${company}` }).click();
  const visit = await opened;
  const notice = visit.getByRole("note");
  await expect(notice).toContainText(`You are in ${company} as a platform operator`);
  await visit.getByRole("menuitem", { name: "Roles" }).getByRole("link").click();
  await visit.getByRole("link", { name: "Sales" }).click();
  await visit.getByLabel("Name").fill("Sellers");
  await visit.getByRole("button", { name: "Save role" }).click();
  await expect(visit.getByRole("link", { name: "Sellers" })).toBeVisible();
  await expect(notice).toBeVisible();
  await notice.getByRole("link", { name: "Leave" }).click();
  await expect(visit.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await ops.reload();
  await expect(ops.getByRole("heading", { name: "Companies" })).toBeVisible();

  await office.getByRole("menuitem", { name: "Action log" }).getByRole("link").click();
  const rows = office.getByRole("row").filter({ hasText: "Platform operator" });
  await expect(rows.nth(0)).toContainText("Left the company");
  await expect(rows.nth(1)).toContainText("Name: Sales → Sellers");
  await expect(rows.nth(2)).toContainText("Entered the company");
});
