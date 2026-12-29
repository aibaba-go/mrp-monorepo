import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ALL, ANN, Backend, cleanUp, company, open, refusal, startFresh } from "../../test/app";
import type { Bom, Routing } from "./fields";

beforeEach(startFresh);
afterEach(cleanUp);

const LEG_ID = "00000000-0000-4000-8000-000000000001"; // an address takes only such IDs
const item = (id: string, code: string, name: string, more: object = {}) => ({
  ...{ id, code, name, group_id: "gen", group_name: "General", unit_id: "pcs", unit_name: "pcs" },
  ...{ source: "purchased", state: "active", is_stocked: true, is_sellable: false },
  ...{ separate_order: false, reorder_point: null, min_production_quantity: null, barcode: null },
  ...{ notes: null, deleted: false, version: 1, ...more },
});
const LEG = item(LEG_ID, "A00002", "Table leg");
const VARNISH = item("varnish", "A00003", "Varnish", { unit_id: "l", unit_name: "l" });
const TABLE = item("table", "A00004", "Wooden table", { source: "made" });
const head = { item_id: "table", item_code: "A00004", item_name: "Wooden table", name: null };
const BOM: Bom = {
  ...{ id: "bom", code: "BO00001", ...head, revision: 2, deleted: false, notes: null },
  lines: [
    {
      ...{ item_id: LEG_ID, item_code: "A00002", item_name: "Table leg", source: "purchased" },
      ...{ unit_name: "pcs", quantity: "4", sub_unit: null, notes: null },
    },
    {
      ...{ item_id: "varnish", item_code: "A00003", item_name: "Varnish", source: "purchased" },
      ...{ unit_name: "l", quantity: "500", sub_unit: "ml", notes: "clear" },
    },
  ],
  routings: [{ id: "routing", code: "R00001", name: "Wooden table" }],
  version: 5,
};
const OPERATION: Routing["operations"][number] = {
  ...{ id: "one", work_center_id: "assembling", work_center_name: "Assembling", kind: "work" },
  ...{ description: "Assemble", setup_minutes: "30", cycle_minutes: "2", capacity: "1" },
  ...{ fixed_cost: "5", variable_cost: "0" },
};
const ROUTING: Routing = {
  ...{ id: "routing", code: "R00001", ...head, revision: 1, deleted: false, notes: null },
  operations: [OPERATION, { ...OPERATION, id: "two", description: "Check" }],
  version: 3,
};
const CENTERS = [
  { id: "assembling", code: "WCT00001", name: "Assembling", kind: "work", hourly_rate: "90" },
  { id: "drying", code: "WCT00002", name: "Drying", kind: "wait", hourly_rate: null },
].map((center) => ({ ...center, version: 1 }));

type Body = Record<string, unknown>;
const pageOf = (items: unknown[]) => ({
  ...{ items, page: 1, page_size: 50 },
  ...{ total: items.length, more: false },
});
const LISTED = { ...BOM, parts: 2 };

function setUp(path: string, options: { permissions?: string[]; routing?: Routing } = {}) {
  const { permissions = ALL, routing = ROUTING } = options;
  let bom = BOM;
  const sent: [string, Body, string | null][] = [];
  const asked: string[] = [];
  const note =
    (name: string, answer: (body: Body) => object | undefined) =>
    ({ body, headers }: { body: Body; headers: Headers }) => {
      sent.push([name, body, headers.get("If-Match")]);
      return answer(body);
    };
  const version = (number: number) => ({
    ...{ number, at: "2026-12-29T03:15:00Z", actor_kind: "member", actor_name: "Bob" },
  });
  const backend = new Backend({
    "GET /boms": ({ query }) => {
      asked.push(query.toString());
      return pageOf([LISTED]);
    },
    "GET /boms/bom": () => bom,
    "POST /boms": note("new bom", () => bom),
    "PATCH /boms/bom": note("bom", (body) => {
      const { lines, ...rest } = body as { lines?: Bom["lines"] } & Body;
      const known = new Map(BOM.lines.map((line) => [line.item_id, line]));
      bom = {
        ...bom,
        ...rest,
        ...(lines && { lines: lines.map((line) => ({ ...known.get(line.item_id), ...line })) }),
        ...{ version: bom.version + 1, revision: bom.revision + 1 },
      } as Bom;
      return bom;
    }),
    "POST /boms/replace-part": note("replace", () => ({ boms: 1 })),
    "GET /boms/bom/tree": ({ query }) => {
      asked.push(`tree ${query.get("quantity")}`);
      const row = { source: "made", unit_name: "pcs", bom_id: null, bom_code: null };
      return {
        rows: [
          {
            ...{ ...row, number: "1", level: 1, quantity: "40", bom_id: "legs" },
            ...{ item_id: LEG_ID, item_code: "A00002", item_name: "Table leg", bom_code: "BO00002" },
          },
          {
            ...{ ...row, number: "1.1", level: 2, quantity: "20", unit_name: "kg" },
            ...{ item_id: "wood", item_code: "A00009", item_name: "Wood", source: "purchased" },
          },
        ],
        more: false,
      };
    },
    "GET /boms/bom/versions": () => [version(2), version(1)],
    "GET /boms/bom/versions/1": () => ({
      ...version(1),
      lines: [{ ...BOM.lines[0], quantity: "3" }],
      routings: [],
    }),
    "GET /routings": () => pageOf([{ ...routing, parts: 2 }]),
    "GET /routings/routing": () => routing,
    "GET /routings/routing/versions": () => [version(1)],
    "POST /routings": note("new routing", () => routing),
    "PATCH /routings/routing": note("routing", () => routing),
    "GET /work-centers": () => CENTERS,
    "POST /work-centers": note("new center", () => CENTERS[0]),
    "PATCH /work-centers/assembling": note("center", () => CENTERS[0]),
    "GET /items": ({ query }) => {
      asked.push(query.toString());
      const all = [LEG, VARNISH, TABLE];
      return pageOf(all.filter(({ source }) => source === (query.get("source") ?? source)));
    },
    "GET /items/table": () => TABLE,
    "GET /item-groups": () => [{ id: "gen", code: "GEN", name: "General", version: 1 }],
    "GET /units": () => [
      { id: "pcs", name: "pcs", conversions: [], version: 1 },
      { id: "l", name: "l", conversions: [{ name: "ml", quantity: "1000" }], version: 1 },
    ],
  });
  backend.me = { ...ANN, companies: [company("a", "Company A", permissions, "manager")] };
  open(`/c/a${path}`);
  return { asked, backend, sent };
}

const press = async (name: string) =>
  userEvent.click(await screen.findByRole("button", { name }));
const type = async (field: string, text: string) => {
  const input = await screen.findByLabelText(field);
  await userEvent.clear(input);
  if (text) await userEvent.type(input, text);
};
const choose = async (field: string, option: string) => {
  await userEvent.click(await screen.findByRole("combobox", { name: field }));
  await waitFor(async () => {
    const [last] = screen.getAllByTitle(option).slice(-1); // the others are what is chosen
    expect(last).toHaveClass("ant-select-item-option");
    await userEvent.click(last!);
  });
};
const LEGS = { item_id: LEG_ID, quantity: "4", sub_unit: null, notes: null };

// ---- BOMs

it("AC-MFD-15, 16 a new BOM with a part in its own unit", async () => {
  const { sent } = setUp("/boms/new");
  await choose("Product", "A00004 Wooden table");
  await choose("Part 1", "A00003 Varnish");
  await type("Quantity 1", "0");
  await press("Save BOM");
  expect(await screen.findByText(/Enter a number above 0/)).toBeInTheDocument();
  await type("Quantity 1", "500");
  await choose("Unit 1", "ml");
  await press("Save BOM");
  const lines = [{ item_id: "varnish", quantity: "500", sub_unit: "ml", notes: null }];
  const body = { item_id: "table", routing_ids: [], lines };
  await waitFor(() => expect(sent).toEqual([["new bom", body, null]]));
});

it("a BOM without parts is not saved", async () => {
  const { sent } = setUp("/boms/new?item=table");
  expect(await screen.findByTitle("A00004 Wooden table")).toBeInTheDocument();
  await press("Remove line 1");
  await press("Save BOM");
  expect(await screen.findByText("A BOM needs at least one part.")).toBeInTheDocument();
  expect(sent).toEqual([]);
});

it("AC-MFD-17 only the routings of the product; parts change their place", async () => {
  const { sent } = setUp("/boms/bom");
  await press("Move line 2 up");
  await press("Save BOM");
  const varnish = { item_id: "varnish", quantity: "500", sub_unit: "ml", notes: "clear" };
  await waitFor(() => expect(sent).toEqual([["bom", { lines: [varnish, LEGS] }, '"5"']]));
  expect(screen.getByTitle("R00001 Wooden table")).toBeInTheDocument();
});

it("another part begins with its own unit", async () => {
  const { sent } = setUp("/boms/bom");
  await choose("Part 2", "A00002 Table leg");
  await press("Save BOM");
  const second = { item_id: LEG_ID, quantity: "500", sub_unit: null, notes: "clear" };
  await waitFor(() => expect(sent).toEqual([["bom", { lines: [LEGS, second] }, '"5"']]));
});

it("AC-MFD-02 a loop is explained above the parts", async () => {
  const { backend } = setUp("/boms/bom");
  const path = "Table leg → Wooden table → Table leg";
  backend.handlers["PATCH /boms/bom"] = () =>
    refusal(409, "bom_loop", { fields: ["lines"], details: { path } });
  await type("Quantity 1", "5");
  await press("Save BOM");
  expect(await screen.findByText(`A product cannot contain itself: ${path}.`)).toBeInTheDocument();
  expect(screen.getByLabelText("Quantity 1")).toHaveValue("5");
});

it("AC-MFD-19 all levels for a quantity, folded below the first", async () => {
  const { asked } = setUp("/boms/bom");
  const tree = within(await screen.findByRole("region", { name: "All levels" }));
  expect(await tree.findByText("A00002 Table leg")).toBeInTheDocument();
  expect(tree.queryByText("A00009 Wood")).toBeNull();
  await userEvent.click(tree.getByRole("button", { name: "Expand row" }));
  expect(tree.getByRole("row", { name: /A00009 Wood Purchased 20 kg/ })).toBeInTheDocument();
  await type("Pieces of the product", "10");
  await press("Show");
  await waitFor(() => expect(asked).toContain("tree 10"));
});

it("AC-MFD-23 an old version is used again", async () => {
  const { sent } = setUp("/boms/bom");
  await press("Show: 1");
  const dialog = within(await screen.findByRole("dialog"));
  expect(await dialog.findByText(/3 pcs – A00002 Table leg/)).toBeInTheDocument();
  await userEvent.click(dialog.getByRole("button", { name: "Use this version again" }));
  const old = { lines: [{ ...LEGS, quantity: "3", unit_name: "pcs" }], routing_ids: [] };
  await waitFor(() => expect(sent).toEqual([["bom", old, '"5"']]));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(screen.getByLabelText("Quantity 1")).toHaveValue("3");
  expect(screen.queryByLabelText("Quantity 2")).toBeNull();
});

it("AC-MFD-24 not while something in it is deleted, or something is unsaved", async () => {
  const { backend } = setUp("/boms/bom");
  backend.handlers["PATCH /boms/bom"] = () =>
    refusal(409, "uses_deleted", { details: { names: "A00003 Varnish" } });
  await press("Show: 1");
  await press("Use this version again");
  expect(await screen.findByText(/was deleted: A00003 Varnish/)).toBeInTheDocument();
  await press("Close");
  await type("Quantity 1", "7");
  await press("Show: 1");
  expect(await screen.findByRole("button", { name: "Use this version again" })).toBeDisabled();
});

it("AC-MFD-25 a copy for another product has no routings", async () => {
  const { sent } = setUp("/boms/new?copy=bom");
  expect(await screen.findByLabelText("Quantity 2")).toHaveValue("500");
  await press("Save BOM");
  expect(await screen.findByText("Fill in this field.")).toBeInTheDocument();
  await choose("Product", "A00004 Wooden table");
  await press("Save BOM");
  await waitFor(() => expect(sent[0]?.[1]).toMatchObject({ item_id: "table", routing_ids: [] }));
  expect((sent[0]![1].lines as unknown[]).length).toBe(2);
});

it("AC-MFD-26 where a part is used", async () => {
  const { asked } = setUp("/boms");
  await choose("Contains the part", "A00002 Table leg");
  await waitFor(() => expect(asked.at(-1)).toContain(`part_id=${LEG_ID}`));
  expect(await screen.findByRole("link", { name: "Wooden table" })).toBeInTheDocument();
  await press("Clear filters");
  await waitFor(() => expect(window.location.search).toBe(""));
});

it("AC-MFD-06 replaces a part in the BOMs that are ticked", async () => {
  const { sent } = setUp("/boms");
  await press("Replace a part");
  await choose("Old part", "A00003 Varnish");
  const box = await screen.findByRole("checkbox", { name: "BO00001 Wooden table" });
  await waitFor(() => expect(box).toBeChecked());
  await choose("New part", "A00002 Table leg");
  await type("Factor", "2");
  await userEvent.click(box);
  await press("Replace");
  expect(await screen.findByText("Choose at least one BOM.")).toBeInTheDocument();
  await userEvent.click(box);
  await press("Replace");
  const body = { old_item_id: "varnish", new_item_id: LEG_ID, bom_ids: ["bom"], factor: "2" };
  await waitFor(() => expect(sent).toEqual([["replace", body, null]]));
  expect(await screen.findByText("Replaced in 1 BOMs.")).toBeInTheDocument();
});

it("somebody else has changed the parts meanwhile", async () => {
  const { backend, sent } = setUp("/boms/bom");
  await type("Notes", "Oak");
  const save = backend.handlers["PATCH /boms/bom"]!;
  const details = { actor: "member", name: "Bob", at: "2026-12-29T03:15:00Z" };
  backend.handlers["PATCH /boms/bom"] = (request) =>
    request.headers.get("If-Match") === '"9"'
      ? save(request)
      : refusal(409, "version_conflict", { details });
  const lines = [{ ...BOM.lines[0]!, quantity: "6" }];
  backend.handlers["GET /boms/bom"] = () => ({ ...BOM, lines, version: 9 });
  await press("Save BOM");
  expect(
    await screen.findByRole("row", { name: /Parts for one piece 6 pcs – A00002 Table leg/ }),
  ).toBeInTheDocument();
  await press("Keep mine and save");
  await waitFor(() => expect(sent).toEqual([["bom", { notes: "Oak" }, '"9"']]));
});

it("parts that somebody else has added have their names", async () => {
  const { backend } = setUp("/boms/bom");
  await type("Notes", "Oak");
  backend.handlers["PATCH /boms/bom"] = () => refusal(409, "version_conflict");
  const glue = { ...BOM.lines[0]!, item_id: "glue", item_code: "A00008", item_name: "Glue" };
  const lines = [{ ...glue, unit_name: "kg" }];
  backend.handlers["GET /boms/bom"] = () => ({ ...BOM, lines, version: 9 });
  await press("Save BOM");
  await press("Load theirs");
  expect(await screen.findByTitle("A00008 Glue")).toBeInTheDocument();
  expect(screen.getByTitle("kg")).toBeInTheDocument();
});

it("somebody who may only look finds no buttons", async () => {
  setUp("/boms/bom", { permissions: ["items:read", "boms:read"] });
  expect(await screen.findByLabelText("Quantity 1")).toBeDisabled();
  expect(screen.getByTitle("A00002 Table leg")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Save|Copy|Delete|Move|Remove|Add/ })).toBeNull();
  expect(screen.queryByRole("link", { name: "Routings" })).toBeNull();
});

// ---- routings

it("AC-MFD-12 a new routing", async () => {
  const { sent } = setUp("/routings/new?item=table");
  await choose("Work center", "Assembling");
  await type("What is done", "Assemble");
  await type("Setup time", "30");
  await type("Cycle time", "2");
  await press("Save routing");
  const operation = {
    ...{ work_center_id: "assembling", description: "Assemble", setup_minutes: "30" },
    ...{ cycle_minutes: "2", capacity: "1" },
  };
  const body = { item_id: "table", operations: [operation] };
  await waitFor(() => expect(sent).toEqual([["new routing", body, null]]));
});

it("AC-MFD-13 waiting has only a time", async () => {
  const { sent } = setUp("/routings/new?item=table");
  await type("Setup time", "30");
  await choose("Work center", "Drying");
  await waitFor(() => expect(screen.queryByLabelText("Setup time")).toBeNull());
  await type("Waiting time", "480");
  await type("What is done", "Dry");
  await press("Save routing");
  const operation = { work_center_id: "drying", description: "Dry", cycle_minutes: "480" };
  await waitFor(() => expect(sent[0]?.[1].operations).toEqual([operation]));
});

it("AC-MFD-14 operations change their place and keep who they are", async () => {
  const { sent } = setUp("/routings/routing");
  await press("Move line 1 down");
  await press("Save routing");
  await waitFor(() => expect(sent).toHaveLength(1));
  const operations = sent[0]![1].operations as Body[];
  expect(operations.map(({ id, fixed_cost }) => [id, fixed_cost])).toEqual([
    ["two", "5"],
    ["one", "5"],
  ]);
});

it("AC-MFD-28 costs that are not shown are not sent", async () => {
  const operations = ROUTING.operations.map((operation) => {
    const seen = { ...operation };
    delete seen.fixed_cost;
    delete seen.variable_cost;
    return seen;
  });
  const { sent } = setUp("/routings/routing", {
    permissions: ["items:read", "routings:read", "routings:update", "work_centers:read"],
    routing: { ...ROUTING, operations },
  });
  const [cycle] = await screen.findAllByLabelText("Cycle time");
  expect(screen.queryByLabelText("Fixed cost")).toBeNull();
  await userEvent.clear(cycle!);
  await userEvent.type(cycle!, "3");
  await press("Save routing");
  await waitFor(() => expect(sent).toHaveLength(1));
  const [first] = sent[0]![1].operations as Body[];
  expect(first).toMatchObject({ id: "one", cycle_minutes: "3" });
  expect(first).not.toHaveProperty("fixed_cost");
});

it("a copy without the right to change costs has none, and says so", async () => {
  const permissions = ["items:read", "routings:read", "routings:create", "costs:read"];
  const { sent } = setUp("/routings/new?copy=routing", { permissions });
  expect(await screen.findByText(/costs of the operations are not copied/)).toBeInTheDocument();
  await choose("Product", "A00004 Wooden table");
  await press("Save routing");
  await waitFor(() => expect(sent).toHaveLength(1));
  expect((sent[0]![1].operations as Body[])[0]).not.toHaveProperty("fixed_cost");
});

it("a routing can be seen without the right to see all work centers", async () => {
  const { backend } = setUp("/routings/routing", { permissions: ["routings:read"] });
  expect(await screen.findAllByTitle("Assembling")).toHaveLength(2);
  expect(backend.count("GET /work-centers")).toBe(0);
});

// ---- work centers

it("AC-MFD-10, 13 a work center; waiting has no rate", async () => {
  const { sent } = setUp("/work-centers");
  await press("New work center");
  await type("Name", "Painting");
  await type("Hourly rate", "80");
  await press("Save work center");
  const work = { name: "Painting", kind: "work", hourly_rate: "80" };
  await waitFor(() => expect(sent).toEqual([["new center", work, null]]));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  await press("Edit: Assembling");
  await choose("Kind", "Waiting");
  await waitFor(() => expect(screen.queryByLabelText("Hourly rate")).toBeNull());
  await press("Save work center");
  await waitFor(() => expect(sent[1]?.[1]).toEqual({ kind: "wait", hourly_rate: null }));
});

// ---- items

it("AC-ITM-25 the page of an item: how it is made, and where it is used", async () => {
  setUp("/items/table");
  const boms = within(await screen.findByRole("region", { name: "BOMs" }));
  expect(await boms.findByRole("link", { name: "Wooden table" })).toHaveAttribute(
    "href",
    "/c/a/boms/bom",
  );
  expect(boms.getByRole("button", { name: "New BOM" })).toBeInTheDocument();
  const used = within(await screen.findByRole("region", { name: "Used in" }));
  expect(used.getByRole("link", { name: "BO00001 Wooden table" })).toBeInTheDocument();
});
