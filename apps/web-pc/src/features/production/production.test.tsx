import { dayFromToday } from "@mrp/ui";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ALL, ANN, Backend, cleanUp, company, open, startFresh } from "../../test/app";
import type { PlannedOrder, Production, ProductionPart } from "./fields";

beforeEach(startFresh);
afterEach(cleanUp);

const TOP: ProductionPart = {
  ...{ id: "part-top", item_id: "top", item_code: "A00001", item_name: "Top", unit_name: "pcs" },
  ...{ is_stocked: true, quantity: "10", used: "0", booked: "0", there: "0", missing: "10" },
  ...{ booked_lots: [], used_lots: [], cost: "50" },
};
const LEG: ProductionPart = {
  ...TOP,
  ...{ id: "part-leg", item_id: "leg", item_code: "A00002", item_name: "Leg", quantity: "40" },
  ...{ booked: "40", there: "40", missing: "0", cost: "80" },
  booked_lots: [{ lot_id: "lot", lot_code: "L00001", quantity: "40", expected_on: null }],
};
const WORK = { id: "op", work_center_name: "Assembling", description: "Assemble", minutes: "100" };
const ORDER: Omit<Production, "deleted"> = {
  ...{ id: "o", code: "MO00001", item_id: "table", item_code: "A00004", item_name: "Table" },
  ...{ unit_name: "pcs", quantity: "10", made_quantity: null, status: "new" },
  ...{ parts_state: "missing", is_overdue: false, starts_on: null, due_on: "2099-01-05" },
  ...{ manager_id: "m", manager_name: "Ann", notes: null, bom_id: "bom", bom_code: "BO00001" },
  ...{ bom_revision: 2, lot_id: "made", lot_code: "L00009", started_at: null, finished_at: null },
  parts: [TOP, LEG],
  operations: [{ ...WORK, cost: "150" }],
  parent: null,
  children: [{ id: "child", code: "MO00002" }],
  costs: { materials: "130", operations: "150", total: "280", per_piece: "28" },
  version: 1,
};
const PLAN: PlannedOrder = {
  ...{ item_id: "table", item_code: "A00004", item_name: "Table", quantity: "10", bom_id: "bom" },
  ...{ minutes: "100", cost: "295", per_piece: "29.5", cost_is_complete: true },
  parts: [
    {
      ...{ item_id: "top", item_code: "A00001", item_name: "Top", unit_name: "pcs" },
      ...{ is_stocked: true, quantity: "10", free: "4", missing: "6", can_be_made: true },
      unit_cost: "5",
    },
  ],
};
const pageOf = (items: unknown[]) => ({
  ...{ items, page: 1, page_size: 50, total: items.length, more: false },
});
type Body = Record<string, unknown>;

function setUp(
  path: string,
  options: { permissions?: string[]; order?: Partial<Production> } = {},
) {
  let order = { ...ORDER, ...options.order };
  const sent: [string, Body | undefined, string | null][] = [];
  const planned: Body[] = [];
  const note =
    (name: string, change: Partial<Production> = {}) =>
    ({ body, headers }: { body: Body; headers: Headers }) => {
      sent.push([name, body, headers.get("If-Match")]);
      order = { ...order, ...change, version: order.version + 1 };
      return order;
    };
  const items = [
    { id: "table", code: "A00004", name: "Table", unit_name: "pcs" },
    { id: "varnish", code: "A00005", name: "Varnish", unit_name: "l" },
  ];
  const lot = {
    ...{ id: "l7", code: "L00007", free: "4", location_code: "MAIN", expected_on: null },
    received_at: "2026-12-20T02:00:00Z",
  };
  const backend = new Backend({
    "GET /manufacturing-orders": () => pageOf([order]),
    "GET /manufacturing-orders/o": () => order,
    "GET /manufacturing-orders/managers": () => [{ id: "m", name: "Ann", active: true }],
    "POST /manufacturing-orders/plan": ({ body }: { body: Body }) => {
      planned.push(body);
      const part = { ...PLAN, item_code: "A00001", item_name: "Top", quantity: "6", parts: [] };
      return body.with_parts ? [PLAN, part] : [PLAN];
    },
    "POST /manufacturing-orders": note("create"),
    "PATCH /manufacturing-orders/o": note("change"),
    "POST /manufacturing-orders/o/start": note("start", { status: "in_progress" }),
    "POST /manufacturing-orders/o/finish": note("finish", { status: "done", made_quantity: "9" }),
    "POST /manufacturing-orders/o/catch-up": note("catch-up", { parts_state: null }),
    "POST /manufacturing-orders/o/undo-finish": note("undo", { status: "in_progress" }),
    "POST /manufacturing-orders/o/cancel": note("cancel", { status: "canceled" }),
    "POST /manufacturing-orders/o/use": note("use"),
    "POST /manufacturing-orders/o/book-lot": note("lot"),
    "POST /manufacturing-orders/o/release": note("release"),
    "GET /items": () => pageOf(items),
    "GET /locations": () => [{ id: "main", code: "MAIN", notes: null, lots: 1, version: 1 }],
    "GET /lots": () => pageOf([lot]),
  });
  const { permissions = ALL } = options;
  backend.me = { ...ANN, companies: [company("a", "Company A", permissions, "manager")] };
  open(`/c/a${path}`);
  return { backend, planned, sent };
}

const press = async (name: string) => userEvent.click(await screen.findByRole("button", { name }));
const dialog = async () => within(await screen.findByRole("dialog"));
const closed = () => waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

it("AC-MFG-16 lists orders with the state of their parts", async () => {
  setUp("/manufacturing-orders", { order: { is_overdue: true } });
  const row = await screen.findByRole("row", { name: /MO00001/ });
  expect(row).toHaveTextContent("A00004 Table10 pcsNew Overdue");
  expect(row).toHaveTextContent("Missing–2099-01-05Ann");
  expect(screen.getByRole("button", { name: "New manufacturing order" })).toBeInTheDocument();
});

it("AC-MFG-01 AC-MFG-03 plans while somebody types, then creates all orders", async () => {
  // an address that names no item is an empty form
  const { planned, sent } = setUp("/manufacturing-orders/new?item=table&quantity=x");
  await userEvent.click(await screen.findByRole("combobox", { name: "Product" }));
  await userEvent.click(await screen.findByTitle("A00004 Table"));
  await userEvent.type(screen.getByLabelText("Quantity"), "10");
  const plan = within(await screen.findByRole("region", { name: "Also made: A00004 Table" }));
  expect(plan.getByText("295.00 THB")).toBeInTheDocument();
  expect(plan.getByRole("row", { name: /Top/ })).toHaveTextContent("10 pcs46");
  expect(planned.at(-1)).toEqual({ item_id: "table", quantity: "10", with_parts: true });
  await press("Create 2 manufacturing orders");
  expect(await screen.findByRole("heading", { name: /MO00001 Table/ })).toBeInTheDocument();
  const day = dayFromToday();
  const body = { item_id: "table", quantity: "10", due_on: day, starts_on: null, notes: null };
  expect(sent).toEqual([["create", { ...body, with_parts: true }, null]]);
});

it("shows what an order needs, has and costs", async () => {
  setUp("/manufacturing-orders/o");
  const parts = within(await screen.findByRole("region", { name: "Parts" }));
  expect(parts.getByRole("row", { name: /Leg/ })).toHaveTextContent(
    "40 pcs–40 pcs from L00001–80.00",
  );
  expect(parts.getByRole("row", { name: /Top/ })).toHaveTextContent("10 pcs––1050.00");
  expect(screen.getByText(/materials 130.00, work 150.00/)).toHaveTextContent("28.00 THB for one");
  expect(screen.getByRole("link", { name: "MO00002" })).toBeInTheDocument();
  expect(screen.getByRole("row", { name: /Assembling/ })).toHaveTextContent("100 min150.00");
});

it("AC-MFG-06 sends only what was changed", async () => {
  const { sent } = setUp("/manufacturing-orders/o");
  const quantity = await screen.findByLabelText("Quantity");
  await userEvent.clear(quantity);
  await userEvent.type(quantity, "5");
  expect(screen.getByRole("button", { name: "Finish" })).toBeDisabled();
  await press("Save manufacturing order");
  await waitFor(() => expect(sent).toEqual([["change", { quantity: "5" }, '"1"']]));
});

it("AC-MFG-17 changes parts, chooses a lot and releases", async () => {
  const { sent } = setUp("/manufacturing-orders/o");
  await press("Change parts");
  let inside = await dialog();
  await userEvent.click(inside.getByRole("button", { name: "Remove part 2" }));
  await userEvent.click(inside.getByRole("button", { name: "Add a part" }));
  await userEvent.click(inside.getAllByRole("combobox")[1]!);
  await userEvent.click(await screen.findByTitle("A00005 Varnish"));
  await userEvent.type(inside.getAllByLabelText("Needed")[1]!, "5");
  await userEvent.click(inside.getByRole("button", { name: "Save parts" }));
  await closed();
  await press("Choose lot: Top");
  inside = await dialog();
  await userEvent.click(inside.getByRole("combobox", { name: "Lot" }));
  await userEvent.click(await screen.findByTitle(/^L00007/));
  await userEvent.click(inside.getByRole("button", { name: "Book" }));
  await closed();
  await press("Release: Leg");
  await waitFor(() => expect(sent).toHaveLength(3));
  const parts = [
    { id: "part-top", item_id: "top", quantity: "10" },
    { id: null, item_id: "varnish", quantity: "5" },
  ];
  expect(sent).toEqual([
    ["change", { parts }, '"1"'],
    ["lot", { part_id: "part-top", lot_id: "l7", quantity: "4" }, '"2"'],
    ["release", { part_id: "part-leg" }, '"3"'],
  ]);
});

it("AC-MFG-08 names what is missing before it is finished", async () => {
  const { sent } = setUp("/manufacturing-orders/o");
  await press("Finish");
  const inside = await dialog();
  expect(inside.getByRole("alert")).toHaveTextContent("Not in stock yet: A00001 Top");
  const quantity = inside.getByLabelText("Quantity that was made");
  await userEvent.clear(quantity);
  await userEvent.type(quantity, "9");
  await userEvent.click(inside.getByRole("button", { name: "Finish" }));
  await waitFor(() => expect(sent).toHaveLength(1));
  const body = { quantity: "9", location_id: "main", finished_on: dayFromToday() };
  expect(sent[0]).toEqual(["finish", body, '"1"']);
  expect(await screen.findByText("Done")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Change parts" })).toBeNull();
});

it("AC-MFG-08 AC-MFG-09 uses owed parts, and returns to production", async () => {
  const top = { ...TOP, booked: "10", there: "10", missing: "0" };
  const { sent } = setUp("/manufacturing-orders/o", {
    order: { status: "done", parts_state: "owed", made_quantity: "10", parts: [top] },
  });
  await press("Use them now");
  await waitFor(() => expect(sent.map(([name]) => name)).toEqual(["catch-up"]));
  await press("Return to production");
  await userEvent.click((await dialog()).getByRole("button", { name: "Return to production" }));
  expect(await screen.findByText("In production")).toBeInTheDocument();
});

it("AC-MFG-14 starts, uses parts and cancels", async () => {
  const { sent } = setUp("/manufacturing-orders/o");
  await press("Start");
  await waitFor(() => expect(sent).toHaveLength(1));
  await press("Use parts now");
  await waitFor(() => expect(sent).toHaveLength(2));
  await press("Cancel order");
  await userEvent.click((await dialog()).getByRole("button", { name: "Cancel order" }));
  expect(await screen.findByText("Canceled")).toBeInTheDocument();
  expect(sent.map(([name]) => name)).toEqual(["start", "use", "cancel"]);
});

it("AC-MFG-19 the warehouse finishes without seeing costs", async () => {
  const parts = [TOP, LEG].map((one) => ({ ...one, cost: undefined }));
  setUp("/manufacturing-orders/o", {
    permissions: ["manufacturing_orders:read", "stock:read", "stock:create"],
    order: { parts, costs: undefined, operations: [] },
  });
  expect(await screen.findByRole("button", { name: "Finish" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Use parts now" })).toBeInTheDocument();
  expect(screen.queryByText(/THB/)).toBeNull();
  for (const name of ["Start", "Save manufacturing order", "Change parts", "Cancel order"])
    expect(screen.queryByRole("button", { name })).toBeNull();
});
