import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ALL, ANN, Backend, cleanUp, company, open, refusal, startFresh } from "../../test/app";
import type { Item } from "./fields";

beforeEach(startFresh);
afterEach(cleanUp);

const TABLE: Item = {
  id: "table",
  code: "A00004",
  name: "Wooden table",
  group_id: "gen",
  group_name: "General",
  unit_id: "pcs",
  unit_name: "pcs",
  source: "made",
  state: "active",
  is_stocked: true,
  is_sellable: true,
  separate_order: false,
  selling_price: "70",
  reorder_point: "5",
  min_production_quantity: "10",
  barcode: "TBL-01",
  notes: null,
  deleted: false,
  version: 1,
};
const GROUPS = [{ id: "gen", code: "GEN", name: "General", version: 1 }];
const UNITS = ["l", "pcs"].map((name) => ({ id: name, name, conversions: [], version: 1 }));

type Body = Record<string, unknown>;

function setUp(path: string, options: { item?: Partial<Item>; permissions?: string[] } = {}) {
  const { permissions = ALL } = options;
  let item: Item = { ...TABLE, ...options.item };
  if (!permissions.includes("prices:read")) delete item.selling_price;
  const sent: [string, Body | undefined, string | null][] = [];
  const asked: Body[] = [];
  const save = (name: string, change: (body: Body) => Partial<Item>) =>
    ({ body, headers }: { body: Body; headers: Headers }) => {
      sent.push([name, body, headers.get("If-Match")]);
      item = { ...item, ...change(body), version: item.version + 1 };
      return item;
    };
  const backend = new Backend({
    "GET /items": ({ query }) => {
      asked.push(Object.fromEntries(query));
      const items = item.deleted === (query.get("deleted") === "true") ? [item] : [];
      return { items, page: 1, page_size: 50, total: items.length, more: false };
    },
    "GET /items/table": () => item,
    "GET /items/new-id": () => item,
    "GET /item-groups": () => GROUPS,
    "GET /units": () => UNITS,
    "POST /items": save("create", (body) => ({ id: "new-id", code: "A00006", version: 0, ...body })),
    "PATCH /items/table": save("change", (body) => body),
    "DELETE /items/table": (request) => {
      save("delete", () => ({ deleted: true }))(request);
    },
    "POST /items/table/restore": save("restore", () => ({ deleted: false })),
  });
  backend.me = { ...ANN, companies: [company("a", "Company A", permissions, "manager")] };
  const app = open(`/c/a${path}`);
  const change = (theirs: Partial<Item>) =>
    (item = { ...item, ...theirs, version: item.version + 1 });
  return { app, asked, backend, change, sent };
}

const press = async (name: string) =>
  userEvent.click(await screen.findByRole("button", { name }));
const choose = async (field: string, option: string) => {
  await userEvent.click(await screen.findByRole("combobox", { name: field }));
  await userEvent.click(await screen.findByTitle(option));
};
const type = async (field: string, text: string) => {
  const input = await screen.findByLabelText(field);
  await userEvent.clear(input);
  if (text) await userEvent.type(input, text);
};

describe("a new item", () => {
  it("AC-ITM-02, 14 needs only name, group and unit", async () => {
    const { app, sent } = setUp("/items");
    await press("New item");
    await screen.findByRole("heading", { name: "New item" });
    await type("Name", " Chair ");
    await choose("Unit", "pcs"); // the only group is chosen already
    await press("Save item");
    await waitFor(() => expect(app.at()).toBe("/c/a/items/new-id"));
    expect(await screen.findByRole("heading", { name: "A00006 Chair" })).toBeInTheDocument();
    expect(screen.getByText("The item is saved.")).toBeInTheDocument();
    const choices = { source: "made", is_stocked: true, is_sellable: true, separate_order: false };
    const body = { name: "Chair", group_id: "gen", unit_id: "pcs", state: "active", ...choices };
    expect(sent).toEqual([["create", body, null]]);
  });

  it("AC-ITM-03 says what is missing, and sends nothing", async () => {
    const { sent } = setUp("/items/new");
    await screen.findByLabelText("Name");
    await press("Save item");
    // and the unit
    await waitFor(() => expect(screen.getAllByText("Fill in this field.")).toHaveLength(2));
    expect(sent).toEqual([]);
  });

  it("AC-ITM-18 as a copy: all but number and barcode", async () => {
    const { sent } = setUp("/items/table");
    await press("Copy");
    await screen.findByRole("heading", { name: "New item" });
    expect(screen.getByLabelText("Selling price")).toHaveValue("70");
    expect(screen.getByLabelText("Number")).toHaveValue("");
    expect(screen.getByLabelText("Barcode")).toHaveValue("");
    await type("Name", "Small table");
    await press("Save item");
    await waitFor(() => expect(sent).toHaveLength(1));
    const [, body] = sent[0]!;
    expect(body).toMatchObject({ name: "Small table", selling_price: "70", reorder_point: "5" });
    expect(body).not.toHaveProperty("code");
    expect(body).not.toHaveProperty("barcode");
  });

  it("AC-ITM-11 as a draft, which becomes active later", async () => {
    const { sent } = setUp("/items/new");
    await type("Name", "Idea");
    await choose("Unit", "pcs");
    await userEvent.click(screen.getByLabelText("Create as a draft"));
    await press("Save item");
    await screen.findByRole("heading", { name: "A00006 Idea" });
    expect(sent[0]![1]).toMatchObject({ state: "draft" });
    expect(screen.getByText("Draft")).toBeInTheDocument();
  });
});

describe("an item", () => {
  it("AC-ITM-11 a draft becomes active, and never a draft again", async () => {
    const { sent } = setUp("/items/table", { item: { state: "draft" } });
    await type("Name", "Table 2");
    expect(screen.getByRole("button", { name: "Make active" })).toBeDisabled();
    await type("Name", "Wooden table");
    await press("Make active");
    const dialog = within(await screen.findByRole("dialog"));
    await userEvent.click(dialog.getByRole("button", { name: "Make active" }));
    await waitFor(() => expect(screen.queryByText("Draft")).toBeNull());
    expect(sent).toEqual([["change", { state: "active" }, '"1"']]);
    expect(screen.queryByRole("button", { name: "Make active" })).toBeNull();
  });

  it("AC-ITM-07 at most 4 decimals", async () => {
    const { sent } = setUp("/items/table");
    for (const wrong of ["70.12345", "-1", "1,5", "abc"]) {
      await type("Selling price", wrong);
      await press("Save item");
      expect(await screen.findByText(/at most 4 decimals/)).toBeInTheDocument();
    }
    expect(sent).toEqual([]);
  });

  it("AC-ITM-09 sends numbers as they were typed, and only what changed", async () => {
    const { sent } = setUp("/items/table");
    await type("Selling price", "1234567890.1234");
    await type("Reorder point", "");
    await press("Save item");
    await waitFor(() => expect(sent).toHaveLength(1));
    const body = { selling_price: "1234567890.1234", reorder_point: null };
    expect(sent[0]).toEqual(["change", body, '"1"']);
    await waitFor(() =>
      expect(screen.getByLabelText("Selling price")).toHaveValue("1234567890.1234"),
    );
    // the page stays, and the next change is based on what was saved
    await type("Name", "Oak table");
    await press("Save item");
    await waitFor(() => expect(sent[1]).toEqual(["change", { name: "Oak table" }, '"2"']));
    expect(await screen.findByRole("heading", { name: "A00004 Oak table" })).toBeInTheDocument();
  });

  it("AC-ITM-10 shows only the fields that such an item has", async () => {
    const { sent } = setUp("/items/table");
    await choose("Source", "Purchased");
    await userEvent.click(screen.getByLabelText("Kept in stock"));
    expect(screen.queryByLabelText("Smallest production quantity")).toBeNull();
    expect(screen.queryByLabelText(/production order of its own/)).toBeNull();
    expect(screen.queryByLabelText("Reorder point")).toBeNull();
    await press("Save item");
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0]![1]).toEqual({ source: "purchased", is_stocked: false });
  });

  it("AC-ITM-15, 17 a refused barcode stands at its field", async () => {
    const { backend } = setUp("/items/table");
    backend.handlers["PATCH /items/table"] = () =>
      refusal(409, "barcode_taken", { fields: ["barcode"], details: { item: "A00007 Chair" } });
    await type("Barcode", "CH-1");
    await press("Save item");
    expect(await screen.findByText("A00007 Chair has this barcode already.")).toBeInTheDocument();
    backend.handlers["PATCH /items/table"] = () =>
      refusal(422, "barcode_check_digit", { fields: ["barcode"] });
    await press("Save item");
    expect(await screen.findByText(/last digit of this barcode/)).toBeInTheDocument();
    expect(screen.getByLabelText("Barcode")).toHaveValue("CH-1");
  });

  it("AC-ITM-16, AC-COM-06 deletes and restores", async () => {
    const { app, sent, asked } = setUp("/items/table");
    await press("Delete item");
    const dialog = within(await screen.findByRole("dialog"));
    expect(dialog.getByText("Delete Wooden table?")).toBeInTheDocument();
    await userEvent.click(dialog.getByRole("button", { name: "Delete item" }));
    await waitFor(() => expect(app.at()).toBe("/c/a/items"));
    expect(await screen.findByText("There are no items yet")).toBeInTheDocument();
    await choose("State", "Deleted");
    await userEvent.click(await screen.findByRole("link", { name: "Wooden table" }));
    expect(asked.at(-1)).toMatchObject({ deleted: "true" });
    expect(await screen.findByText(/This item was deleted/)).toBeInTheDocument();
    expect(screen.getByLabelText("Name")).toBeDisabled();
    await press("Restore");
    await waitFor(() => expect(screen.queryByText(/This item was deleted/)).toBeNull());
    expect(screen.getByLabelText("Name")).toBeEnabled();
    expect(sent.map(([name, , version]) => [name, version])).toEqual([
      ["delete", '"1"'],
      ["restore", '"2"'],
    ]);
  });

  it("AC-COM-40 without the right to delete there is no way to restore", async () => {
    const permissions = ALL.filter((permission) => permission !== "items:delete");
    setUp("/items/table", { item: { deleted: true }, permissions });
    expect(await screen.findByText(/This item was deleted/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Restore" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Save item" })).toBeNull();
    expect(screen.getByLabelText("Name")).toBeDisabled();
  });

  it("AC-COM-05 somebody else has saved it meanwhile", async () => {
    const { backend, change, sent } = setUp("/items/table");
    await type("Name", "Oak table");
    change({ reorder_point: "8", is_sellable: false });
    const save = backend.handlers["PATCH /items/table"]!;
    backend.handlers["PATCH /items/table"] = (request) =>
      request.headers.get("If-Match") === '"2"'
        ? save(request)
        : refusal(409, "version_conflict", {
            details: { actor: "member", name: "Bob", at: "2026-12-29T03:15:00Z" },
          });
    await press("Save item");
    const dialog = within(await screen.findByRole("dialog"));
    expect(dialog.getByRole("row", { name: /Name Wooden table Oak table/ })).toBeInTheDocument();
    expect(dialog.getByRole("row", { name: /Reorder point 8 Not changed/ })).toBeInTheDocument();
    expect(dialog.getByRole("row", { name: /Can be sold No Not changed/ })).toBeInTheDocument();
    await userEvent.click(dialog.getByRole("button", { name: "Keep mine and save" }));
    await screen.findByRole("heading", { name: "A00004 Oak table" });
    expect(sent).toEqual([["change", { name: "Oak table" }, '"2"']]);
    expect(screen.getByLabelText("Reorder point")).toHaveValue("8");
  });

  it("deleted while it was being edited: what was typed stays", async () => {
    const { backend, change } = setUp("/items/table");
    await type("Name", "Oak table");
    const save = backend.handlers["PATCH /items/table"]!;
    backend.handlers["PATCH /items/table"] = () => refusal(409, "record_deleted");
    change({ deleted: true });
    await press("Save item");
    expect(await screen.findByText("Somebody has deleted this meanwhile.")).toBeInTheDocument();
    await press("Restore");
    await waitFor(() => expect(screen.getByLabelText("Name")).toBeEnabled());
    expect(screen.getByLabelText("Name")).toHaveValue("Oak table");
    backend.handlers["PATCH /items/table"] = save;
    await press("Save item");
    expect(await screen.findByRole("heading", { name: "A00004 Oak table" })).toBeInTheDocument();
  });

  it("restoring does not undo what others changed before they deleted it", async () => {
    const { backend, change, sent } = setUp("/items/table");
    await type("Name", "Oak table");
    const save = backend.handlers["PATCH /items/table"]!;
    backend.handlers["PATCH /items/table"] = () => refusal(409, "record_deleted");
    change({ deleted: true, reorder_point: "8" });
    await press("Save item");
    await press("Restore");
    await waitFor(() => expect(screen.getByLabelText("Reorder point")).toHaveValue("8"));
    backend.handlers["PATCH /items/table"] = save;
    await press("Save item");
    await waitFor(() => expect(sent).toHaveLength(2));
    expect(sent[1]![1]).toEqual({ name: "Oak table" });
  });

  it("what is typed while the item is being saved stays", async () => {
    const { backend, sent } = setUp("/items/table");
    const save = backend.handlers["PATCH /items/table"]!;
    let finish = () => {};
    const answered = new Promise<void>((done) => (finish = done));
    backend.handlers["PATCH /items/table"] = async (request) => {
      await answered;
      return save(request);
    };
    await type("Name", "Oak table");
    await press("Save item");
    await type("Notes", "For the garden");
    await act(async () => finish());
    await screen.findByRole("heading", { name: "A00004 Oak table" });
    expect(screen.getByLabelText("Notes")).toHaveValue("For the garden");
    await press("Save item");
    await waitFor(() => expect(sent[1]?.[1]).toEqual({ notes: "For the garden" }));
  });

  it("a field that was hidden and is back still counts as changed", async () => {
    const { app } = setUp("/items/table");
    await type("Reorder point", "8");
    await userEvent.click(screen.getByLabelText("Kept in stock"));
    await userEvent.click(screen.getByLabelText("Kept in stock"));
    expect(screen.getByLabelText("Reorder point")).toHaveValue("8");
    await userEvent.click(screen.getByRole("link", { name: "Units" }));
    await press("Keep editing");
    expect(app.at()).toBe("/c/a/items/table");
  });

  it("AC-COM-30 asks before changes are lost, also after an earlier save", async () => {
    const { app } = setUp("/items/table");
    await type("Name", "Oak table");
    await press("Save item");
    await screen.findByRole("heading", { name: "A00004 Oak table" });
    await type("Name", "Pine table");
    await userEvent.click(screen.getByRole("link", { name: "Units" }));
    await press("Keep editing");
    expect(app.at()).toBe("/c/a/items/table");
    await type("Name", "Oak table"); // as it was: nothing to lose
    await userEvent.click(screen.getByRole("link", { name: "Units" }));
    await waitFor(() => expect(app.at()).toBe("/c/a/items/units"));
  });

  it("shows what was changed since it was read before", async () => {
    const { app, change } = setUp("/items/table");
    await screen.findByLabelText("Name");
    await act(() => app.goTo("/c/a/items"));
    change({ name: "Oak table" });
    await act(() => app.goTo("/c/a/items/table"));
    expect(await screen.findByLabelText("Name")).toHaveValue("Oak table");
  });
});

describe("AC-ITM-21 without the right to see prices", () => {
  const permissions = ["items:read", "items:update"];

  it("there is no price in the list and on the page", async () => {
    const { app, asked } = setUp("/items?sort=-selling_price", { permissions });
    await userEvent.click(await screen.findByRole("link", { name: "Wooden table" }));
    expect(asked[0]).toEqual({ page: "1" }); // the order of an address of somebody else
    await screen.findByLabelText("Name");
    expect(screen.queryByLabelText("Selling price")).toBeNull();
    await act(() => app.goTo("/c/a/items"));
    expect(await screen.findByRole("columnheader", { name: "Reorder point" })).toBeInTheDocument();
    expect(screen.queryByRole("columnheader", { name: /Selling price/ })).toBeNull();
    expect(screen.queryByRole("button", { name: "New item" })).toBeNull();
  });

  it("AC-ITM-22 other changes do not mention the price", async () => {
    const { sent } = setUp("/items/table", { permissions });
    await type("Name", "Oak table");
    await press("Save item");
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0]![1]).toEqual({ name: "Oak table" });
  });

  it("somebody who may only see prices cannot change them", async () => {
    setUp("/items/table", { permissions: [...permissions, "prices:read"] });
    expect(await screen.findByLabelText("Selling price")).toBeDisabled();
    expect(screen.getByLabelText("Name")).toBeEnabled();
  });
});

it("AC-ITM-19 searches, filters and sorts on the server", async () => {
  const { app, asked } = setUp("/items?state=toString");
  const row = await screen.findByRole("row", { name: /Wooden table/ });
  expect(row).toHaveTextContent("A00004Wooden tableGeneralpcsMade here570.00");
  await choose("Source", "Purchased");
  await choose("Group", "General");
  await userEvent.type(screen.getByRole("searchbox"), "Table && -leg{Enter}");
  await userEvent.click(screen.getByRole("columnheader", { name: "Name" }));
  await userEvent.click(screen.getByRole("columnheader", { name: "Name" }));
  const wanted = { page: "1", source: "purchased", q: "Table && -leg", sort: "-name" };
  await waitFor(() => expect(asked.at(-1)).toEqual(wanted)); // "gen" is no ID of the real server
  expect(app.address()).toContain("group_id=gen");
  await press("Clear filters");
  await waitFor(() => expect(asked.at(-1)).toEqual({ page: "1", sort: "-name" }));
});
