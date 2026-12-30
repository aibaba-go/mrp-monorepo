import type { components } from "@mrp/api-client";
import {
  cleanUp,
  FakeBackend,
  openApp,
  refusal,
  signInAs,
  startFresh,
  type Handler,
} from "@mrp/ui/test/app";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { routes } from "./routes";

beforeEach(startFresh);
afterEach(cleanUp);

const OPS = { username: "ops" };
const open = (path = "/") => openApp(routes, path);
const signIn = () => signInAs("User name", "ops");
const backend = (handlers: Record<string, Handler> = {}) =>
  new FakeBackend([OPS], handlers, "/admin");
const press = async (name: string) => userEvent.click(await screen.findByRole("button", { name }));
const inDialog = async () => within(await screen.findByRole("dialog"));

/** Company A waits for its administrator, company B has one. */
function withCompanies() {
  let companies: components["schemas"]["Company"][] = [
    {
      id: "a",
      name: "Company A",
      status: "active",
      created_at: "2026-12-30T18:00:00Z", // the 31st in Thailand
      administrator_joined: false,
      stock_differs: false,
    },
  ];
  const joined = { administrator_joined: true, stock_differs: true };
  companies.push({ ...companies[0]!, id: "b", name: "Company B", ...joined });
  const link = (n: number) => ({ link: `http://x/invitation#token=${n}`, email_sent: false });
  const fake = backend({
    "GET /admin/companies": () => companies,
    "POST /admin/companies": ({ body }: { body: { name: string } }) => {
      companies = [...companies, { ...companies[0]!, id: "c", name: body.name }];
      return { id: "c", invitation: link(1) };
    },
    "POST /admin/companies/a/invitation": () => link(2),
    "POST /admin/companies/a/suspend": () => void (companies[0]!.status = "suspended"),
    "POST /admin/companies/a/resume": () => void (companies[0]!.status = "active"),
  });
  fake.me = OPS;
  return fake;
}
const row = async (name: string) =>
  within((await screen.findByRole("cell", { name })).closest("tr")!);

it("signs in and out", async () => {
  withCompanies().me = null;
  const app = open();
  await signIn();
  await row("Company A");
  await userEvent.click(screen.getByRole("button", { name: "ops" }));
  await userEvent.click(await screen.findByRole("link", { name: "Sign out" }));
  await waitFor(() => expect(app.left).toEqual(["/sign-in"]));
});

it("AC-ADM-12 opens a company", async () => {
  withCompanies();
  open();
  await press("Open company");
  let dialog = await inDialog();
  await userEvent.type(dialog.getByLabelText("Company name"), "ทดสอบ");
  await userEvent.type(dialog.getByLabelText("Email of the administrator"), "ann@example.com");
  await userEvent.click(dialog.getByRole("button", { name: "Open company" }));
  expect(await screen.findByText(/No email was sent.*ann@example.com/)).toBeInTheDocument();
  dialog = await inDialog();
  expect(dialog.getByLabelText("Link")).toHaveValue("http://x/invitation#token=1");
  expect(dialog.getByText(/After closing you cannot see it again/)).toBeInTheDocument();
  await userEvent.click(dialog.getByRole("button", { name: "Close" }));
  expect((await row("ทดสอบ")).getByText("Not joined yet")).toBeInTheDocument();
  expect((await row("ทดสอบ")).getByText("2026-12-31")).toBeInTheDocument();
});

it("AC-ADM-13 invites again only where nobody has joined", async () => {
  withCompanies();
  open();
  await row("Company B");
  expect(screen.queryByRole("button", { name: "New invitation: Company B" })).toBeNull();
  await press("New invitation: Company A");
  const dialog = await inDialog();
  await userEvent.type(dialog.getByLabelText("Email of the administrator"), "ann@example.com");
  await userEvent.click(dialog.getByRole("button", { name: "New invitation" }));
  expect(await screen.findByLabelText("Link")).toHaveValue("http://x/invitation#token=2");
});

it("AC-ADM-14 suspends after asking, and resumes", async () => {
  withCompanies();
  open();
  await press("Suspend: Company A");
  const dialog = await inDialog();
  expect(dialog.getByText("Suspend Company A?")).toBeInTheDocument();
  expect(dialog.getByText(/No member.*from this moment.*All data stays/)).toBeInTheDocument();
  await userEvent.click(dialog.getByRole("button", { name: "Suspend" }));
  expect(await screen.findByText("Suspended")).toBeInTheDocument();
  await press("Resume: Company A");
  await userEvent.click((await inDialog()).getByRole("button", { name: "Resume" }));
  await waitFor(() => expect(screen.queryByText("Suspended")).toBeNull());
  expect((await row("Company A")).getByText("Active")).toBeInTheDocument();
});

it("AC-ADM-15 offers no way to a customer's data", async () => {
  withCompanies();
  open();
  await row("Company A");
  const menu = within(screen.getByRole("navigation"));
  expect(menu.getAllByRole("link").map((link) => link.textContent)).toEqual([
    "Companies",
    "Password reset",
  ]);
  expect(within(screen.getByRole("table")).queryAllByRole("link")).toEqual([]);
  expect((await row("Company B")).getAllByRole("button").map((b) => b.textContent)).toEqual([
    "Enter",
    "Suspend",
  ]);
});

it("AC-ADM-24 enters a company in a new tab, also a suspended one", async () => {
  const fake = withCompanies();
  fake.handlers["POST /admin/companies/a/visit"] = () => ({ link: "http://x/visit#token=4" });
  const app = open();
  await press("Enter: Company A");
  await waitFor(() => expect(app.left).toEqual(["http://x/visit#token=4"]));
  await press("Suspend: Company A");
  await userEvent.click((await inDialog()).getByRole("button", { name: "Suspend" }));
  expect(await screen.findByRole("button", { name: "Enter: Company A" })).toBeInTheDocument();
  fake.handlers["POST /admin/companies/a/visit"] = () => refusal(404, "not_found");
  await press("Enter: Company A");
  expect(await screen.findByText(/does not exist/)).toBeInTheDocument();
});

it("AC-ADM-16 keeps what was typed when the session has ended", async () => {
  const fake = withCompanies();
  open();
  await press("Open company");
  await userEvent.type(await screen.findByLabelText("Company name"), "Siam");
  await userEvent.type(screen.getByLabelText("Email of the administrator"), "ann@example.com");
  fake.me = null;
  await userEvent.click((await inDialog()).getByRole("button", { name: "Open company" }));
  await screen.findByText("Sign in to continue");
  await signIn();
  await waitFor(() => expect(screen.queryByText("Sign in to continue")).toBeNull());
  expect(screen.getByLabelText("Company name")).toHaveValue("Siam");
  expect(screen.getByLabelText("Email of the administrator")).toHaveValue("ann@example.com");
  expect(screen.queryByRole("cell", { name: "Siam" })).toBeNull();
});

it("AC-ADM-17 creates a link for a new password", async () => {
  const fake = backend({
    "POST /admin/password-reset": ({ body }: { body: { email: string } }) =>
      body.email === "ann@example.com"
        ? { link: "http://x/new-password#token=3" }
        : refusal(404, "not_found"),
  });
  fake.me = OPS;
  open("/password-reset");
  expect(await screen.findByText("First make sure who is asking")).toBeInTheDocument();
  const email = screen.getByLabelText("Email of the account");
  await userEvent.type(email, "nobody@example.com");
  await press("Create link");
  expect(await screen.findByText("There is no account with this email.")).toBeInTheDocument();
  await userEvent.clear(email);
  await userEvent.type(email, "ann@example.com");
  await press("Create link");
  expect(await screen.findByLabelText("Link")).toHaveValue("http://x/new-password#token=3");
  await press("Close");
  await waitFor(() => expect(screen.queryByLabelText("Link")).toBeNull());
});

describe("the status page", () => {
  it("AC-PLAT-11 shows version and state without signing in", async () => {
    const fake = backend();
    open("/status");
    expect(await screen.findByText("The system is running")).toBeInTheDocument();
    expect(screen.getByText("Version abc123")).toBeInTheDocument();
    expect(fake.count("GET /admin/me")).toBe(0);
  });

  it("AC-PLAT-13 is in the chosen language", async () => {
    backend();
    open("/status");
    await userEvent.click(await screen.findByRole("combobox", { name: "Language" }));
    await userEvent.click(await screen.findByTitle("ไทย"));
    expect(await screen.findByText("ระบบทำงานปกติ")).toBeInTheDocument();
    expect(document.documentElement.lang).toBe("th");
  });
});

it("AC-INV-53 marks a company whose stock has differences", async () => {
  withCompanies();
  open();
  expect((await row("Company B")).getByText("Stock has differences")).toBeInTheDocument();
  expect((await row("Company A")).queryByText("Stock has differences")).toBeNull();
});
