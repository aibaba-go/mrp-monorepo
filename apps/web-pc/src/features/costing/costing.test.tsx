import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ALL, ANN, Backend, cleanUp, company, open, startFresh } from "../../test/app";

beforeEach(startFresh);
afterEach(cleanUp);

const BOM = {
  ...{ id: "bom", code: "BO00001", name: null, item_id: "table", item_code: "A00004" },
  ...{ item_name: "Wooden table", revision: 1, deleted: false, notes: null, version: 1 },
  ...{ lines: [], routings: [] },
};
const TOP = {
  ...{ item_id: "top", item_code: "A00001", item_name: "Table top", unit_name: "pcs" },
  ...{ quantity: "10", vendor_id: "wood", vendor_name: "Wood Inc.", price: "400" },
  ...{ price_unit: "box", currency: "CNY", lead_time_days: 21, cost: "485", problem: null },
};
const estimate = (quantity: string, more: object = {}) => ({
  ...{ quantity, materials: "145", operations: "75", total: "220", per_piece: "22" },
  ...{ complete: true, lead_time_days: 21, lead_time_complete: true, without_routing: [] },
  part_costs: [TOP],
  operation_costs: [
    {
      ...{ item_code: "A00004", item_name: "Wooden table", routing_id: "r", routing_code: "R00001" },
      ...{ work_center_name: "Assembling", description: "Assemble", quantity, minutes: "50" },
      cost: "75",
    },
  ],
  ...more,
});

function setUp(path: string, permissions = ALL, more: object = {}) {
  const asked: string[][] = [];
  const sent: [string, unknown][] = [];
  let rates = [
    { currency: "USD", rate: null as string | null },
    { currency: "CNY", rate: "4.85" as string | null },
  ];
  const backend = new Backend({
    "GET /boms/bom": () => BOM,
    "GET /boms/bom/tree": () => ({ rows: [], more: false }),
    "GET /boms/bom/versions": () => [],
    "GET /routings": () => ({ items: [], page: 1, page_size: 50, total: 0, more: false }),
    "GET /units": () => [],
    "GET /boms/bom/cost": ({ query }) => {
      asked.push(query.getAll("quantity"));
      return query.getAll("quantity").map((quantity) => estimate(quantity, more));
    },
    "GET /exchange-rates": () => rates,
    "PUT /exchange-rates/USD": ({ body }: { body: { rate: string | null } }) => {
      sent.push(["USD", body]);
      return (rates = [{ currency: "USD", rate: body.rate }, rates[1]!]);
    },
  });
  backend.me = { ...ANN, companies: [company("a", "Company A", permissions, "manager")] };
  open(`/c/a${path}`);
  return { asked, backend, sent };
}
const press = async (name: string) =>
  userEvent.click(await screen.findByRole("button", { name }));
const section = async () =>
  within(await screen.findByRole("region", { name: "Estimated cost" }));

it("AC-CST-02 several quantities, with the details of one", async () => {
  const { asked } = setUp("/boms/bom");
  const cost = await section();
  const row = await cost.findByRole("row", { name: /^Details for 10 / });
  expect(row).toHaveTextContent("10145.0075.00220.0022.0021 days");
  expect(asked).toEqual([["1", "10", "100"]]);
  await userEvent.click(cost.getByRole("radio", { name: "Details for 10" }));
  expect(cost.getByRole("heading", { name: "Materials for a quantity of 10" })).toBeInTheDocument();
  expect(cost.getByRole("row", { name: /Table top 10 pcs Wood Inc/ })).toHaveTextContent(
    "400.00 CNY / box485.00",
  );
  expect(cost.getByRole("row", { name: /Assembling: Assemble/ })).toHaveTextContent("50 min75.00");
});

it("other quantities, at most five", async () => {
  const { asked } = setUp("/boms/bom");
  const cost = await section();
  const pieces = cost.getByLabelText("Quantities");
  for (const wrong of ["", "0", "1,500", "1 x", "1 2 3 4 5 6"]) {
    await userEvent.clear(pieces);
    if (wrong) await userEvent.type(pieces, wrong);
    await press("Calculate");
    expect(await cost.findByText(/Enter 1 to 5 quantities/)).toBeInTheDocument();
  }
  await userEvent.clear(pieces);
  await userEvent.type(pieces, "020.0, 500 20");
  await press("Calculate");
  await waitFor(() => expect(asked.at(-1)).toEqual(["20", "500"]));
  expect(
    await cost.findByRole("heading", { name: "Materials for a quantity of 20" }),
  ).toBeInTheDocument();
});

it("AC-CST-09, 10 what is not known is said, and the sums are at least so much", async () => {
  const varnish = { ...TOP, item_id: "v", item_code: "A00003", item_name: "Varnish", cost: null };
  setUp("/boms/bom", ALL, {
    complete: false,
    without_routing: ["A00004 Wooden table"],
    part_costs: [
      { ...varnish, problem: "no_terms", vendor_name: null, price: null, currency: null },
      { ...TOP, cost: null, problem: "no_rate" },
    ],
  });
  const cost = await section();
  expect(await cost.findByText("Some costs are not known.")).toBeInTheDocument();
  expect(cost.getAllByRole("listitem").map((item) => item.textContent)).toEqual([
    "A00003 Varnish: it has no purchase terms",
    "A00001 Table top: there is no exchange rate for CNY",
  ]);
  expect(cost.getAllByText("≥ 220.00")).toHaveLength(3);
  expect(cost.getByText(/A00004 Wooden table .*no routing/)).toBeInTheDocument();
});

it("the estimate is for what is saved", async () => {
  setUp("/boms/bom");
  await section();
  expect(screen.queryByText(/does not contain your changes/)).toBeNull();
  await userEvent.type(await screen.findByLabelText("Name"), "Oak");
  expect(await screen.findByText(/does not contain your changes/)).toBeInTheDocument();
});

it("AC-CST-12 a rate is entered and taken away", async () => {
  const { sent } = setUp("/exchange-rates");
  expect(await screen.findByText("1 CNY = 4.85 THB")).toBeInTheDocument();
  for (const [text, rate] of [
    ["35.123456", "35.123456"],
    ["", null],
  ] as const) {
    await press("Edit: USD");
    const field = await screen.findByLabelText("1 USD =");
    await userEvent.clear(field);
    if (text) await userEvent.type(field, text);
    await press("Save rate");
    await waitFor(() => expect(sent.at(-1)).toEqual(["USD", { rate }]));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  }
});

it("AC-CST-13 without the right to see costs there is no estimate", async () => {
  const { asked } = setUp("/boms/bom", ["items:read", "boms:read"]);
  await screen.findByRole("region", { name: "All levels" });
  expect(screen.queryByRole("region", { name: "Estimated cost" })).toBeNull();
  expect(screen.queryByRole("link", { name: "Exchange rates" })).toBeNull();
  expect(asked).toEqual([]);
});
