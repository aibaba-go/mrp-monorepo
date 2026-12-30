import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { dayFromToday } from "@mrp/ui";

import { ALL, ANN, Backend, cleanUp, company, open, refusal, startFresh } from "../../test/app";
import { difference, type Lot } from "./fields";

beforeEach(startFresh);
afterEach(cleanUp);

const LOT: Lot = {
  id: "lot-1",
  code: "L00001",
  item_id: "top",
  item_code: "A00001",
  item_name: "Table top",
  unit_name: "pcs",
  location_id: "main",
  location_code: "MAIN",
  status: "received",
  source: "manual",
  remaining: "100",
  booked: "0",
  free: "100",
  quantity: "100",
  unit_cost: "5",
  value: "500",
  received_at: "2026-12-20T02:00:00Z",
  expected_quantity: null,
  expected_on: null,
  split_from_id: null,
  split_from_code: null,
  notes: null,
  version: 1,
};
const PLACES = ["MAIN", "General"].map((code) => ({
  ...{ id: code.toLowerCase(), code, notes: null, lots: code === "MAIN" ? 1 : 0, version: 1 },
}));
const LEVEL = {
  id: "top",
  code: "A00001",
  name: "Table top",
  group_name: "General",
  unit_name: "pcs",
  on_hand: "100",
  booked: "30",
  missing: "0",
  available: "70",
  expected: "250",
  projected: "320",
  value: "500",
  average_cost: "5",
};
const MOVE = {
  ...{ id: "m", moved_at: "2026-12-20T02:00:00Z", lot_id: "lot-1", lot_code: "L00001" },
  ...{ item_id: "top", item_code: "A00001", item_name: "Table top", unit_name: "pcs" },
  ...{ location_code: "MAIN", quantity: "-30", reason: "write_off", document_code: "WO00001" },
  ...{ actor_kind: "member", actor_name: "Ann", balance: "70", value: "-150" },
};
const OFF = {
  ...{ id: "off", code: "WO00001", lot_id: "lot-1", lot_code: "L00001", item_id: "top" },
  ...{ item_code: "A00001", item_name: "Table top", unit_name: "pcs", quantity: "30" },
  ...{ kind: "damaged", note: null, status: "valid", value: "150" },
  written_off_at: "2026-12-21T02:00:00Z",
};
const page = (items: object[], more = {}) => ({
  ...{ items, page: 1, page_size: 50, total: items.length, more: false },
  ...more,
});

type Body = Record<string, unknown>;

function setUp(
  path: string,
  options: { lot?: Partial<Lot>; permissions?: string[]; preset?: string } = {},
) {
  const { permissions = ALL, preset = "manager" } = options;
  let lot: Lot = { ...LOT, ...options.lot };
  const sent: [string, Body | undefined][] = [];
  const asked: Record<string, string>[] = [];
  const note =
    (name: string, change: Partial<Lot> = {}) =>
    ({ body }: { body: Body }) => {
      sent.push([name, body]);
      lot = { ...lot, ...change, version: lot.version + 1 };
      return lot;
    };
  const level = { ...LEVEL };
  const backend = new Backend({
    "GET /locations": () => PLACES,
    "GET /stock-check": () => ({ checked_at: null, found: 0, differences: [] }),
    "GET /stock": ({ query }) => {
      asked.push(Object.fromEntries(query));
      return page([level], { value: "500" });
    },
    "GET /lots": ({ query }) => {
      asked.push(Object.fromEntries(query));
      return page([lot]);
    },
    "GET /lots/lot-1": () => lot,
    "GET /lots/lot-1/bookings": () => [
      {
        ...{ id: "b", order_kind: "customer_order", order_id: "o", order_code: "CO00001" },
        ...{ quantity: "30", needed_on: "2027-01-10" },
      },
    ],
    "POST /customer-orders/o/release": note("release", { booked: "0", free: "100" }),
    "GET /lots/lot-2": () => ({ ...lot, id: "lot-2", code: "L00002", split_from_id: "lot-1" }),
    "GET /stock-moves": ({ query }) => {
      asked.push(Object.fromEntries(query));
      return page([MOVE]);
    },
    "GET /stock-movement": ({ query }) => {
      asked.push(Object.fromEntries(query));
      const rows = [{ reason: "write_off", value_in: "0", value_out: "150" }];
      return { start: "500", end: "350", rows };
    },
    "GET /write-offs": () => page([OFF]),
    "GET /items": ({ query }) => {
      asked.push(Object.fromEntries(query));
      return page([LEVEL]);
    },
    "POST /lots": note("create"),
    "PATCH /lots/lot-1": note("change", { unit_cost: "6" }),
    "POST /lots/lot-1/cancel": note("cancel", { status: "canceled", remaining: "0" }),
    "POST /lots/lot-1/move": ({ body }: { body: Body }) => {
      sent.push(["move", body]);
      return { ...lot, id: "lot-2", code: "L00002" };
    },
    "POST /write-offs": note("off", { remaining: "70" }),
    "POST /write-offs/off/undo": note("undo"),
    "POST /stock-counts": note("count"),
    "POST /locations": note("place"),
    "DELETE /locations/main": () => refusal(409, "in_use", { details: { users: "L00001" } }),
  });
  backend.me = { ...ANN, companies: [company("a", "Company A", permissions, preset)] };
  open(`/c/a${path}`);
  return { asked, backend, level, sent };
}

const press = async (name: string | RegExp) =>
  userEvent.click(await screen.findByRole("button", { name }));
const dialog = async () => within(await screen.findByRole("dialog"));
const choose = async (label: string, option: string | RegExp) => {
  await userEvent.click((await dialog()).getByRole("combobox", { name: label }));
  await userEvent.click(await screen.findByTitle(option));
};

it("a difference is exact", () => {
  expect(difference("53", "50")).toBe("3");
  expect(difference("0.1", "0.3")).toBe("-0.2");
  expect(difference("99999999999999.9999", "0.0001")).toBe("99999999999999.9998");
  expect(difference("50", "50.0")).toBe("0");
  expect(difference("100", "0")).toBe("100");
  expect(difference("x", "50")).toBeUndefined();
  expect(difference("5", undefined)).toBeUndefined();
});

it("AC-INV-15 shows what is there and its value", async () => {
  setUp("/stock");
  const row = await screen.findByRole("row", { name: /Table top/ });
  expect(row).toHaveTextContent("100 pcs");
  expect(row).toHaveTextContent("5.00");
  expect(row).toHaveTextContent("500.00");
  expect(screen.getByText("500.00 THB")).toBeInTheDocument();
  expect(row).toHaveTextContent("70");
  expect(row).toHaveTextContent("250320");
});

it("AC-PUR-17 what is expected is not there, and nothing can be done with it", async () => {
  const coming = {
    expected_quantity: "40",
    expected_on: "2027-01-05",
    source: "purchase" as const,
  };
  setUp("/lots/lot-1", { lot: { status: "expected", remaining: "0", ...coming } });
  expect(await screen.findByText("40 pcs")).toBeInTheDocument();
  expect(screen.getByText("2027-01-05")).toBeInTheDocument();
  for (const name of ["Move", "Write off", "Correct", "Cancel entry"])
    expect(screen.queryByRole("button", { name })).toBeNull();
});

it("AC-INV-43 a lot shows for whom it is kept, and gives it back", async () => {
  const { sent } = setUp("/lots/lot-1", { lot: { booked: "30", free: "70" } });
  const row = await screen.findByRole("row", { name: /CO00001/ });
  expect(row).toHaveTextContent("30 pcs2027-01-10");
  expect(screen.queryByRole("button", { name: "Cancel entry" })).toBeNull();
  await press("Release: CO00001");
  await waitFor(() => expect(sent).toEqual([["release", { booking_id: "b" }]]));
  await waitFor(() => expect(screen.queryByRole("row", { name: /CO00001/ })).toBeNull());
});

it("AC-INV-08 orders lose goods only when somebody wants it", async () => {
  const { backend, sent } = setUp("/stock");
  await press("Count: Table top");
  await choose("Location", "MAIN");
  const form = await dialog();
  await form.findByText("100 pcs");
  await userEvent.type(form.getByLabelText("Counted quantity"), "60");
  const save = backend.handlers["POST /stock-counts"]!;
  backend.handlers["POST /stock-counts"] = () =>
    refusal(409, "stock_is_booked", { details: { booked: "10", orders: "CO00001" } });
  await press("Save count");
  expect(await form.findByText(/10 of what is not there are booked/)).toBeInTheDocument();
  backend.handlers["POST /stock-counts"] = save;
  await userEvent.click(form.getByRole("checkbox", { name: "Let these orders wait" }));
  // for another quantity it has to be asked again
  await userEvent.type(form.getByLabelText("Counted quantity"), "0");
  expect(form.queryByRole("checkbox")).toBeNull();
  await userEvent.type(form.getByLabelText("Counted quantity"), "{Backspace}");
  const again = await form.findByRole("checkbox", { name: "Let these orders wait" });
  expect(again).not.toBeChecked();
  await userEvent.click(again);
  await press("Save count");
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(sent[0]![1]).toMatchObject({ counted: "60", also_booked: true });
});

it("AC-INV-09 an earlier day has another title, and nothing can be counted", async () => {
  const { asked } = setUp("/stock?on=2026-12-01");
  expect(await screen.findByRole("heading", { name: "Stock on 2026-12-01" })).toBeInTheDocument();
  await screen.findByRole("row", { name: /Table top/ });
  expect(asked.at(-1)).toMatchObject({ on: "2026-12-01" });
  expect(screen.queryByRole("button", { name: /^Count/ })).toBeNull();
});

it("a day after today is today", async () => {
  const { asked } = setUp("/stock?on=2999-01-01");
  await screen.findByRole("row", { name: /Table top/ });
  const field = screen.getByLabelText("On the day");
  expect(field).toHaveValue(dayFromToday());
  expect(asked.at(-1)).not.toHaveProperty("on");
});

it("AC-INV-17 opening stock is entered", async () => {
  const { asked, sent } = setUp("/lots");
  await press("Enter stock");
  await choose("Item", "A00001 Table top");
  expect(asked.at(-1)).toMatchObject({ state: "active", is_stocked: "true" });
  const form = await dialog();
  await userEvent.type(form.getByLabelText("Quantity"), "100");
  await choose("Location", "General");
  await userEvent.type(form.getByLabelText("Unit cost"), "5.123456");
  await press("Save lot");
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(sent[0]![1]).toMatchObject({
    ...{ item_id: "top", location_id: "general", quantity: "100", unit_cost: "5.123456" },
    notes: null,
  });
});

it("AC-INV-07 a part is moved, and the new lot is shown", async () => {
  const { sent } = setUp("/lots/lot-1");
  await press("Move");
  const form = await dialog();
  expect(form.getByText(/^100 pcs are at MAIN/)).toBeInTheDocument();
  await choose("New location", "General");
  const quantity = form.getByLabelText("Quantity");
  await userEvent.clear(quantity);
  await userEvent.type(quantity, "50");
  await userEvent.click(form.getByRole("button", { name: "Move" }));
  expect(await screen.findByRole("heading", { name: "L00002 Table top" })).toBeInTheDocument();
  expect(sent).toEqual([["move", { quantity: "50", location_id: "general" }]]);
});

it("AC-INV-24 the server says how much is left", async () => {
  const { backend } = setUp("/lots/lot-1");
  backend.handlers["POST /write-offs"] = () =>
    refusal(409, "insufficient_stock", { fields: ["quantity"], details: { left: "70" } });
  await press("Write off");
  const form = await dialog();
  await userEvent.type(form.getByLabelText("Quantity"), "80");
  await userEvent.click(form.getByRole("button", { name: "Write off" }));
  expect(await form.findByText("Only 70 are left in this lot.")).toBeInTheDocument();
});

it("AC-INV-23 for another reason a note is needed", async () => {
  const { sent } = setUp("/lots/lot-1");
  await press("Write off");
  const form = await dialog();
  await userEvent.type(form.getByLabelText("Quantity"), "30");
  await choose("Kind", "Other");
  await userEvent.click(form.getByRole("button", { name: "Write off" }));
  expect(await form.findByText("Fill in this field.")).toBeInTheDocument();
  await userEvent.type(form.getByLabelText("Note"), "Given away");
  await userEvent.click(form.getByRole("button", { name: "Write off" }));
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(sent[0]![1]).toMatchObject({ kind: "other", note: "Given away", quantity: "30" });
});

it("AC-INV-21 AC-INV-19 is corrected or canceled", async () => {
  const { sent } = setUp("/lots/lot-1");
  await press("Correct");
  const cost = (await dialog()).getByLabelText("Unit cost");
  await userEvent.clear(cost);
  await userEvent.type(cost, "6");
  await press("Save correction");
  expect(await screen.findByText("6.00 THB")).toBeInTheDocument();
  expect(sent).toEqual([["change", { unit_cost: "6" }]]);
  await press("Cancel entry");
  await userEvent.click((await dialog()).getByRole("button", { name: "Cancel entry" }));
  expect(await screen.findByText("Canceled")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Move" })).toBeNull();
});

it("AC-INV-27 AC-INV-29 shows the difference before it is saved, and again after a refusal", async () => {
  const { backend, level, sent } = setUp("/stock");
  await press("Count: Table top");
  await choose("Location", "MAIN");
  const form = await dialog();
  expect(await form.findByText("100 pcs")).toBeInTheDocument();
  await userEvent.type(form.getByLabelText("Counted quantity"), "98.5");
  expect(form.getByRole("status")).toHaveTextContent("1.5 pcs less");
  expect(form.queryByLabelText("Unit cost")).toBeNull();
  const save = backend.handlers["POST /stock-counts"]!;
  backend.handlers["POST /stock-counts"] = () => {
    level.on_hand = "90";
    return refusal(409, "stock_changed", { details: { on_hand: "90" } });
  };
  await press("Save count");
  expect(await form.findByText(/now 90 are there/)).toBeInTheDocument();
  await waitFor(() => expect(form.getByRole("status")).toHaveTextContent("8.5 pcs more"));
  expect(form.getByLabelText("Unit cost")).toBeInTheDocument();
  backend.handlers["POST /stock-counts"] = save;
  await press("Save count");
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(sent[0]![1]).toMatchObject({ on_hand: "90", counted: "98.5", location_id: "main" });
});

it("AC-INV-27 says why the quantity is not known, and shows it before saving", async () => {
  const { backend, sent } = setUp("/stock");
  await press("Count: Table top");
  const works = backend.handlers["GET /stock"]!;
  backend.handlers["GET /stock"] = () => refusal(404, "not_found");
  await choose("Location", "MAIN");
  const form = await dialog();
  await userEvent.type(form.getByLabelText("Counted quantity"), "98");
  await press("Save count");
  expect(await form.findByRole("alert")).toBeInTheDocument();
  backend.handlers["GET /stock"] = works;
  await press("Save count");
  await waitFor(() => expect(form.getByRole("status")).toHaveTextContent("2 pcs less"));
  expect(sent).toHaveLength(0);
  await press("Save count");
  await waitFor(() => expect(sent).toHaveLength(1));
});

it("less than one is a plus as well", async () => {
  const { backend } = setUp("/lots/lot-1");
  backend.handlers["GET /stock-moves"] = () => page([{ ...MOVE, quantity: "0.5" }]);
  expect(await screen.findByText("+0.5 pcs")).toBeInTheDocument();
});

it("a part of a lot was not entered, so it has no entry to cancel", async () => {
  setUp("/lots/lot-1", { lot: { split_from_id: "lot-0", split_from_code: "L00000" } });
  await screen.findByRole("button", { name: "Move" });
  expect(screen.queryByRole("button", { name: "Cancel entry" })).toBeNull();
});

it("a period does not begin after its end", async () => {
  const { asked } = setUp("/stock-movement?since=2026-12-20&until=2026-12-10");
  await screen.findByText("Value at the beginning of 2026-12-10");
  expect(asked.every(({ since, until }) => since! <= until!)).toBe(true);
});

it("AC-INV-10 each sum opens its moves", async () => {
  const { asked } = setUp("/stock-movement?since=2026-12-01&until=2026-12-25");
  expect(await screen.findByText("Value at the beginning of 2026-12-01")).toBeInTheDocument();
  expect(screen.getByText("350.00 THB")).toBeInTheDocument();
  await press("Written off");
  expect(await screen.findByRole("heading", { name: "Moves: Written off" })).toBeInTheDocument();
  await waitFor(() =>
    expect(asked.at(-1)).toMatchObject({
      ...{ reason: "write_off", since: "2026-12-01", until: "2026-12-25" },
    }),
  );
  expect(screen.getByRole("row", { name: /WO00001/ })).toHaveTextContent("-30 pcs");
});

it("a write-off is undone", async () => {
  const { sent } = setUp("/write-offs");
  await press("Undo: WO00001");
  await userEvent.click((await dialog()).getByRole("button", { name: "Undo" }));
  await waitFor(() => expect(sent.map(([name]) => name)).toEqual(["undo"]));
});

it("AC-INV-33 a location with goods is not deleted", async () => {
  setUp("/locations");
  await press("Delete: MAIN");
  await userEvent.click((await dialog()).getByRole("button", { name: "Delete" }));
  expect(await screen.findByText("This is still in use: L00001.")).toBeInTheDocument();
});

it("AC-INV-38 AC-INV-39 without the rights there are neither buttons nor costs", async () => {
  setUp("/lots/lot-1", {
    permissions: ["stock:read", "items:read"],
    lot: { unit_cost: undefined, value: undefined },
  });
  await screen.findByRole("heading", { name: "L00001 Table top" });
  await screen.findByRole("row", { name: /WO00001/ });
  for (const name of ["Move", "Write off", "Correct", "Cancel entry"])
    expect(screen.queryByRole("button", { name })).toBeNull();
  expect(screen.queryByText(/THB/)).toBeNull();
  expect(screen.queryByRole("menuitem", { name: "Stock movement" })).toBeNull();
  expect(screen.getByRole("menuitem", { name: "Lots" })).toHaveClass("ant-menu-item-selected");
});

it("AC-INV-53 an administrator sees what the check of last night has found", async () => {
  const { backend } = setUp("/stock", { preset: "administrator" });
  const lot = { check: "lot_quantity", record_kind: "lot", record_id: "lot-1", name: "L00001" };
  const order = { check: "order_status", record_kind: "customer_order", record_id: "o" };
  backend.handlers["GET /stock-check"] = () => ({
    ...{ checked_at: "2026-12-29T19:00:00Z", found: 2 },
    differences: [
      { ...lot, expected: "1100", found: "90" },
      { ...order, name: "CO00001", expected: null, found: null },
      {
        ...{ check: "purchase_day", record_kind: "purchase_order", record_id: "p" },
        ...{ name: "PO00001 – Table top", expected: "2027-01-05", found: "2027-01-06" },
      },
    ],
  });
  const notice = await screen.findByRole("alert");
  expect(notice).toHaveTextContent(/found differences: 2/);
  expect(notice).toHaveTextContent(
    "L00001: Quantity, against its movements (should be 1,100, is 90)",
  );
  expect(notice).toHaveTextContent("(should be 2027-01-05, is 2027-01-06)");
  expect(within(notice).getByRole("link", { name: "CO00001" })).toHaveAttribute(
    "href",
    "/c/a/customer-orders/o",
  );
});

it("AC-INV-53 others are not asked to understand the check", async () => {
  const { backend } = setUp("/stock");
  const asked = vi.fn();
  backend.handlers["GET /stock-check"] = asked;
  expect(await screen.findByRole("row", { name: /Table top/ })).toBeInTheDocument();
  expect(asked).not.toHaveBeenCalled();
});
