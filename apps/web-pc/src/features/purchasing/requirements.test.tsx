import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ALL, ANN, Backend, cleanUp, company, open, refusal, startFresh } from "../../test/app";

beforeEach(startFresh);
afterEach(cleanUp);

const offer = (vendor_id: string, vendor_name: string, price: string) => ({
  ...{ vendor_id, vendor_name, price, currency: "THB", vendor_unit: null, conversion: "1" },
  lead_time_days: 3,
});
const TOP = {
  ...{ id: "gap-1", item_id: "top", item_code: "A00001", item_name: "Table top" },
  ...{ unit_name: "pcs", is_made: false, missing: "10", in_orders: "0", seen: "0" },
  ...{ suggested: "10", offers: [offer("wood", "Wood Inc.", "5"), offer("oak", "Oak Ltd.", "6")] },
  order_kind: "customer_order",
  ...{ order_id: "o", order_code: "CO00001", needed_on: "2026-12-29", order_by: "2026-12-26" },
  is_late: true,
};
const LEG = { ...TOP, id: "gap-2", item_id: "leg", item_code: "A00002", item_name: "Leg" };
const TABLE = "019b6a00-0000-7000-8000-000000000001";
const MADE = {
  ...{ ...TOP, id: "gap-3", item_id: TABLE, item_name: "Table" },
  ...{ is_made: true, offers: [] },
};
const LOW = {
  ...{ id: "varnish", item_id: "varnish", item_code: "A00003", item_name: "Varnish" },
  ...{ unit_name: "l", is_made: false, missing: "0", in_orders: "0", seen: "0", suggested: "8" },
  ...{ offers: [], projected: "2", reorder_point: "10" },
};
type Body = Record<string, unknown>;

function setUp(options: { permissions?: string[]; rows?: object[] } = {}) {
  let rows = options.rows ?? [TOP, { ...LEG, is_late: false }, MADE];
  const sent: Body[] = [];
  const asked: Record<string, string>[] = [];
  const backend = new Backend({
    "GET /requirements": ({ query }) => {
      asked.push(Object.fromEntries(query));
      const q = query.get("q")?.toLowerCase();
      const found = q ? rows.filter((row) => JSON.stringify(row).toLowerCase().includes(q)) : rows;
      return { requirements: found, reorders: [LOW], more: false };
    },
    "POST /requirements/order": ({ body }: { body: Body }) => {
      sent.push(body);
      rows = [];
      return [{ id: "p", code: "PO00001" }];
    },
    "GET /vendors": () => ({
      items: [{ id: "chem", code: "V00003", name: "Chemicals Inc." }],
      ...{ page: 1, page_size: 50, total: 1, more: false },
    }),
  });
  const { permissions = ALL } = options;
  backend.me = { ...ANN, companies: [company("a", "Company A", permissions, "manager")] };
  open("/c/a/requirements");
  return { asked, backend, sent };
}

const press = async (name: string | RegExp) =>
  userEvent.click(await screen.findByRole("button", { name }));
const tick = async (name: string) =>
  userEvent.click(await screen.findByRole("checkbox", { name: `Choose ${name}` }));

it("AC-PUR-05 AC-PUR-29 shows what is missing, until when, and what is made", async () => {
  setUp();
  const row = await screen.findByRole("row", { name: /Table top/ });
  expect(row).toHaveTextContent("CO000012026-12-292026-12-26 Late10 pcs");
  expect(row).toHaveTextContent("5.00 THB / pcs");
  expect(within(row).getByLabelText("To buy: Table top")).toHaveValue("10");
  expect(screen.getByRole("checkbox", { name: "Choose Table" })).toBeDisabled();
  expect(screen.getByRole("button", { name: /^Make purchase orders/ })).toBeDisabled();
});

it("AC-PUR-06 AC-INV-12 rows of both lists become orders of several vendors", async () => {
  const { sent } = setUp();
  await tick("Table top");
  await tick("Leg");
  const quantity = screen.getByLabelText("To buy: Leg");
  await userEvent.clear(quantity);
  await userEvent.type(quantity, "12.5");
  await userEvent.click(screen.getByRole("combobox", { name: "Vendor: Leg" }));
  await userEvent.click(await screen.findByTitle("Oak Ltd."));
  await userEvent.click(screen.getByRole("tab", { name: "Below the reorder point (1)" }));
  await tick("Varnish");
  await press("Make purchase orders (3 vendors)");
  expect(await screen.findByText(/Each chosen row needs a vendor/)).toBeInTheDocument();
  expect(sent).toHaveLength(0);
  await userEvent.click(screen.getByRole("combobox", { name: "Vendor: Varnish" }));
  await userEvent.click(await screen.findByTitle("V00003 Chemicals Inc."));
  await press("Make purchase orders (3 vendors)");
  expect(await screen.findByRole("link", { name: "PO00001" })).toBeInTheDocument();
  const line = { is_reorder: false, seen: "0", suggested: "10" };
  const reorder = { is_reorder: true, suggested: "8" };
  expect(sent).toEqual([
    {
      lines: [
        { ...line, id: "gap-1", quantity: "10", vendor_id: "wood" },
        { ...line, id: "gap-2", quantity: "12.5", vendor_id: "oak" },
        { ...line, id: "varnish", quantity: "8", vendor_id: "chem", ...reorder },
      ],
    },
  ]);
  await userEvent.click(screen.getByRole("tab", { name: "For orders (0)" }));
  expect(await screen.findByText("Nothing is missing for orders")).toBeInTheDocument();
});

it("AC-PUR-32 after a refusal the list is read again", async () => {
  const { asked, backend } = setUp();
  backend.handlers["POST /requirements/order"] = () =>
    refusal(409, "ordered_meanwhile", { details: { names: "A00001 Table top" } });
  await tick("Table top");
  await userEvent.type(screen.getByLabelText("To buy: Table top"), "0");
  await press("Make purchase orders (1 vendors)");
  expect(await screen.findByText(/meanwhile: A00001 Table top/)).toBeInTheDocument();
  await waitFor(() => expect(asked).toHaveLength(2));
  // what was typed for the old list does not count for the new one
  expect(screen.getByLabelText("To buy: Table top")).toHaveValue("10");
  expect(screen.getByRole("checkbox", { name: "Choose Table top" })).not.toBeChecked();
});

it("what was chosen stays while something else is searched", async () => {
  const { sent } = setUp();
  await tick("Table top");
  await userEvent.type(screen.getByRole("searchbox"), "leg{Enter}");
  await waitFor(() => expect(screen.queryByRole("row", { name: /Table top/ })).toBeNull());
  await tick("Leg");
  expect(screen.getByText("2 rows chosen")).toBeInTheDocument();
  await press("Make purchase orders (1 vendors)");
  await waitFor(() => expect(sent).toHaveLength(1));
  expect((sent[0]!.lines as Body[]).map(({ id }) => id)).toEqual(["gap-1", "gap-2"]);
});

it("AC-PUR-33 who may not order only looks", async () => {
  const offers = TOP.offers.map((one) => ({ ...one, price: undefined, currency: undefined }));
  setUp({ permissions: ["purchase_orders:read"], rows: [{ ...TOP, offers }] });
  const row = await screen.findByRole("row", { name: /Table top/ });
  expect(row).toHaveTextContent("Wood Inc.");
  expect(screen.queryByRole("checkbox")).toBeNull();
  expect(screen.queryByRole("button", { name: /^Make purchase/ })).toBeNull();
  expect(screen.queryByText(/THB/)).toBeNull();
});

it("AC-MFG-15 what is made is planned with what is missing", async () => {
  const { backend } = setUp();
  const planned: Record<string, unknown>[] = [];
  backend.handlers[`GET /items/${TABLE}`] = () => ({
    id: TABLE,
    code: "A00001",
    name: "Table top",
  });
  backend.handlers["POST /manufacturing-orders/plan"] = ({ body }) => {
    planned.push(body as Record<string, unknown>);
    return [];
  };
  await press("Make: Table");
  expect(await screen.findByLabelText("Quantity")).toHaveValue("10");
  await waitFor(() =>
    expect(planned).toEqual([{ item_id: TABLE, quantity: "10", with_parts: true }]),
  );
});
