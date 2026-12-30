import { dayFromToday } from "@mrp/ui";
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
import type { Purchase, PurchaseLine } from "./orderFields";

beforeEach(startFresh);
afterEach(cleanUp);

const LINE: PurchaseLine = {
  ...{ id: "line-1", description: "Table top", item_id: "top", item_code: "A00001" },
  ...{ item_name: "Table top", item_state: "active", is_stocked: true, unit_id: "pcs" },
  ...{ unit_name: "pcs", vendor_part_no: null, vendor_unit: null, conversion: "1" },
  ...{ quantity: "100", pieces: "100", expected_on: null, lot_id: null, received_at: null },
  ...{ price: "5", amount: "500" },
};
const FREIGHT: PurchaseLine = {
  ...LINE,
  ...{ id: "line-2", description: "Freight", item_id: null, item_code: null, item_name: null },
  ...{ item_state: null, is_stocked: false, quantity: "1", pieces: "1", price: "30" },
};
const ORDER: Purchase = {
  ...{ id: "o", code: "PO00001", vendor_id: "wood", vendor_code: "V00001" },
  ...{ vendor_name: "Wood Inc.", vendor_reference: null, status: "new", is_overdue: false },
  ...{ ordered_on: null, manager_id: "m", manager_name: "Ann", currency: "THB", tax_rate: "7" },
  ...{ discount: "0", expected_on: "2099-01-05", notes: null, internal_notes: null },
  ...{ lines: [LINE, FREIGHT], exchange_rate: "1", fees: "20", deleted: false, version: 1 },
  totals: {
    ...{ lines_total: "530", discount: "0", net: "530", tax: "37.1", fees: "20", gross: "587.1" },
  },
};
const PART = { ...LINE, id: "line-3", quantity: "60", received_at: "2026-12-28T02:00:00Z" };
const PARTLY: Partial<Purchase> = {
  status: "ordered",
  lines: [PART, { ...LINE, quantity: "40" }, FREIGHT],
};
const pageOf = (items: unknown[]) => ({
  ...{ items, page: 1, page_size: 50, total: items.length, more: false },
});
type Body = Record<string, unknown>;

function setUp(path: string, options: { permissions?: string[]; order?: Partial<Purchase> } = {}) {
  let order: Purchase = { ...ORDER, ...options.order };
  const sent: [string, Body | undefined, string | null][] = [];
  const asked: Record<string, string>[] = [];
  const calculated: Body[] = [];
  const note =
    (name: string, change: Partial<Purchase> = {}) =>
    ({ body, headers }: { body: Body; headers: Headers }) => {
      sent.push([name, body, headers.get("If-Match")]);
      order = { ...order, ...change, version: order.version + 1 };
      return order;
    };
  const backend = new Backend({
    "GET /purchase-orders": ({ query }) => {
      asked.push(Object.fromEntries(query));
      const { lines, ...head } = order;
      const count = { lines: lines.length, received_lines: 1, gross: "587.1" };
      return pageOf([{ ...head, ...count, status: "ordered", is_overdue: true }]);
    },
    "GET /purchase-orders/o": () => order,
    "GET /purchase-orders/managers": () => [
      { id: "m", name: "Ann", active: true },
      { id: "n", name: "Bob", active: true },
    ],
    "POST /purchase-orders": note("create"),
    "PATCH /purchase-orders/o": note("change"),
    "POST /purchase-orders/calculate": ({ body }: { body: { lines: Body[] } }) => {
      calculated.push(body);
      return { amounts: body.lines.map(() => "123.45"), totals: ORDER.totals };
    },
    "GET /purchase-orders/proposal": ({ query }) => {
      asked.push(Object.fromEntries(query));
      const box = { vendor_part_no: "W-1", vendor_unit: "box", conversion: "40" };
      return { ...box, quantity: "3", price: "400", expected_on: "2099-01-09" };
    },
    "POST /purchase-orders/o/order": note("order", { status: "ordered" }),
    "POST /purchase-orders/o/receive": note("receive", PARTLY),
    "POST /purchase-orders/o/lines/line-3/undo-receipt": note("undo"),
    "POST /purchase-orders/o/lines/line-1/close": note("close"),
    "GET /locations": () => [{ id: "main", code: "MAIN", notes: null, lots: 0, version: 1 }],
    "GET /units": () => [
      { id: "kg", name: "kg", conversions: [], version: 1 },
      { id: "pcs", name: "pcs", conversions: [], version: 1 },
    ],
    "GET /items": () => pageOf([{ id: "leg", code: "A00002", name: "Leg", unit_id: "pcs" }]),
    "GET /vendors": () => pageOf([{ id: "wood", code: "V00001", name: "Wood Inc." }]),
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

it("AC-PUR-01 AC-PUR-10 the terms of the vendor fill in the line", async () => {
  const { asked, calculated, sent } = setUp("/purchase-orders/o", { order: { lines: [] } });
  await press("Add a product");
  const one = await line(1);
  await type(one.getByLabelText("Quantity"), "90");
  await userEvent.click(one.getByRole("combobox", { name: "Item" }));
  await userEvent.click(await screen.findByTitle("A00002 Leg"));
  await waitFor(() => expect(one.getByLabelText("Quantity")).toHaveValue("3"));
  expect(asked.at(-1)).toEqual({ vendor_id: "wood", item_id: "leg", needed: "90" });
  expect(one.getByLabelText("In one box")).toHaveValue("40");
  expect(one.getByLabelText("Own expected day")).toHaveValue("2099-01-09");
  await waitFor(() =>
    expect(calculated.at(-1)).toMatchObject({
      ...{ fees: "20", lines: [{ quantity: "3", price: "400" }] },
    }),
  );
  expect(await screen.findByText("587.10 THB")).toBeInTheDocument();
  expect(screen.getByText("Freight and other costs", { selector: "dt" })).toBeInTheDocument();
  await press("Save purchase order");
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(sent[0]![1]).toEqual({
    lines: [
      {
        ...{ id: null, description: "Leg", item_id: "leg", unit_id: "pcs", vendor_unit: "box" },
        ...{ vendor_part_no: "W-1", quantity: "3", conversion: "40", price: "400" },
        expected_on: "2099-01-09",
      },
    ],
  });
});

it("AC-PUR-16 says what is missing before it is ordered", async () => {
  const { backend } = setUp("/purchase-orders/o");
  backend.handlers["POST /purchase-orders/o/order"] = () =>
    refusal(409, "day_missing", { fields: ["expected_on"] });
  await press("Mark as ordered");
  await userEvent.click((await dialog()).getByRole("button", { name: "Mark as ordered" }));
  expect(await screen.findByText(/Say when the goods are expected/)).toBeInTheDocument();
});

it("AC-PUR-03 AC-PUR-21 a part is received, and the rest stays open", async () => {
  const { sent } = setUp("/purchase-orders/o", { order: { status: "ordered" } });
  await press("Receive goods");
  const form = await dialog();
  const arrived = form.getAllByLabelText(/^Arrived/);
  expect(arrived.map((input) => (input as HTMLInputElement).value)).toEqual(["100", "1"]);
  await type(arrived[0]!, "60");
  await type(arrived[1]!, "");
  await userEvent.click(form.getByRole("button", { name: "Receive goods" }));
  await waitFor(() => expect(sent).toHaveLength(1));
  const came = [{ line_id: "line-1", quantity: "60", location_id: "main" }];
  expect(sent[0]).toEqual(["receive", { received_on: dayFromToday(), lines: came }, '"1"']);
  const goods = within(await screen.findByRole("region", { name: "Goods" }));
  expect(await goods.findByRole("row", { name: /60 pcs.*Received on 2026-12-28/ })).toBeVisible();
  expect(goods.getByRole("row", { name: /40 pcs.*Expected on 2099-01-05/ })).toBeVisible();
});

it("AC-PUR-22 AC-PUR-23 a receipt is undone, or the rest does not come", async () => {
  const { sent } = setUp("/purchase-orders/o", { order: PARTLY });
  await press("Undo receipt: Table top");
  await userEvent.click((await dialog()).getByRole("button", { name: "Undo receipt" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  await press("Will not come: Table top");
  await userEvent.click((await dialog()).getByRole("button", { name: "Will not come" }));
  await waitFor(() => expect(sent.map(([name]) => name)).toEqual(["undo", "close"]));
});

it("what was received is shown, and sent back as it is", async () => {
  const { sent } = setUp("/purchase-orders/o", { order: PARTLY });
  expect(await screen.findByText(/Table top: 60 pcs · Received on 2026-12-28/)).toBeInTheDocument();
  expect(screen.getByLabelText("Exchange rate")).toBeDisabled();
  for (const name of ["Cancel order", "Not ordered yet"])
    expect(screen.queryByRole("button", { name })).toBeNull();
  await type((await line(2)).getByLabelText("Quantity"), "30");
  await press("Save purchase order");
  await waitFor(() => expect(sent).toHaveLength(1));
  expect((sent[0]![1]!.lines as Body[]).map(({ id, quantity }) => [id, quantity])).toEqual([
    ["line-3", "60"],
    ["line-1", "30"],
    ["line-2", "1"],
  ]);
});

it("another buyer takes over", async () => {
  const { sent } = setUp("/purchase-orders/o");
  await userEvent.click(await screen.findByRole("combobox", { name: "Account manager" }));
  await userEvent.click(await screen.findByTitle("Bob"));
  await press("Save purchase order");
  await waitFor(() => expect(sent[0]?.[1]).toEqual({ manager_id: "n" }));
});

it("AC-PUR-24 the list marks what is overdue", async () => {
  const { asked } = setUp("/purchase-orders?status=ordered&sort=gross");
  const row = await screen.findByRole("row", { name: /PO00001/ });
  expect(row).toHaveTextContent("Overdue");
  expect(row).toHaveTextContent("1 of 2 received");
  expect(row).toHaveTextContent("587.10 THB");
  expect(asked[0]).toEqual({ page: "1", status: "ordered" });
});

it("a new order for a vendor", async () => {
  const { sent } = setUp("/purchase-orders");
  await press("New purchase order");
  await userEvent.click((await dialog()).getByRole("combobox", { name: "Vendor" }));
  await userEvent.click(await screen.findByTitle("V00001 Wood Inc."));
  await press("Begin order");
  await waitFor(() => expect(sent[0]?.[1]).toEqual({ vendor_id: "wood" }));
});

it("AC-PUR-26 AC-DOC-19 the warehouse receives without seeing prices", async () => {
  const hidden = { ...LINE };
  delete hidden.price;
  delete hidden.amount;
  setUp("/purchase-orders/o", {
    permissions: ["purchase_orders:read", "stock:read", "stock:create"],
    order: { status: "ordered", lines: [hidden], totals: undefined, fees: undefined },
  });
  expect(await screen.findByRole("button", { name: "Receive goods" })).toBeInTheDocument();
  expect(screen.getByText(/You cannot see prices/)).toBeInTheDocument();
  expect(screen.queryByText(/THB/)).toBeNull();
  for (const name of ["Save purchase order", "Not ordered yet", "Cancel order", /PDF/])
    expect(screen.queryByRole("button", { name })).toBeNull();
});

it("AC-DOC-18 saves the purchase order in the chosen language", async () => {
  const saved = savedFiles();
  const asked: (string | null)[] = [];
  const { backend } = setUp("/purchase-orders/o", { order: { status: "ordered" } });
  backend.handlers["GET /purchase-orders/o/document"] = ({ query }) => {
    asked.push(query.get("language"));
    return pdfNamed("PO00001.pdf");
  };
  await userEvent.click(await screen.findByRole("button", { name: "PDF" }));
  await waitFor(() => expect(saved).toEqual(["PO00001.pdf"]));
  await userEvent.click(screen.getByRole("button", { name: "PDF in Thai or English" }));
  await userEvent.click(await screen.findByRole("menuitem", { name: "English" }));
  await waitFor(() => expect(saved).toHaveLength(2));
  expect(asked).toEqual([null, "en"]); // the usual one is known to the server
});
