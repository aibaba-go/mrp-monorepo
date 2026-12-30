import { dayFromToday } from "@mrp/ui";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ALL, ANN, Backend, cleanUp, company, open, refusal, startFresh } from "../../test/app";
import type { Feedback } from "./fields";

beforeEach(startFresh);
afterEach(cleanUp);

const FEEDBACK: Omit<Feedback, "deleted"> = {
  ...{ id: "f", code: "FB00001", order_id: "o", order_code: "CO00001", customer_id: "c" },
  ...{ customer_code: "CU00001", customer_name: "Furniture World", kind: "quality" },
  ...{ text: "Two tables have scratches", status: "open", solution: null, result: null },
  ...{ reported_on: "2026-12-30", done_at: null, manager_id: null, manager_name: null },
  ...{ shipment_id: "s", shipment_code: "SH00001", shipment_line_id: "l", description: "Table" },
  ...{ item_id: "table", lot_id: "lot", lot_code: "L00004", unit_name: "pcs", quantity: "2" },
  ...{ replacement_id: null, replacement_code: null, manufacturing_order_id: null },
  ...{ manufacturing_order_code: null, bom_id: null, bom_code: null, version: 1 },
};
const COMPARED = {
  ...{ due_on: "2026-12-28", ready_on: "2026-12-30", shipped_on: "2026-12-31" },
  ...{ delivered_on: null, days_late: 2 },
  has_quotation: true,
  costs: {
    ...{ quoted: "295", actual: "325", more: "30", is_complete: true },
    ...{ quoted_margin: "41", actual_margin: "35" },
  },
};
const LINE = {
  ...{ id: "line-1", description: "Table", item_id: "table", item_code: "A00001" },
  ...{ item_name: "Table", item_state: "active", item_source: "made", unit_id: "pcs" },
  ...{ unit_name: "pcs", quantity: "10", discount: "0", deliver_on: null, price: "50" },
  ...{ amount: "500", bom_id: null, bom_code: null, bom_revision: null, bom_is_current: true },
  ...{ goods: "shipped", shipped: "10", booked: "0", unbooked: "0", missing: "0", bookings: [] },
};
const ORDER = {
  ...{ id: "o", code: "CO00001", customer_id: "c", customer_code: "CU00001", version: 4 },
  ...{ customer_name: "Furniture World", customer_reference: null, quotation_id: null },
  ...{ quotation_code: null, quotation_number: null, status: "shipped", is_overdue: false },
  ...{ confirmed_at: null, closed_at: null, manager_id: null, manager_name: null },
  ...{ contact_name: null, currency: "THB", language: "th", tax_rate: "7", discount: "0" },
  ...{ deliver_on: "2026-12-28", delivery_terms: null, shipping_address: null, notes: null },
  ...{ payment_days: 30, payment_from: "invoice_date", internal_notes: null, lines: [LINE] },
  ...{ totals: null, deleted: false },
};
const SHIPMENT = {
  ...{ id: "s", code: "SH00001", order_id: "o", order_code: "CO00001", status: "delivered" },
  ...{ customer_id: "c", customer_code: "CU00001", customer_name: "Furniture World" },
  ...{ ship_on: null, shipped_at: "2026-12-30T03:00:00Z", delivered_on: "2026-12-30" },
  ...{ tracking_no: null, address: null, notes: null, received_by: "Mali", version: 3 },
  delivery_note: "One box is wet",
  lines: [
    {
      ...{ id: "l", order_line_id: "line-1", description: "Table", item_id: "table" },
      ...{ item_code: "A00001", unit_name: "pcs", lot_id: "lot", lot_code: "L00004" },
      ...{ location_code: "MAIN", is_there: true, quantity: "10" },
    },
  ],
};
const pageOf = (items: unknown[]) => ({
  ...{ items, page: 1, page_size: 50, total: items.length, more: false },
});
type Body = Record<string, unknown>;

function setUp(
  path: string,
  options: { permissions?: string[]; one?: Partial<Feedback>; order?: object } = {},
) {
  let one = { ...FEEDBACK, ...options.one };
  let order = { ...ORDER, ...options.order };
  const sent: [string, Body | undefined, string | null][] = [];
  const asked: Record<string, string>[] = [];
  type Sent = { body: Body; headers: Headers };
  const note =
    (name: string, change: Partial<Feedback> = {}) =>
    ({ body, headers }: Sent) => {
      sent.push([name, body, headers.get("If-Match")]);
      one = { ...one, ...change, version: one.version + 1 };
      return one;
    };
  const end =
    (name: string, change: object) =>
    ({ headers }: Sent) => {
      sent.push([name, undefined, headers.get("If-Match")]);
      order = { ...order, ...change, version: order.version + 1 };
      return { closed_at: order.closed_at, version: order.version };
    };
  const backend = new Backend({
    "GET /feedback": ({ query }) => {
      asked.push(Object.fromEntries(query));
      return pageOf(query.get("replacement_id") === "o" ? [] : [one]);
    },
    "POST /feedback": note("create"),
    "GET /feedback/f": () => one,
    "GET /feedback/f/source": () => ({
      made: {
        ...{ order_id: "mo", code: "MO00001", bom_id: "bom", bom_code: "BO00001" },
        bom_revision: 2,
      },
      bought: null,
      others: [{ order_id: "o2", code: "CO00002", customer_name: "Chair House" }],
    }),
    "PATCH /feedback/f": note("change"),
    "DELETE /feedback/f": note("delete"),
    "POST /feedback/f/start": note("start", { status: "in_progress" }),
    "POST /feedback/f/reopen": note("reopen", { status: "in_progress", done_at: null }),
    "POST /feedback/f/finish": note("finish", {
      ...{ status: "done", solution: "replacement", result: "Sent two new ones" },
      done_at: "2026-12-31T03:00:00Z",
    }),
    "POST /feedback/f/replacement": note("replace", {
      ...{ status: "in_progress", replacement_id: "o3", replacement_code: "CO00003" },
    }),
    "GET /customer-orders/o": () => order,
    "GET /customer-orders/o/comparison": () => COMPARED,
    "POST /customer-orders/o/close": end("close", {
      ...{ status: "closed", closed_at: "2026-12-31T03:00:00Z" },
    }),
    "POST /customer-orders/o/open-again": end("open", { status: "shipped", closed_at: null }),
    "GET /shipments": () => pageOf([SHIPMENT]),
    "GET /shipments/s": () => SHIPMENT,
    "GET /customer-managers": () => [{ id: "m-ann", name: "Ann", active: true }],
    "GET /units": () => [],
  });
  const { permissions = ALL } = options;
  backend.me = { ...ANN, companies: [company("a", "Company A", permissions, "manager")] };
  open(`/c/a${path}`);
  return { asked, backend, sent };
}

const press = async (name: string) => userEvent.click(await screen.findByRole("button", { name }));
const dialog = async () => within(await screen.findByRole("dialog"));
const region = async (name: string) => within(await screen.findByRole("region", { name }));

async function pick(field: HTMLElement, text: RegExp) {
  await userEvent.click(field);
  const found = await screen.findAllByText(text);
  await userEvent.click(found.at(-1)!);
}

it("lists feedback, with filters", async () => {
  const { asked } = setUp("/feedback?status=open&kind=quality&manager=nobody");
  const row = await screen.findByRole("row", { name: /FB00001/ });
  expect(row).toHaveTextContent(/Furniture World.*CO00001.*Quality.*scratches.*Open/);
  expect(asked[0]).toEqual({ page: "1", status: "open", kind: "quality" });
});

it("AC-FBK-01 begins at a shipment, with what the customer has said there", async () => {
  const { sent } = setUp("/shipments/s");
  await press("New feedback");
  const inside = await dialog();
  expect(inside.getByLabelText("What the customer says")).toHaveValue("One box is wet");
  await pick(inside.getByLabelText("Goods"), /^Table \(L00004\): 10 pcs$/);
  expect(await inside.findByText("At most 10 pcs")).toBeInTheDocument();
  const quantity = inside.getByLabelText("Quantity concerned");
  await userEvent.type(quantity, "0");
  await userEvent.click(inside.getByRole("button", { name: "Save feedback" }));
  expect(await inside.findByText("Enter a number above 0.")).toBeInTheDocument();
  await userEvent.clear(quantity);
  await userEvent.type(quantity, "2");
  await userEvent.click(inside.getByRole("button", { name: "Save feedback" }));
  expect(
    await screen.findByRole("heading", { name: "FB00001 Furniture World" }),
  ).toBeInTheDocument();
  expect(sent[0]![1]).toEqual({
    ...{ order_id: "o", kind: "quality", text: "One box is wet", manager_id: null },
    ...{ reported_on: dayFromToday(), shipment_id: "s", shipment_line_id: "l", quantity: "2" },
  });
});

it("AC-FBK-02 shows where the goods came from, and who else has them", async () => {
  setUp("/feedback/f");
  const goods = await region("Goods");
  expect(goods.getByRole("link", { name: "L00004" })).toBeInTheDocument();
  expect(await goods.findByRole("link", { name: "MO00001" })).toBeInTheDocument();
  expect(goods.getByText(/, Version 2/)).toBeInTheDocument();
  expect(goods.getByText(/Chair House/)).toBeInTheDocument();
});

it("AC-FBK-03 AC-FBK-04 is replaced, and done once the result is told", async () => {
  const { sent } = setUp("/feedback/f");
  await press("Make replacement order");
  expect(await screen.findByRole("link", { name: "CO00003" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Make replacement order" })).toBeNull();
  await press("Mark as done");
  const inside = await dialog();
  // what was linked is proposed
  expect(inside.getByText("Replacement sent")).toBeInTheDocument();
  await userEvent.click(inside.getByRole("button", { name: "Mark as done" }));
  expect(await inside.findByText("Fill in this field.")).toBeInTheDocument();
  await userEvent.type(inside.getByLabelText("Result"), "Sent two new ones");
  await userEvent.click(inside.getByRole("button", { name: "Mark as done" }));
  expect(await screen.findByText("Sent two new ones")).toBeInTheDocument();
  expect(screen.getByLabelText("What the customer says")).toBeDisabled();
  await press("Open again");
  await waitFor(() => expect(sent).toHaveLength(3));
  expect(sent[1]).toEqual([
    "finish",
    { solution: "replacement", result: "Sent two new ones" },
    '"2"',
  ]);
  expect(sent[2]).toEqual(["reopen", undefined, '"3"']);
});

it("changes what was typed, and deletes it for good", async () => {
  const { sent } = setUp("/feedback/f");
  const text = await screen.findByLabelText("What the customer says");
  await userEvent.clear(text);
  await userEvent.type(text, "Three tables");
  await press("Save feedback");
  await waitFor(() => expect(sent[0]).toEqual(["change", { text: "Three tables" }, '"1"']));
  await press("Delete");
  await userEvent.click((await dialog()).getByRole("button", { name: "Delete" }));
  expect(await screen.findByRole("heading", { name: "Customer feedback" })).toBeInTheDocument();
  expect(sent[1]).toEqual(["delete", undefined, '"2"']);
});

it("AC-FBK-05 closes an order, or says what is missing", async () => {
  const { backend, sent } = setUp("/customer-orders/o");
  const close = backend.handlers["POST /customer-orders/o/close"]!;
  backend.handlers["POST /customer-orders/o/close"] = () =>
    refusal(409, "cannot_close", { details: { names: "SH00001, FB00001" } });
  await press("Close order");
  const inside = await dialog();
  await userEvent.click(inside.getByRole("button", { name: "Close order" }));
  expect(await inside.findByText(/not dealt with: SH00001, FB00001/)).toBeInTheDocument();
  backend.handlers["POST /customer-orders/o/close"] = close;
  await userEvent.click(inside.getByRole("button", { name: "Close order" }));
  expect(await screen.findByText("Closed", { exact: true })).toBeInTheDocument();
  await press("Open again");
  expect(await screen.findByRole("button", { name: "Close order" })).toBeInTheDocument();
  expect(sent).toEqual([
    ["close", undefined, '"4"'],
    ["open", undefined, '"5"'],
  ]);
});

it("AC-FBK-06 compares the order with the quotation", async () => {
  setUp("/customer-orders/o");
  const compared = await region("Compared with the plan");
  expect(await compared.findByText("2026-12-30 (2 days late)")).toBeInTheDocument();
  expect(compared.getByText("Last shipment").nextSibling).toHaveTextContent("2026-12-31");
  const costs = compared.getByRole("row", { name: /Costs/ });
  expect(costs).toHaveTextContent("Costs295.00325.00+30.00");
  expect(compared.getByRole("row", { name: /Margin/ })).toHaveTextContent("Margin41.0 %35.0 %");
  expect(await (await region("Customer feedback")).findByText("FB00001")).toBeInTheDocument();
});

it("AC-FBK-03 a replacement order leads to its feedback", async () => {
  const { backend } = setUp("/customer-orders/o", { order: { status: "draft" } });
  backend.handlers["GET /feedback"] = ({ query }) =>
    pageOf(query.get("replacement_id") === "o" ? [FEEDBACK] : []);
  expect(await screen.findByText(/Replacement for feedback/)).toHaveTextContent("FB00001");
});

it("each replacement is a new one, also of the same feedback", async () => {
  const { backend } = setUp("/feedback/f");
  const keys: (string | null)[] = [];
  let version = 1;
  backend.handlers["POST /feedback/f/replacement"] = ({ headers }) => {
    keys.push(headers.get("Idempotency-Key"));
    version += 1; // somebody has taken the link away meanwhile
    return { ...FEEDBACK, version };
  };
  await press("Make replacement order");
  await waitFor(() => expect(keys).toHaveLength(1));
  await press("Make replacement order");
  await waitFor(() => expect(keys).toHaveLength(2));
  expect(keys[0]).not.toBe(keys[1]);
});

it("AC-FBK-07 shows no costs to those who may not see them", async () => {
  const { backend } = setUp("/customer-orders/o", {
    permissions: ALL.filter((one) => !one.startsWith("costs:")),
  });
  backend.handlers["GET /customer-orders/o/comparison"] = () => ({ ...COMPARED, costs: null });
  const compared = await region("Compared with the plan");
  expect(await compared.findByText(/2 days late/)).toBeInTheDocument();
  expect(compared.queryByRole("table")).toBeNull();
});
