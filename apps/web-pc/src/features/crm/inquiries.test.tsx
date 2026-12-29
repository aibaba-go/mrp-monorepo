import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { dayFromToday } from "@mrp/ui";

import { ALL, ANN, Backend, cleanUp, company, open, refusal, startFresh } from "../../test/app";
import type { Inquiry } from "./inquiryFields";

beforeEach(startFresh);
afterEach(cleanUp);

const LINE = {
  id: "line",
  requirement: "Oak table 120 × 60\nlike last year",
  item_id: null,
  item_code: null,
  item_name: null,
  item_state: null,
  item_source: null,
  unit_id: "pcs",
  unit_name: "pcs",
  quantities: ["100", "200"],
};
const TABLES: Inquiry = {
  id: "tables",
  code: "IQ00001",
  title: "Oak tables",
  customer_id: "world",
  customer_code: "CU00001",
  customer_name: "Furniture World",
  status: "new",
  lost_reason: null,
  contact_name: null,
  customer_reference: null,
  received_on: "2026-12-01",
  wanted_on: "2020-01-01",
  manager_id: "m-ann",
  manager_name: "Ann",
  notes: null,
  lines: [LINE],
  deleted: false,
  version: 1,
};
const DRAFT = {
  item_id: "oak",
  item_code: "A00009",
  item_name: "Oak table",
  item_state: "draft" as const,
  item_source: "made" as const,
};
const ITEM = {
  id: "oak",
  code: "A00009",
  name: "Oak table",
  state: "draft",
  source: "made",
  unit_id: "kg",
  unit_name: "kg",
};
const WORLD = {
  id: "world",
  code: "CU00001",
  name: "Furniture World",
  contacts: [{ name: "Mali" }],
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
  options: { permissions?: string[]; inquiry?: Partial<Inquiry>; boms?: unknown[] } = {},
) {
  let inquiry: Inquiry = { ...TABLES, ...options.inquiry };
  const sent: [string, Body | undefined, string | null][] = [];
  const asked: Record<string, string>[] = [];
  const note =
    (name: string, answer: (body: Body) => object) =>
    ({ body, headers }: { body: Body; headers: Headers }) => {
      sent.push([name, body, headers.get("If-Match")]);
      return answer(body);
    };
  const backend = new Backend({
    "GET /inquiries": ({ query }) => {
      asked.push(Object.fromEntries(query));
      return pageOf([inquiry]);
    },
    "GET /inquiries/tables": () => inquiry,
    "POST /inquiries": note("create", () => inquiry),
    "PATCH /inquiries/tables": note(
      "change",
      ({ status }) =>
        (inquiry = {
          ...inquiry,
          ...(status ? { status: status as Inquiry["status"] } : {}),
          version: inquiry.version + 1,
        }),
    ),
    "GET /customers": () => pageOf([WORLD]),
    "GET /customers/world": () => WORLD,
    "GET /customer-managers": () => [{ id: "m-ann", name: "Ann", active: true }],
    "GET /units": () => [
      { id: "kg", name: "kg", conversions: [], version: 1 },
      { id: "pcs", name: "pcs", conversions: [], version: 1 },
    ],
    "GET /item-groups": () => [{ id: "gen", code: "GEN", name: "General", version: 1 }],
    "GET /items": () => pageOf([ITEM]),
    "POST /items": note("item", () => ITEM),
    "GET /boms": () => pageOf(options.boms ?? []),
  });
  const { permissions = ALL } = options;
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
const product = async (n: number) =>
  within(await screen.findByRole("group", { name: `Product ${n}` }));

it("AC-INQ-01 a new inquiry", async () => {
  const { sent } = setUp("/inquiries/new");
  await press("Save inquiry");
  // customer, title and description
  await waitFor(() => expect(screen.getAllByText("Fill in this field.")).toHaveLength(3));
  await choose("Customer", "CU00001 Furniture World");
  await type("Title", "200 oak tables");
  await type("Description", "Oak table");
  await type("Quantities", "200");
  await press("Save inquiry");
  await waitFor(() => expect(sent).toHaveLength(1));
  // without the manager: the server takes the person who is signed in
  expect(sent[0]![1]).toEqual({
    customer_id: "world",
    title: "200 oak tables",
    status: "new",
    received_on: dayFromToday(),
    lines: [
      { id: null, requirement: "Oak table", item_id: null, unit_id: "pcs", quantities: ["200"] },
    ],
  });
});

it("begins with the customer of the address", async () => {
  setUp("/inquiries/new?customer=world");
  expect(await screen.findByText("CU00001 Furniture World")).toBeInTheDocument();
});

it("AC-INQ-03, 04 quantities in any order, each once", async () => {
  const { sent } = setUp("/inquiries/tables");
  for (const wrong of ["", "0", "1,500", "1 2 3 4 5 6", "x"]) {
    await type("Quantities", wrong);
    await press("Save inquiry");
    expect(await screen.findByText(/^Enter 1 to 5/)).toBeInTheDocument();
  }
  expect(sent).toEqual([]);
  await type("Quantities", "100, 100.0");
  await press("Save inquiry");
  expect(await screen.findByText(/is there twice/)).toBeInTheDocument();
  await type("Quantities", "500, 100.0 200");
  await press("Save inquiry");
  await waitFor(() => expect(sent).toHaveLength(1));
  const [line] = sent[0]![1]!.lines as Body[];
  expect(line).toMatchObject({ id: "line", quantities: ["100", "200", "500"] });
});

it("AC-INQ-05 a draft item from what the customer has described", async () => {
  const { sent } = setUp("/inquiries/tables");
  await press("New draft item");
  const dialog = within(await screen.findByRole("dialog"));
  expect(dialog.getByLabelText("Name")).toHaveValue("Oak table 120 × 60");
  await userEvent.click(dialog.getByRole("button", { name: "Make draft" }));
  await waitFor(() => expect(sent[0]?.[1]).toMatchObject({ state: "draft", unit_id: "pcs" }));
  const line = await product(1);
  expect(await line.findByRole("link", { name: "A00009 Oak table" })).toBeInTheDocument();
  expect(line.getByText("Draft")).toBeInTheDocument();
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  await press("Save inquiry");
  await waitFor(() => expect(sent).toHaveLength(2));
  expect(sent[1]![1]!.lines).toMatchObject([{ id: "line", item_id: "oak", unit_id: "kg" }]);
});

it("a draft that is not saved in the inquiry counts as a change", async () => {
  setUp("/inquiries/tables");
  await press("New draft item");
  await press("Make draft");
  await screen.findByRole("link", { name: "A00009 Oak table" });
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  await userEvent.click(screen.getByRole("link", { name: "Units" }));
  expect(await screen.findByRole("button", { name: "Discard changes" })).toBeInTheDocument();
});

it("an item without a BOM leads to a new one", async () => {
  const lines = [{ ...LINE, ...DRAFT }];
  setUp("/inquiries/tables", { inquiry: { lines } });
  const add = await screen.findByRole("link", { name: "New BOM" });
  expect(add).toHaveAttribute("href", expect.stringContaining("/boms/new?item=oak"));
});

it("AC-INQ-06 an item that is no draft any more, with its BOM", async () => {
  const boms = [{ id: "bom", code: "BOM00001", name: null }];
  const active = [{ ...LINE, ...DRAFT, item_state: "active" as const }];
  setUp("/inquiries/tables", { inquiry: { lines: active }, boms });
  const link = await screen.findByRole("link", { name: "BOM BOM00001" });
  expect(link).toHaveAttribute("href", expect.stringContaining("/boms/bom"));
  expect(screen.queryByText("Draft")).toBeNull();
});

it("AC-INQ-07 what is lost needs a reason", async () => {
  const { sent } = setUp("/inquiries/tables", { inquiry: { status: "quoted" } });
  await choose("Status", "Lost");
  await press("Save inquiry");
  expect(await screen.findByText("Fill in this field.")).toBeInTheDocument();
  await type("Why it was lost", "Price");
  await press("Save inquiry");
  await waitFor(() =>
    expect(sent).toEqual([["change", { status: "lost", lost_reason: "Price" }, '"1"']]),
  );
});

it("lines are added and removed", async () => {
  const { sent } = setUp("/inquiries/tables");
  expect(await screen.findByRole("group", { name: "Product 1" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Remove product 1" })).toBeNull();
  await press("Add a product");
  const second = await product(2);
  await userEvent.type(second.getByLabelText("Description"), "Bench");
  await userEvent.type(second.getByLabelText("Quantities"), "5");
  await press("Remove product 1");
  await press("Save inquiry");
  await waitFor(() => expect(sent).toHaveLength(1));
  const lines = sent[0]![1]!.lines;
  expect(lines).toEqual([
    { id: null, requirement: "Bench", item_id: null, unit_id: "pcs", quantities: ["5"] },
  ]);
});

it("somebody else has changed the lines meanwhile: both are shown", async () => {
  const { backend } = setUp("/inquiries/tables");
  await type("Quantities", "300");
  await choose("Item", "A00009 Oak table");
  const details = { actor: "member", name: "Bob", at: "2026-12-29T03:15:00Z" };
  backend.handlers["PATCH /inquiries/tables"] = () => refusal(409, "version_conflict", { details });
  const lines = [{ ...LINE, ...DRAFT, requirement: "Oak table" }];
  backend.handlers["GET /inquiries/tables"] = () => ({ ...TABLES, lines, version: 9 });
  await press("Save inquiry");
  const row = await screen.findByRole("row", { name: /What is wanted/ });
  expect(row).toHaveTextContent("Oak table (A00009): 100, 200 pcs");
  expect(row).toHaveTextContent("like last year (A00009): 300 kg");
});

it("a refusal of the server about the lines is shown", async () => {
  const { backend } = setUp("/inquiries/tables");
  backend.handlers["PATCH /inquiries/tables"] = () =>
    refusal(422, "unknown_unit", { fields: ["lines"] });
  await type("Quantities", "300");
  await press("Save inquiry");
  expect(
    await screen.findByText(/unit/i, { selector: ".ant-form-item-explain-error" }),
  ).toBeVisible();
});

it("AC-INQ-08 the list filters by customer", async () => {
  const id = "11111111-1111-4111-8111-111111111111";
  const { asked } = setUp(`/inquiries?customer=${id}`);
  await screen.findByRole("link", { name: "Oak tables" });
  expect(asked.at(-1)).toMatchObject({ customer_id: id });
  await choose("Customer", "CU00001 Furniture World");
  await waitFor(() => expect(asked.at(-1)).not.toHaveProperty("customer_id"));
});

it("AC-INQ-08 the list filters on the server; what is late is red", async () => {
  const { asked } = setUp("/inquiries?status=evaluating&sort=wanted_on");
  await screen.findByRole("link", { name: "Oak tables" });
  expect(asked.at(-1)).toMatchObject({ status: "evaluating", sort: "wanted_on" });
  expect(screen.getByText("2020-01-01")).toHaveClass("ant-typography-danger");
});

it("AC-INQ-11 an engineer changes, but neither creates nor deletes", async () => {
  const permissions = ["inquiries:read", "inquiries:update", "items:read"];
  setUp("/inquiries/tables", { permissions });
  expect(await screen.findByRole("button", { name: "Save inquiry" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Delete inquiry" })).toBeNull();
  expect(screen.queryByRole("button", { name: "New draft item" })).toBeNull();
  await userEvent.click(screen.getByRole("link", { name: "Inquiries" }));
  await screen.findByRole("link", { name: "Oak tables" });
  expect(screen.queryByRole("button", { name: "New inquiry" })).toBeNull();
});
