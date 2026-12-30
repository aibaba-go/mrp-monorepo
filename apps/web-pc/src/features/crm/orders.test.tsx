import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import {
  ALL,
  ANN,
  Backend,
  cleanUp,
  company,
  open,
  pdfNamed,
  refusal,
  savedFiles,
  startFresh,
} from "../../test/app";
import type { Order, OrderInList, OrderLine } from "./orderFields";

beforeEach(startFresh);
afterEach(cleanUp);

const LINE: OrderLine = {
  ...{ id: "line-1", description: "Table", item_id: "table", item_code: "A00001" },
  ...{ item_name: "Table", item_state: "active", item_source: "made", unit_id: "pcs" },
  ...{ unit_name: "pcs", quantity: "5", discount: "0", deliver_on: null, price: "70" },
  ...{ amount: "350", bom_id: null, bom_code: null, bom_revision: null, bom_is_current: true },
  ...{ goods: "not_booked", shipped: "0", booked: "0", unbooked: "5", missing: "0" },
  bookings: [],
};
const MOULD: OrderLine = {
  ...LINE,
  ...{ id: "line-2", description: "Mould", item_id: null, item_code: null, item_name: null },
  ...{ item_state: null, item_source: null, quantity: "1", price: "500", amount: "500" },
  goods: null,
};
const KEPT = {
  ...{ goods: "missing" as const, booked: "3", unbooked: "2", missing: "2" },
  bookings: [
    {
      id: "b",
      lot_id: "lot",
      lot_code: "L00001",
      location_code: "MAIN",
      quantity: "3",
      expected_on: null,
    },
  ],
};
const ORDER: Order = {
  ...{ id: "o", code: "CO00001", customer_id: "world", customer_code: "CU00001" },
  ...{ customer_name: "Furniture World", customer_reference: null, quotation_id: "q" },
  ...{ quotation_code: "QT00001", quotation_number: 1, status: "draft", is_overdue: false },
  ...{ confirmed_at: null, closed_at: null },
  ...{ manager_id: "m-ann", manager_name: "Ann", contact_name: null },
  ...{ currency: "THB", language: "th", tax_rate: "7", discount: "0", deliver_on: "2099-01-28" },
  ...{ delivery_terms: null, shipping_address: "1 Road", payment_days: 30 },
  ...{ payment_from: "invoice_date", notes: null, internal_notes: null, lines: [LINE, MOULD] },
  totals: { lines_total: "850", discount: "0", net: "850", tax: "59.5", gross: "909.5" },
  ...{ deleted: false, version: 1 },
};
const WITH_BOM = { bom_id: "bom", bom_code: "BO00001", bom_revision: 1, bom_is_current: false };
const pageOf = (items: unknown[]) => ({
  ...{ items, page: 1, page_size: 50, total: items.length, more: false },
});
type Body = Record<string, unknown>;

function setUp(
  path: string,
  options: { permissions?: string[]; order?: Partial<Order>; listed?: Partial<OrderInList>[] } = {},
) {
  let order: Order = { ...ORDER, ...options.order };
  const sent: [string, Body | undefined, string | null][] = [];
  const asked: Record<string, string>[] = [];
  const calculated: Body[] = [];
  const note =
    (name: string, change: Partial<Order> = {}) =>
    ({ body, headers }: { body: Body; headers: Headers }) => {
      sent.push([name, body, headers.get("If-Match")]);
      order = { ...order, ...change, version: order.version + 1 };
      return order;
    };
  const quotation = {
    ...{ id: "q", code: "QT00001", title: "Tables", status: "accepted", number: 1 },
    ...{ customer_id: "world", customer_code: "CU00001", customer_name: "Furniture World" },
    ...{ inquiry_id: null, inquiry_code: null, manager_id: null, manager_name: null },
    ...{ deleted: false, version: 3, is_expired: false, currency: "THB", language: "th" },
    ...{ tax_rate: "7", discount: "0", valid_until: null, payment_days: null },
    ...{ payment_from: "invoice_date", contact_name: null, delivery: null, notes: null },
    ...{ reject_reason: null, sent_at: "2026-12-29T03:15:00Z", lines: [], totals: null },
    versions: [{ number: 1, status: "accepted", sent_at: null, reject_reason: null }],
  };
  const backend = new Backend({
    "GET /customer-orders": ({ query }) => {
      asked.push(Object.fromEntries(query));
      const row = { ...order, gross: "909.5", stocked_lines: 2, booked_lines: 2, ready_lines: 1 };
      return pageOf((options.listed ?? [{}]).map((one) => ({ ...row, ...one })));
    },
    "GET /customer-orders/o": () => order,
    "POST /customer-orders": note("create"),
    "PATCH /customer-orders/o": note("change"),
    "POST /customer-orders/calculate": ({ body }: { body: { lines: Body[] } }) => {
      calculated.push(body);
      return { amounts: body.lines.map(() => "123.45"), totals: ORDER.totals };
    },
    "POST /customer-orders/o/confirm": note("confirm", {
      status: "confirmed",
      lines: [{ ...LINE, ...WITH_BOM }, MOULD],
    }),
    "POST /customer-orders/o/reopen": note("reopen", { status: "draft" }),
    "POST /customer-orders/o/cancel": note("cancel", { status: "canceled" }),
    "POST /customer-orders/o/book": note("book", {
      lines: [{ ...LINE, ...KEPT }, MOULD],
    }),
    "POST /customer-orders/o/bookings": note("choose", {
      status: "ready",
      lines: [
        { ...LINE, ...KEPT, goods: "ready", booked: "5", unbooked: "0", missing: "0" },
        MOULD,
      ],
    }),
    "POST /customer-orders/o/release": note("release", { status: "confirmed", lines: [LINE] }),
    "GET /shipments": () => pageOf([]),
    "GET /feedback": () => pageOf([]),
    "GET /customer-orders/o/comparison": () => ({
      ...{
        due_on: null,
        ready_on: null,
        shipped_on: "2026-12-30",
        delivered_on: null,
        days_late: null,
      },
      ...{ has_quotation: false, costs: null },
    }),
    "GET /lots": ({ query }) => {
      asked.push(Object.fromEntries(query));
      return pageOf(
        [
          ["lot-2", "L00002", "1.5"],
          ["lot-3", "L00003", "80"],
        ].map(([id, code, free]) => ({
          ...{ id, code, free, location_code: "MAIN", received_at: "2026-12-20T02:00:00Z" },
        })),
      );
    },
    "POST /customer-orders/o/restore": note("restore", { deleted: false }),
    "POST /customer-orders/o/current-boms": note("boms", {
      lines: [{ ...LINE, ...WITH_BOM, bom_revision: 2, bom_is_current: true }],
    }),
    "GET /quotations/q": () => quotation,
    "GET /customers": () => pageOf([{ id: "world", code: "CU00001", name: "Furniture World" }]),
    "GET /customers/world": () => ({ id: "world", contacts: [{ name: "Mali" }] }),
    "GET /customer-managers": () => [{ id: "m-ann", name: "Ann", active: true }],
    "GET /units": () => [
      { id: "kg", name: "kg", conversions: [], version: 1 },
      { id: "pcs", name: "pcs", conversions: [], version: 1 },
    ],
    "GET /items": ({ query }) => {
      asked.push(Object.fromEntries(query));
      const stool = { id: "stool", code: "A00002", name: "Stool", unit_id: "kg", source: "made" };
      const bench = { ...stool, id: "bench", code: "A00003", name: "Bench", selling_price: "90" };
      return pageOf([{ ...stool, state: "active", selling_price: "40" }, bench]);
    },
    "GET /boms": () => pageOf([]),
  });
  const { permissions = ALL } = options;
  backend.me = { ...ANN, companies: [company("a", "Company A", permissions, "manager")] };
  open(`/c/a${path}`);
  return { asked, backend, calculated, sent };
}

const press = async (name: string) => userEvent.click(await screen.findByRole("button", { name }));
const dialog = async () => within(await screen.findByRole("dialog"));
const type = async (input: HTMLElement, text: string) => {
  await userEvent.clear(input);
  if (text) await userEvent.type(input, text);
};
const line = async (n: number) =>
  within(await screen.findByRole("group", { name: `Product ${n}` }));

it("AC-SAL-18 shows the sums of what is being typed, from the server", async () => {
  const { calculated } = setUp("/customer-orders/o");
  await type((await line(1)).getByLabelText("Quantity"), "6");
  await waitFor(() =>
    expect(calculated.at(-1)).toEqual({
      ...{ currency: "THB", discount: "0", tax_rate: "7" },
      lines: [
        { quantity: "6", price: "70", discount: "0" },
        { quantity: "1", price: "500", discount: "0" },
      ],
    }),
  );
  expect(await screen.findByText("909.50 THB")).toBeInTheDocument();
  expect((await screen.findAllByText("123.45 THB")).length).toBe(2);
});

it("AC-SAL-17 only what was changed is sent, with the lines that stay the same", async () => {
  const { sent } = setUp("/customer-orders/o");
  await type(await screen.findByLabelText("Purchase order of the customer"), "PO-55");
  await userEvent.click((await line(2)).getByRole("button", { name: "Remove product 2" }));
  await press("Save order");
  await waitFor(() => expect(sent).toHaveLength(1));
  const [name, body, version] = sent[0]!;
  expect([name, version]).toEqual(["change", '"1"']);
  expect(body).toEqual({
    customer_reference: "PO-55",
    lines: [
      {
        ...{ id: "line-1", description: "Table", item_id: "table", unit_id: "pcs" },
        ...{ quantity: "5", price: "70", discount: "0", deliver_on: null },
      },
    ],
  });
});

it("an item brings its unit, name and price, but not over a typed one", async () => {
  const { asked, sent } = setUp("/customer-orders/o", { order: { lines: [] } });
  await press("Add a product");
  const one = await line(1);
  const choose = async (option: string) => {
    await userEvent.click(one.getByRole("combobox", { name: "Item" }));
    await userEvent.click(await screen.findByTitle(option));
  };
  await choose("A00002 Stool");
  expect(asked.at(-1)).toMatchObject({ is_sellable: "true" });
  expect(one.getByLabelText("Price")).toHaveValue("40");
  expect(one.getByLabelText("Description")).toHaveValue("Stool");
  await choose("A00003 Bench");
  expect(one.getByLabelText("Price")).toHaveValue("90");
  expect(one.getByLabelText("Description")).toHaveValue("Bench");
  // the price of the item is in THB
  await userEvent.click(screen.getByRole("combobox", { name: "Currency" }));
  await userEvent.click(await screen.findByTitle("USD"));
  await waitFor(() => expect(one.getByLabelText("Price")).toHaveValue(""));
  await type(one.getByLabelText("Price"), "33");
  await choose("A00002 Stool");
  expect(one.getByLabelText("Price")).toHaveValue("33");
  await type(one.getByLabelText("Quantity"), "2");
  await press("Save order");
  await waitFor(() => expect(sent).toHaveLength(1));
  expect((sent[0]![1]!.lines as Body[])[0]).toMatchObject({
    ...{ id: null, item_id: "stool", unit_id: "kg", price: "33", quantity: "2" },
  });
});

it("AC-SAL-22 AC-SAL-35 AC-SAL-25 confirmed, with the BOMs of then or of now, and canceled", async () => {
  const { sent } = setUp("/customer-orders/o");
  await press("Confirm order");
  expect((await dialog()).getByText(/No item is chosen for: Mould/)).toBeInTheDocument();
  await userEvent.click((await dialog()).getByRole("button", { name: "Confirm order" }));
  expect(await screen.findByRole("link", { name: "BOM BO00001, version 1" })).toBeInTheDocument();
  expect(screen.getByText("The BOM has changed since")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Delete order" })).toBeNull();
  await press("Use current BOMs");
  await userEvent.click((await dialog()).getByRole("button", { name: "Use current BOMs" }));
  expect(await screen.findByRole("link", { name: "BOM BO00001, version 2" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Use current BOMs" })).toBeNull();
  await press("Cancel order");
  await userEvent.click((await dialog()).getByRole("button", { name: "Cancel order" }));
  expect(await screen.findByText("Canceled")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Save order" })).toBeNull();
  expect(sent.map(([name]) => name)).toEqual(["confirm", "boms", "cancel"]);
});

it("AC-SAL-02 AC-SAL-03 goods are booked, and what is typed meanwhile stays", async () => {
  const { asked, sent } = setUp("/customer-orders/o", { order: { status: "confirmed" } });
  await type(await screen.findByLabelText("Purchase order of the customer"), "PO-55");
  const goods = within(await screen.findByRole("region", { name: "Goods" }));
  expect(goods.queryByRole("row", { name: /Mould/ })).toBeNull();
  await press("Book goods");
  const row = await goods.findByRole("row", { name: /L00001/ });
  expect(row).toHaveTextContent("5 pcs3 from L00001 (MAIN)×2Missing");
  expect(screen.getByLabelText("Purchase order of the customer")).toHaveValue("PO-55");
  await press("Choose lot: Table");
  const form = await dialog();
  await userEvent.click(await form.findByRole("combobox", { name: "Lot" }));
  expect(asked.at(-1)).toMatchObject({ item_id: "table", state: "bookable" });
  await userEvent.click(await screen.findByTitle(/^L00002/));
  expect(form.getByLabelText("Quantity")).toHaveValue("1.5");
  await userEvent.click(form.getByRole("combobox", { name: "Lot" }));
  await userEvent.click(await screen.findByTitle(/^L00003/));
  expect(form.getByLabelText("Quantity")).toHaveValue("2");
  await userEvent.click(form.getByRole("button", { name: "Book" }));
  expect(await screen.findByText("Ready to ship")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Book goods" })).toBeNull();
  await press("Release this: L00001");
  await waitFor(() => expect(sent).toHaveLength(3));
  expect(sent.map(([name, body]) => [name, body])).toEqual([
    ["book", { line_id: null }],
    ["choose", { line_id: "line-1", lot_id: "lot-3", quantity: "2" }],
    ["release", { booking_id: "b" }],
  ]);
});

const READ = ["customer_orders:read", "stock:read"];
const WAITING = { status: "confirmed" as const, lines: [{ ...LINE, ...KEPT }] };

it("AC-INV-45 the warehouse books without seeing prices", async () => {
  setUp("/customer-orders/o", { permissions: [...READ, "stock:update"], order: WAITING });
  expect(await screen.findByRole("button", { name: "Book goods" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Release: Table" })).toBeInTheDocument();
});

it("AC-PUR-20 shows when the goods come, and whether that is in time", async () => {
  const later = { ...KEPT.bookings[0]!, expected_on: "2027-01-05" };
  const line = { ...LINE, ...KEPT, goods: "delayed" as const, missing: "0", bookings: [later] };
  setUp("/customer-orders/o", { order: { status: "preparing", lines: [line] } });
  const row = await screen.findByRole("row", { name: /L00001/ });
  expect(row).toHaveTextContent("expected on 2027-01-05");
  expect(row).toHaveTextContent("Delayed");
  expect(screen.getByText("Preparing")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Book goods" })).toBeNull();
});

it("AC-INV-45 who only looks cannot book", async () => {
  setUp("/customer-orders/o", { permissions: READ, order: WAITING });
  expect(await screen.findByRole("region", { name: "Goods" })).toHaveTextContent("Missing");
  expect(screen.queryByRole("button", { name: /Book|Release/ })).toBeNull();
});

it("AC-SAL-24 says which items are drafts", async () => {
  const { backend } = setUp("/customer-orders/o");
  backend.handlers["POST /customer-orders/o/confirm"] = () =>
    refusal(409, "items_are_drafts", { details: { names: "A00009 Idea" } });
  await press("Confirm order");
  await userEvent.click((await dialog()).getByRole("button", { name: "Confirm order" }));
  expect(await screen.findByText(/still drafts: A00009 Idea/)).toBeInTheDocument();
});

it("what is not saved is not confirmed", async () => {
  setUp("/customer-orders/o");
  await type(await screen.findByLabelText("Purchase order of the customer"), "PO-55");
  for (const name of ["Confirm order", "Copy"])
    expect(screen.getByRole("button", { name })).toBeDisabled();
});

it("AC-SAL-31 a deleted order is restored", async () => {
  const { sent } = setUp("/customer-orders/o", { order: { deleted: true, lines: [] } });
  expect(await screen.findByText("Nothing is ordered yet")).toBeInTheDocument();
  expect(screen.queryByText(/You cannot see prices/)).toBeNull();
  await press("Restore");
  expect(await screen.findByRole("button", { name: "Delete order" })).toBeInTheDocument();
  expect(sent.map(([name]) => name)).toEqual(["restore"]);
});

it("AC-SAL-29 a copy", async () => {
  const { sent } = setUp("/customer-orders/o", { order: { status: "canceled" } });
  await press("Copy");
  await waitFor(() => expect(sent).toEqual([["create", { copy_of_id: "o" }, null]]));
});

it("AC-SAL-19 an order from a quotation; a second one only after a question", async () => {
  const { asked, sent } = setUp("/quotations/q");
  await press("Make an order");
  expect((await dialog()).getByText(/an order already: CO00001/)).toBeInTheDocument();
  expect(asked[0]).toMatchObject({ quotation_id: "q" });
  await userEvent.click((await dialog()).getByRole("button", { name: "Make another order" }));
  expect(
    await screen.findByRole("heading", { name: "CO00001 Furniture World" }),
  ).toBeInTheDocument();
  expect(sent[0]!.slice(0, 2)).toEqual(["create", { quotation_id: "q" }]);
});

it("AC-SAL-19 the first order from a quotation begins at once", async () => {
  const { sent } = setUp("/quotations/q", { listed: [] });
  await press("Make an order");
  await waitFor(() => expect(sent[0]?.[1]).toEqual({ quotation_id: "q" }));
});

it("AC-SAL-28 the list marks what is overdue", async () => {
  const listed = [{ is_overdue: true }, { id: "p", code: "CO00002", status: "confirmed" as const }];
  const { asked } = setUp("/customer-orders?status=confirmed&sort=price", { listed });
  const row = await screen.findByRole("row", { name: /CO00001/ });
  expect(row).toHaveTextContent("Overdue");
  expect(row).toHaveTextContent("909.50 THB");
  expect(row).toHaveTextContent("1 of 2 ready");
  expect(screen.getByRole("row", { name: /CO00002/ })).not.toHaveTextContent("Overdue");
  expect(asked[0]).toEqual({ page: "1", status: "confirmed" });
});

it("a new order for a customer", async () => {
  const { sent } = setUp("/customer-orders");
  await press("New order");
  await userEvent.click((await dialog()).getByRole("combobox", { name: "Customer" }));
  await userEvent.click(await screen.findByTitle("CU00001 Furniture World"));
  await press("Begin order");
  await waitFor(() => expect(sent[0]?.[1]).toEqual({ customer_id: "world" }));
});

it("AC-SAL-32 without prices there is only something to read", async () => {
  const hidden = { ...LINE };
  delete hidden.price;
  delete hidden.amount;
  setUp("/customer-orders/o", {
    permissions: ALL.filter((one) => !one.startsWith("prices:")),
    order: { lines: [hidden], totals: undefined },
  });
  expect(await screen.findByRole("cell", { name: "5 pcs" })).toBeInTheDocument();
  expect(screen.getByText(/You cannot see prices/)).toBeInTheDocument();
  for (const name of ["Save order", "Confirm order", "Copy", "Delete order"])
    expect(screen.queryByRole("button", { name })).toBeNull();
});

it("AC-DOC-17 saves the confirmation", async () => {
  const saved = savedFiles();
  const { backend } = setUp("/customer-orders/o", { order: { status: "confirmed" } });
  backend.handlers["GET /customer-orders/o/document"] = () => pdfNamed("CO00001.pdf");
  await userEvent.click(await screen.findByRole("button", { name: "PDF" }));
  await waitFor(() => expect(saved).toEqual(["CO00001.pdf"]));
});

it("AC-DOC-19 there is no paper without the prices", async () => {
  setUp("/customer-orders/o", { permissions: ["customer_orders:read"] });
  expect(await screen.findByRole("heading", { name: /CO00001/ })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "PDF" })).toBeNull();
});

it("AC-SHP-10 shows what was shipped, and leads to the next shipment", async () => {
  const line = { ...LINE, shipped: "2", booked: "3", unbooked: "0", goods: "ready" as const };
  setUp("/customer-orders/o", { order: { status: "ready", lines: [line] } });
  const goods = within(await screen.findByRole("region", { name: "Goods" }));
  expect(goods.getByRole("columnheader", { name: "Shipped" })).toBeInTheDocument();
  expect(await screen.findByRole("button", { name: "New shipment" })).toBeEnabled();
});

it("AC-SHP-02 an order of which everything has left cannot be changed", async () => {
  setUp("/customer-orders/o", { order: { status: "shipped" } });
  expect(await screen.findByRole("region", { name: "Shipments" })).toBeInTheDocument();
  for (const name of ["Save order", "Cancel order", "Back to draft", "New shipment"])
    expect(screen.queryByRole("button", { name })).toBeNull();
});
