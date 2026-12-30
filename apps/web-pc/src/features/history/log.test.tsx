import type { components } from "@mrp/api-client";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ALL, ANN, Backend, cleanUp, company, open, startFresh } from "../../test/app";

type Entry = components["schemas"]["LogEntry"];

beforeEach(startFresh);
afterEach(cleanUp);

const entry = (n: number, more: Partial<Entry> = {}): Entry => ({
  id: `e${n}`,
  at: "2026-12-28T17:05:00Z", // five past midnight in Thailand
  actor_kind: "member",
  actor_name: "Ann",
  action: "create",
  record_kind: "role",
  record_id: "r",
  record_name: `Role ${n}`,
  changes: null,
  ip: "10.0.0.1",
  ...more,
});

function setUp(query = "", entries = [entry(1)], permissions = ALL) {
  const asked: Record<string, string>[] = [];
  const backend = new Backend({
    "GET /action-log": ({ query }) => {
      const found = Object.fromEntries(query);
      asked.push(found);
      const page = Number(found.page);
      const hits = found.q === "nothing" ? [] : entries;
      const items = hits.slice((page - 1) * 50, page * 50);
      return { items, page, page_size: 50, total: hits.length, more: false };
    },
    "GET /action-log/people": () => [{ id: "ann", name: "Ann" }],
    "GET /members": () => [],
    "GET /invitations": () => [],
    "GET /roles/assignable": () => [],
  });
  backend.me = { ...ANN, companies: [company("a", "Company A", permissions, "viewer")] };
  const app = open(`/c/a/settings/log${query}`);
  return { app, asked, backend };
}

const choose = async (field: string, option: string) => {
  await userEvent.click(await screen.findByRole("combobox", { name: field }));
  await userEvent.click(await screen.findByTitle(option));
};

it("AC-IAM-60 shows who changed what, in words", async () => {
  setUp("", [
    entry(1, {
      action: "update",
      record_name: "preset:sales",
      changes: {
        name: ["preset:sales", "Sellers"],
        permissions: [["roles:read"], ["members:read", "members:update"]],
      },
    }),
    entry(2, {
      actor_kind: "operator",
      actor_name: null,
      record_kind: "company",
      action: "status",
      record_name: "A",
      changes: { status: ["active", "suspended"] },
    }),
    entry(3, {
      record_kind: "account",
      action: "password",
      record_name: "Bob",
      changes: { password: null },
    }),
  ]);
  const [, first, second, third] = await screen.findAllByRole("row");
  expect(first).toHaveTextContent("2026-12-29 00:05");
  expect(first).toHaveTextContent("Role: Sales");
  expect(first).toHaveTextContent("Name: Sales → Sellers");
  expect(first).toHaveTextContent(
    "Permissions: + Members and invitations: View, + Members and invitations: Edit, − Roles: View",
  );
  expect(second).toHaveTextContent("Platform operator");
  expect(second).toHaveTextContent("Status: Active → Suspended");
  expect(third).toHaveTextContent("Password: changed");
});

it("AC-ITM-23 shows items in words, and of a price only that it changed", async () => {
  const changes = { selling_price: null, source: ["made", "purchased"], is_stocked: [true, false] };
  setUp("", [
    entry(1, { action: "update", record_kind: "item", record_name: "A00004 Table", changes }),
    entry(2, { action: "restore", record_kind: "item", record_name: "made" }),
    entry(3, {
      action: "update",
      record_kind: "number_series",
      record_name: "item",
      changes: { width: [5, 4] },
    }),
  ]);
  const [, first, second, third] = await screen.findAllByRole("row");
  expect(first).toHaveTextContent("Item: A00004 Table");
  expect(first).toHaveTextContent("Selling price: changed");
  expect(first).toHaveTextContent("Source: Made here → Purchased");
  expect(first).toHaveTextContent("Kept in stock: Yes → No");
  expect(second).toHaveTextContent("Restored");
  expect(second).toHaveTextContent("Item: made");
  expect(third).toHaveTextContent("Numbers: Items");
  expect(third).toHaveTextContent("Digits: 5 → 4");
});

it("AC-IAM-67 filters on the server", async () => {
  const { app, asked } = setUp(
    "?page=2",
    Array.from({ length: 60 }, (_, n) => entry(n)),
  );
  await screen.findByText("Role: Role 55");
  await choose("Person", "Ann");
  await choose("Action", "Changed");
  await userEvent.type(screen.getByRole("searchbox"), "shift && -day{Enter}");
  await userEvent.type(screen.getByLabelText("From"), "2026-12-29");
  await userEvent.tab();
  const wanted = { actor: "ann", action: "update", q: "shift && -day", since: "2026-12-29" };
  await waitFor(() => expect(asked.at(-1)).toEqual({ page: "1", ...wanted }));
  expect(app.address()).toContain("since=2026-12-29");
  expect(app.address()).not.toContain("page=");
});

it("AC-COM-35 keeps page and filters in the address", async () => {
  const many = Array.from({ length: 120 }, (_, n) => entry(n));
  const { app, asked } = setUp("?action=create", many);
  expect(await screen.findByText("120 in total")).toBeInTheDocument();
  await userEvent.click(screen.getByTitle("2"));
  expect(await screen.findByText("Role: Role 50")).toBeInTheDocument();
  expect(app.address()).toBe("/c/a/settings/log?action=create&page=2");
  await userEvent.click(screen.getByRole("link", { name: "Members" }));
  await waitFor(() => expect(app.at()).toBe("/c/a/settings/members"));
  await act(() => app.goTo(-1));
  expect(await screen.findByText("Role: Role 50")).toBeInTheDocument();
  expect(asked.at(-1)).toEqual({ action: "create", page: "2" });
});

it("AC-COM-36 nothing found is not nothing there", async () => {
  const { app } = setUp("?q=nothing");
  expect(await screen.findByText("Nothing matches these filters")).toBeInTheDocument();
  await userEvent.click(
    within(screen.getByRole("table")).getByRole("button", { name: "Clear filters" }),
  );
  expect(await screen.findByText("Role: Role 1")).toBeInTheDocument();
  expect(app.address()).toBe("/c/a/settings/log");
});

it("a page after the last one leads back", async () => {
  const { app } = setUp("?page=9");
  expect(await screen.findByText(/does not have this many pages/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "To the first page" }));
  expect(await screen.findByText("Role: Role 1")).toBeInTheDocument();
  expect(app.address()).toBe("/c/a/settings/log");
});

it("translates codes only where they are codes", async () => {
  setUp("", [
    entry(1, {
      action: "update",
      record_name: "active",
      changes: { name: ["inactive", "active"] },
    }),
  ]);
  expect(await screen.findByText("Role: active")).toBeInTheDocument();
  expect(screen.getByText("Name: inactive → active")).toBeInTheDocument();
});

it("names the fields of an inquiry in its own way", async () => {
  const changes = { lines: [null, "Oak table: 100 pcs"], contact_name: [null, "Mali"] };
  setUp("", [entry(1, { record_kind: "inquiry", record_name: "IQ00001 Tables", changes })]);
  expect(await screen.findByText("What is wanted: Oak table: 100 pcs")).toBeInTheDocument();
  expect(screen.getByText("Contact person: Mali")).toBeInTheDocument();
});

it("AC-CRM-19 shows customers and contacts with them in their own words", async () => {
  const changes = { status: ["no_contact", "regular"], language: ["th", "en"] };
  setUp("", [
    entry(1, { record_kind: "customer", action: "update", record_name: "CU00001 World", changes }),
    entry(2, {
      record_kind: "interaction",
      record_name: "CU00001 World",
      changes: { kind: [null, "call"], happened_at: [null, "2026-12-28T17:05:00+00:00"] },
    }),
  ]);
  const [, first, second] = await screen.findAllByRole("row");
  expect(first).toHaveTextContent("Status: No contact yet → Regular customer");
  expect(first).toHaveTextContent("Language of documents: Thai → English");
  expect(second).toHaveTextContent("Phone call");
  expect(second).toHaveTextContent("When: 2026-12-29 00:05");
});

it("without any entry it says so", async () => {
  setUp("", []);
  expect(await screen.findByText("Nothing has happened yet")).toBeInTheDocument();
  expect(screen.queryByText("Nothing matches these filters")).toBeNull();
});

it("AC-IAM-68 offers only the kinds that one may see", async () => {
  setUp("", [entry(1)], ["members:read"]);
  await userEvent.click(await screen.findByRole("combobox", { name: "Kind" }));
  expect(await screen.findByTitle("Invitation")).toBeInTheDocument();
  expect(screen.queryByTitle("Role")).toBeNull();
});

it("AC-IAM-69 without the right there is no page", async () => {
  const { backend } = setUp("", [entry(1)], []);
  expect(await screen.findByText(/not have the right to open this page/)).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Action log" })).toBeNull();
  expect(backend.count("GET /action-log")).toBe(0);
});
