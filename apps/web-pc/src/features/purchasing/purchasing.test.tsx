import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ALL, ANN, Backend, cleanUp, company, open, refusal, startFresh } from "../../test/app";
import type { Term, Vendor } from "./fields";

beforeEach(startFresh);
afterEach(cleanUp);

const WOOD: Vendor = {
  id: "wood",
  code: "V00001",
  name: "Wood Inc.",
  other_name: null,
  tax_id: null,
  branch_code: null,
  phone: "02 123",
  email: null,
  website: null,
  address_line1: null,
  address_line2: null,
  district: null,
  province: null,
  postcode: null,
  country: "TH",
  currency: "THB",
  lead_time_days: 3,
  payment_days: null,
  payment_from: "invoice_date",
  notes: null,
  contacts: [{ name: "Anan", job_title: null, phone: null, email: null }],
  deleted: false,
  version: 1,
};
const BOX: Term = {
  id: "box",
  item_id: "top",
  item_code: "A00001",
  item_name: "Table top",
  unit_name: "pcs",
  vendor_id: "wood",
  vendor_code: "V00001",
  vendor_name: "Wood Inc.",
  currency: "THB",
  priority: 10,
  vendor_part_no: "W-1",
  lead_time_days: null,
  vendor_lead_time_days: 3,
  min_quantity: "2",
  vendor_unit: "box",
  conversion: "40",
  whole_units_only: true,
  is_best: true,
  version: 4,
  price: "400",
  price_per_unit: "10",
};
const TOP = {
  id: "top",
  code: "A00001",
  name: "Table top",
  group_id: "gen",
  group_name: "General",
  unit_id: "pcs",
  unit_name: "pcs",
  source: "purchased",
  state: "active",
  is_stocked: true,
  is_sellable: false,
  separate_order: false,
  selling_price: null,
  reorder_point: null,
  min_production_quantity: null,
  barcode: null,
  notes: null,
  deleted: false,
  version: 1,
};

type Body = Record<string, unknown>;
const pageOf = (items: unknown[]) => ({
  items,
  page: 1,
  page_size: 50,
  total: items.length,
  more: false,
});

function setUp(
  path: string,
  options: { permissions?: string[]; terms?: Term[]; item?: Body } = {},
) {
  const { permissions = ALL, terms = [BOX] } = options;
  let vendor = WOOD;
  const sent: [string, Body | undefined, string | null][] = [];
  const asked: string[] = [];
  const note =
    (name: string, answer: (body: Body) => object | undefined) =>
    ({ body, headers }: { body: Body; headers: Headers }) => {
      sent.push([name, body, headers.get("If-Match")]);
      return answer(body);
    };
  const backend = new Backend({
    "GET /vendors": ({ query }) => {
      asked.push(query.toString());
      return pageOf([vendor]);
    },
    "GET /vendors/wood": () => vendor,
    "POST /vendors": note("create", () => vendor),
    "PATCH /vendors/wood": note(
      "change",
      (body) => (vendor = { ...vendor, ...body, version: vendor.version + 1 }),
    ),
    "DELETE /vendors/wood": () =>
      refusal(409, "in_use", { details: { users: "A00001 Table top" } }),
    "GET /vendors/wood/purchase-terms": () => pageOf(terms),
    "GET /items": ({ query }) => {
      asked.push(query.toString());
      return pageOf([TOP]);
    },
    "GET /items/top": () => ({ ...TOP, ...options.item }),
    "GET /items/top/purchase-terms": () => terms,
    "GET /item-groups": () => [{ id: "gen", code: "GEN", name: "General", version: 1 }],
    "GET /units": () => [{ id: "pcs", name: "pcs", conversions: [], version: 1 }],
    "POST /purchase-terms": note("new term", () => BOX),
    "PATCH /purchase-terms/box": note("term", () => BOX),
    "DELETE /purchase-terms/box": note("delete term", () => undefined),
  });
  backend.me = { ...ANN, companies: [company("a", "Company A", permissions, "manager")] };
  open(`/c/a${path}`);
  return { asked, backend, sent };
}

const press = async (name: string) => userEvent.click(await screen.findByRole("button", { name }));
const type = async (field: string, text: string) => {
  const input = await screen.findByLabelText(field);
  await userEvent.clear(input);
  if (text) await userEvent.type(input, text);
};
const choose = async (field: string, option: string) => {
  await userEvent.click(await screen.findByRole("combobox", { name: field }));
  await userEvent.click(await screen.findByTitle(option));
};
const terms = async () => within(await screen.findByRole("region", { name: "Purchase terms" }));

it("AC-VEN-01 a new vendor needs only a name", async () => {
  const { sent } = setUp("/vendors/new");
  await press("Save vendor");
  expect(await screen.findByText("Fill in this field.")).toBeInTheDocument();
  await type("Name", " Wood Inc. ");
  await press("Save vendor");
  const body = {
    name: "Wood Inc.",
    country: "TH",
    currency: "THB",
    contacts: [],
  };
  await waitFor(() => expect(sent).toEqual([["create", body, null]]));
  expect(await screen.findByRole("heading", { name: "V00001 Wood Inc." })).toBeInTheDocument();
});

it("AC-VEN-03 a wrong tax ID stands at its field; other countries have no branch", async () => {
  const { backend } = setUp("/vendors/wood");
  backend.handlers["PATCH /vendors/wood"] = () =>
    refusal(422, "tax_id_check_digit", { fields: ["tax_id"] });
  await type("Tax ID", "0105536000316");
  await press("Save vendor");
  expect(await screen.findByText(/the last one must fit the others/)).toBeInTheDocument();
  expect(screen.getByLabelText("Branch")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("combobox", { name: "Country" }));
  await userEvent.keyboard("China");
  await userEvent.click(await screen.findByTitle("China"));
  await waitFor(() => expect(screen.queryByLabelText("Branch")).toBeNull());
});

it("AC-VEN-05 contacts; only what was changed is sent", async () => {
  const { sent } = setUp("/vendors/wood");
  await press("Remove contact 1");
  await press("Add a contact");
  await type("Name of the contact 1", "Somchai");
  await type("Email 1", "som@wood.th");
  await type("Lead time", "5");
  await press("Save vendor");
  const contacts = [{ name: "Somchai", job_title: null, phone: null, email: "som@wood.th" }];
  await waitFor(() => expect(sent).toEqual([["change", { lead_time_days: 5, contacts }, '"1"']]));
});

it("days are whole numbers up to a limit", async () => {
  const { sent } = setUp("/vendors/wood");
  for (const wrong of ["1.5", "1000"]) {
    await type("Lead time", wrong);
    await press("Save vendor");
    expect(await screen.findByText("Enter a whole number from 0 to 999.")).toBeInTheDocument();
  }
  expect(sent).toEqual([]);
});

it("somebody else has saved the vendor meanwhile: both values, then mine", async () => {
  const { backend, sent } = setUp("/vendors/wood");
  await type("Lead time", "5");
  const save = backend.handlers["PATCH /vendors/wood"]!;
  const details = { actor: "member", name: "Bob", at: "2026-12-29T03:15:00Z" };
  backend.handlers["PATCH /vendors/wood"] = (request) =>
    request.headers.get("If-Match") === '"9"'
      ? save(request)
      : refusal(409, "version_conflict", { details });
  const contacts = [{ name: "Mali", job_title: null, phone: null, email: null }];
  backend.handlers["GET /vendors/wood"] = () => ({ ...WOOD, contacts, version: 9 });
  await press("Save vendor");
  expect(
    await screen.findByRole("row", { name: "Contacts Mali Not changed by you" }),
  ).toBeInTheDocument();
  expect(screen.getByRole("row", { name: "Lead time 3 5" })).toBeInTheDocument();
  await press("Keep mine and save");
  await waitFor(() => expect(sent).toEqual([["change", { lead_time_days: 5 }, '"9"']]));
});

it("AC-VEN-06 the list searches on the server", async () => {
  const { asked } = setUp("/vendors");
  await userEvent.type(await screen.findByRole("searchbox"), "ไม้{Enter}");
  await waitFor(() => expect(new URLSearchParams(asked.at(-1)).get("q")).toBe("ไม้"));
  expect(screen.getByRole("link", { name: "Wood Inc." })).toBeInTheDocument();
});

it("AC-VEN-07 a vendor with terms stays, and the page says for which items", async () => {
  setUp("/vendors/wood");
  await press("Delete vendor");
  const dialog = within(await screen.findByRole("dialog"));
  await userEvent.click(dialog.getByRole("button", { name: "Delete vendor" }));
  expect(await screen.findByText("This is still in use: A00001 Table top.")).toBeInTheDocument();
});

it("AC-VEN-10, 13 the terms of an item, with the price of one piece", async () => {
  setUp("/items/top");
  const section = await terms();
  const row = await section.findByRole("row", { name: /Wood Inc/ });
  expect(row).toHaveTextContent("Preferred400.00 THB / box10.00 THB for 1 pcs");
  expect(row).toHaveTextContent("2 box3 days");
});

it("a new term: vendor, price and boxes", async () => {
  const { sent, asked } = setUp("/items/top", { terms: [] });
  await press("New purchase terms");
  await press("Save terms");
  await waitFor(() => expect(screen.getAllByText("Fill in this field.")).toHaveLength(2));
  await choose("Vendor", "V00001 Wood Inc.");
  expect(asked.at(-1)).toContain("sort=name");
  await type("Purchase price", "400");
  const dialog = within(screen.getByRole("dialog"));
  expect(dialog.getByText("THB / pcs")).toBeInTheDocument();
  await type("Unit of the vendor", "box");
  expect(await dialog.findByText("THB / box")).toBeInTheDocument();
  await type("1 box is", "0");
  await press("Save terms");
  expect(await screen.findByText(/Enter a number above 0/)).toBeInTheDocument();
  await type("1 box is", "40");
  await userEvent.click(screen.getByLabelText("Whole units only"));
  await press("Save terms");
  const body = {
    item_id: "top",
    vendor_id: "wood",
    priority: 10,
    price: "400",
    vendor_part_no: null,
    lead_time_days: null,
    min_quantity: "0",
    vendor_unit: "box",
    conversion: "40",
    whole_units_only: true,
  };
  await waitFor(() => expect(sent).toEqual([["new term", body, null]]));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});

it("AC-VEN-12 a vendor that was deleted meanwhile is refused at the field", async () => {
  const { backend } = setUp("/items/top", { terms: [] });
  backend.handlers["POST /purchase-terms"] = () =>
    refusal(422, "validation_error", { key: "validation", fields: ["vendor_id"] });
  await press("New purchase terms");
  await choose("Vendor", "V00001 Wood Inc.");
  await type("Purchase price", "4");
  await press("Save terms");
  const dialog = await screen.findByRole("dialog");
  await waitFor(() => expect(dialog.querySelectorAll(".ant-form-item-has-error")).toHaveLength(1));
});

it("without the box there is nothing left to convert", async () => {
  const { sent } = setUp("/vendors/wood");
  await press("Edit: A00001 Table top");
  await type("Unit of the vendor", "");
  await press("Save terms");
  const change = { vendor_unit: null, conversion: null, whole_units_only: false };
  await waitFor(() => expect(sent).toEqual([["term", change, '"4"']]));
});

it("a term is deleted after a question", async () => {
  const { sent } = setUp("/vendors/wood");
  await press("Delete: A00001 Table top");
  const dialog = within(await screen.findByRole("dialog"));
  await userEvent.click(dialog.getByRole("button", { name: "Delete" }));
  await waitFor(() => expect(sent).toEqual([["delete term", undefined, '"4"']]));
});

it("what depends on the vendor is read again after a save", async () => {
  const { backend } = setUp("/vendors/wood");
  await (await terms()).findByRole("row", { name: /Table top/ });
  await type("Lead time", "5");
  await press("Save vendor");
  await waitFor(() => expect(backend.count("GET /vendors/wood/purchase-terms")).toBe(2));
});

it("AC-COM-30 leaving with a dialog open asks about the form below as well", async () => {
  setUp("/items/top");
  await type("Name", "Desk top");
  await press("New purchase terms");
  await screen.findByRole("dialog");
  await userEvent.click(screen.getByText("Units", { selector: "a" }));
  expect(await screen.findByText("Leave without saving?")).toBeInTheDocument();
  expect(screen.getByLabelText("Name")).toHaveValue("Desk top");
});

it("Enter never chooses from the answer to an earlier search", async () => {
  const { backend } = setUp("/items/top", { terms: [] });
  await press("New purchase terms");
  const field = await screen.findByRole("combobox", { name: "Vendor" });
  await userEvent.click(field);
  await screen.findByTitle("V00001 Wood Inc.");
  backend.handlers["GET /vendors"] = () => refusal(403, "forbidden");
  await userEvent.type(field, "Acme{Enter}");
  expect(screen.queryByTitle("V00001 Wood Inc.")).toBeNull();
  expect(screen.queryByText("Nothing found")).toBeNull();
  expect(await screen.findByText(/role does not allow this/)).toBeInTheDocument();
});

it("somebody who may only see prices does not change them by the unit", async () => {
  const permissions = ["items:read", "vendors:read", "vendors:update", "costs:read"];
  const { sent } = setUp("/items/top", { permissions });
  await press("Edit: Wood Inc.");
  expect(await screen.findByLabelText("Unit of the vendor")).toBeDisabled();
  expect(screen.getByLabelText("1 box is")).toBeDisabled();
  await type("Priority", "20");
  await press("Save terms");
  await waitFor(() => expect(sent).toEqual([["term", { priority: 20 }, '"4"']]));
});

it("AC-VEN-11 an item that is made: old terms, but no new ones", async () => {
  setUp("/items/top", { item: { source: "made" } });
  expect(await (await terms()).findByText("Wood Inc.")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "New purchase terms" })).toBeNull();
});

it("an item that was never bought has no purchase terms at all", async () => {
  const { backend } = setUp("/items/top", { item: { source: "made" }, terms: [] });
  await screen.findByRole("heading", { name: "A00001 Table top" });
  await waitFor(() => expect(backend.count("GET /items/top/purchase-terms")).toBe(1));
  expect(screen.queryByRole("region", { name: "Purchase terms" })).toBeNull();
});

it("AC-VEN-17 without the right there are no prices and no buttons", async () => {
  const hidden = { ...BOX };
  delete hidden.price;
  delete hidden.price_per_unit;
  setUp("/items/top", { permissions: ["items:read", "vendors:read"], terms: [hidden] });
  const section = await terms();
  expect(await section.findByText("W-1")).toBeInTheDocument();
  expect(section.queryByText("Purchase price")).toBeNull();
  expect(section.queryByRole("button")).toBeNull();
});

it("AC-VEN-19 without the right there are no vendors", async () => {
  const { backend } = setUp("/items/top", { permissions: ["items:read"] });
  await screen.findByRole("heading", { name: "A00001 Table top" });
  expect(screen.queryByRole("link", { name: "Vendors" })).toBeNull();
  expect(screen.queryByRole("region", { name: "Purchase terms" })).toBeNull();
  expect(backend.count("GET /items/top/purchase-terms")).toBe(0);
});
