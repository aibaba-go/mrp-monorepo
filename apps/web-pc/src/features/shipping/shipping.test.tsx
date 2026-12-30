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
import type { Shipment, ShippableLine } from "./fields";

beforeEach(startFresh);
afterEach(cleanUp);

const ORDER = "019b6a00-0000-7000-8000-000000000001";
const TABLE: ShippableLine = {
  ...{ order_line_id: "line-1", description: "Table", item_id: "table", item_code: "A00001" },
  ...{ unit_name: "pcs", lot_id: "lot-1", lot_code: "L00001", location_code: "MAIN" },
  ...{ is_there: true, quantity: "20" },
};
const LATE: ShippableLine = {
  ...TABLE,
  ...{ order_line_id: "line-2", description: "Chair", lot_id: "lot-2", lot_code: "L00002" },
  ...{ is_there: false, quantity: "5" },
};
const SHIPMENT: Omit<Shipment, "deleted"> = {
  ...{ id: "s", code: "SH00001", order_id: ORDER, order_code: "CO00001", status: "new" },
  ...{ customer_id: "c", customer_code: "CU00001", customer_name: "Furniture World" },
  ...{ ship_on: null, shipped_at: null, delivered_on: null, tracking_no: null },
  ...{ address: "Gate 2", notes: null, received_by: null, delivery_note: null, version: 1 },
  lines: [{ ...TABLE, id: "l1", quantity: "15" }],
};
const pageOf = (items: unknown[]) => ({
  ...{ items, page: 1, page_size: 50, total: items.length, more: false },
});
type Body = Record<string, unknown>;

function setUp(path: string, options: { permissions?: string[]; one?: Partial<Shipment> } = {}) {
  let one = { ...SHIPMENT, ...options.one };
  const sent: [string, Body | undefined, string | null][] = [];
  const asked: Record<string, string>[] = [];
  const note =
    (name: string, change: Partial<Shipment> = {}) =>
    ({ body, headers }: { body: Body; headers: Headers }) => {
      sent.push([name, body, headers.get("If-Match")]);
      one = { ...one, ...change, version: one.version + 1 };
      return one;
    };
  const ready = {
    ...{ order_id: ORDER, order_code: "CO00001", customer_name: "Furniture World" },
    ...{ customer_reference: "PO-9", deliver_on: "2099-01-05", is_complete: false },
  };
  const backend = new Backend({
    "GET /shipments": ({ query }) => {
      asked.push(Object.fromEntries(query));
      return pageOf([one]);
    },
    "GET /shipments/ready": () => [ready],
    "GET /shipments/shippable": ({ query }) => {
      asked.push(Object.fromEntries(query));
      return {
        ...{ order_id: ORDER, order_code: "CO00001", customer_name: "Furniture World" },
        ...{ deliver_on: null, shipping_address: "Gate 2", lines: [TABLE, LATE] },
      };
    },
    "POST /shipments": note("create"),
    "GET /shipments/s": () => one,
    "PATCH /shipments/s": note("change"),
    "POST /shipments/s/ship": note("ship", {
      status: "shipped",
      shipped_at: "2026-12-30T03:00:00Z",
    }),
    "POST /shipments/s/undo": note("undo", { status: "new", shipped_at: null }),
    "POST /shipments/s/cancel": note("cancel", { status: "canceled" }),
    "POST /shipments/s/delivery": note("delivery", {
      ...{ status: "delivered", delivered_on: "2026-12-31", received_by: "Mali" },
      delivery_note: "One box is wet",
    }),
  });
  const { permissions = ALL } = options;
  backend.me = { ...ANN, companies: [company("a", "Company A", permissions, "manager")] };
  open(`/c/a${path}`);
  return { asked, backend, sent };
}

const press = async (name: string) => userEvent.click(await screen.findByRole("button", { name }));
const dialog = async () => within(await screen.findByRole("dialog"));

it("AC-SHP-11 lists shipments, and orders that can be shipped", async () => {
  setUp("/shipments");
  const row = await screen.findByRole("row", { name: /SH00001/ });
  expect(row).toHaveTextContent("CO00001Furniture WorldTo be shipped––––");
  await userEvent.click(screen.getByRole("tab", { name: "Ready to ship (1)" }));
  const order = await screen.findByRole("row", { name: /PO-9/ });
  expect(order).toHaveTextContent("2099-01-05In part");
  await press("New shipment: CO00001");
  expect(
    await screen.findByRole("heading", { name: "New shipment: CO00001 Furniture World" }),
  ).toBeInTheDocument();
});

it("AC-SHP-01 AC-SHP-04 chooses what is there, and fewer of it", async () => {
  const { sent } = setUp(`/shipments/new?order=${ORDER}`);
  const table = await screen.findByLabelText("To ship: Table L00001");
  expect(table).toHaveValue("20");
  // what is not there yet is not chosen by itself
  expect(screen.getByLabelText("To ship: Chair L00002")).toBeDisabled();
  await userEvent.clear(table);
  await press("Create shipment");
  expect(await screen.findByText(/Choose at least one line/)).toBeInTheDocument();
  await userEvent.type(table, "15");
  await press("Create shipment");
  expect(await screen.findByRole("heading", { name: /SH00001/ })).toBeInTheDocument();
  const lines = [{ order_line_id: "line-1", lot_id: "lot-1", quantity: "15" }];
  expect(sent).toEqual([["create", { order_id: ORDER, ship_on: null, lines }, null]]);
});

it("a refusal says how many can be shipped", async () => {
  const { backend } = setUp(`/shipments/new?order=${ORDER}`);
  backend.handlers["POST /shipments"] = () =>
    refusal(409, "more_than_booked", { details: { name: "Table", most: "10" } });
  await press("Create shipment");
  expect(await screen.findByText("At most 10 can be shipped: Table")).toBeInTheDocument();
});

it("AC-SHP-02 AC-SHP-03 ships, and undoes it", async () => {
  const { sent } = setUp("/shipments/s");
  const goods = within(await screen.findByRole("region", { name: "Goods" }));
  expect(goods.getByRole("row", { name: /Table/ })).toHaveTextContent(
    "MAINA00001 TableL00001 15 pcs",
  );
  await press("Ship");
  await userEvent.click((await dialog()).getByRole("button", { name: "Ship" }));
  expect(await screen.findByText("Shipped", { exact: true })).toBeInTheDocument();
  expect(screen.getByLabelText("Tracking number")).toBeEnabled();
  expect(screen.getByLabelText("Shipping address")).toBeDisabled();
  expect(screen.queryByRole("button", { name: "Change goods" })).toBeNull();
  await press("Undo shipment");
  await userEvent.click((await dialog()).getByRole("button", { name: "Undo shipment" }));
  expect(await screen.findByText("To be shipped")).toBeInTheDocument();
  expect(sent).toEqual([
    ["ship", { shipped_on: dayFromToday() }, '"1"'],
    ["undo", undefined, '"2"'],
  ]);
});

it("AC-SHP-12 notes who has received it, and what was wrong", async () => {
  const { sent } = setUp("/shipments/s", {
    one: { status: "shipped", shipped_at: "2026-12-30T03:00:00Z" },
  });
  await press("Customer has received it");
  const inside = await dialog();
  await userEvent.type(inside.getByLabelText("Received by"), "Mali");
  await userEvent.type(inside.getByLabelText("Remarks of the customer"), "One box is wet");
  await userEvent.click(inside.getByRole("button", { name: "Save" }));
  expect(await screen.findByText("One box is wet")).toBeInTheDocument();
  expect(screen.getByText(/2026-12-31 \(Mali\)/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Undo shipment" })).toBeNull();
  const body = { delivered_on: dayFromToday(), received_by: "Mali", note: "One box is wet" };
  expect(sent).toEqual([["delivery", body, '"1"']]);
  await press("Not received after all");
  const none = { delivered_on: null, received_by: null, note: null };
  await waitFor(() => expect(sent[1]).toEqual(["delivery", none, '"2"']));
});

it("changes the goods, also those that other shipments left", async () => {
  const { asked, sent } = setUp("/shipments/s");
  await press("Change goods");
  const inside = await dialog();
  expect(await inside.findByLabelText("To ship: Table L00001")).toHaveValue("15");
  await userEvent.click(inside.getByRole("checkbox", { name: "Choose Chair L00002" }));
  await userEvent.click(inside.getByRole("button", { name: "Save goods" }));
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(asked.at(-1)).toEqual({ order_id: ORDER, shipment_id: "s" });
  const lines = [
    { order_line_id: "line-1", lot_id: "lot-1", quantity: "15" },
    { order_line_id: "line-2", lot_id: "lot-2", quantity: "5" },
  ];
  expect(sent[0]).toEqual(["change", { lines }, '"1"']);
});

it("AC-DOC-20 saves the delivery note", async () => {
  const saved = savedFiles();
  const { backend } = setUp("/shipments/s");
  backend.handlers["GET /shipments/s/document"] = () => pdfNamed("SH00001.pdf");
  await press("PDF");
  await waitFor(() => expect(saved).toEqual(["SH00001.pdf"]));
});

it("AC-SHP-13 sales prepares, and only the warehouse ships", async () => {
  const sales = ["shipments:read", "shipments:create", "shipments:update", "shipments:delete"];
  setUp("/shipments/s", { permissions: sales });
  expect(await screen.findByRole("button", { name: "Change goods" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Cancel shipment" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Ship" })).toBeNull();
});
