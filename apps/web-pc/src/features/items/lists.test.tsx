import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ALL, ANN, Backend, cleanUp, company, open, refusal, startFresh } from "../../test/app";

beforeEach(startFresh);
afterEach(cleanUp);

const LITRE = {
  id: "l",
  name: "l",
  conversions: [{ name: "ml", quantity: "1000" }],
  version: 3,
};
const PARTS = { id: "parts", code: "AG00001", name: "Parts", version: 2 };

function setUp(path: string, permissions = ALL) {
  const sent: [string, unknown, string | null][] = [];
  const note =
    (name: string) =>
    ({ body, headers }: { body: unknown; headers: Headers }) => {
      sent.push([name, body, headers.get("If-Match")]);
      return {};
    };
  const backend = new Backend({
    "GET /units": () => [LITRE],
    "POST /units": note("new unit"),
    "PATCH /units/l": note("unit"),
    "DELETE /units/l": () =>
      refusal(409, "in_use", { details: { users: "A00003 Varnish" } }),
    "GET /item-groups": () => [PARTS],
    "POST /item-groups": note("new group"),
    "PATCH /item-groups/parts": note("group"),
    "DELETE /item-groups/parts": note("delete group"),
    "GET /number-series": () => [
      { kind: "item", prefix: "A", width: 5, next_number: 6, example: "A00006" },
    ],
    "PATCH /number-series/item": note("numbers"),
  });
  backend.me = { ...ANN, companies: [company("a", "Company A", permissions, "manager")] };
  open(`/c/a${path}`);
  return { backend, sent };
}

const press = async (name: string) =>
  userEvent.click(await screen.findByRole("button", { name }));
const dialog = async () => within(await screen.findByRole("dialog"));

it("AC-ITM-12 adds a conversion; 0 is refused", async () => {
  const { sent } = setUp("/items/units");
  expect(await screen.findByText("1 l = 1,000 ml")).toBeInTheDocument();
  await press("Edit: l");
  await press("Add a conversion");
  const quantity = await screen.findByLabelText("Quantity 2");
  await userEvent.type(quantity, "0");
  await userEvent.type(screen.getByLabelText("Unit 2"), "cl");
  await press("Save unit");
  expect(await screen.findByText(/Enter a number above 0/)).toBeInTheDocument();
  expect(sent).toEqual([]);
  await userEvent.clear(quantity);
  await userEvent.type(quantity, "100");
  await press("Save unit");
  const conversions = [...LITRE.conversions, { name: "cl", quantity: "100" }];
  await waitFor(() => expect(sent).toEqual([["unit", { conversions }, '"3"']]));
});

it("a conversion can be taken away, and none twice", async () => {
  const { backend, sent } = setUp("/items/units");
  await press("Edit: l");
  await press("Remove conversion 1");
  const save = backend.handlers["PATCH /units/l"]!;
  backend.handlers["PATCH /units/l"] = () =>
    refusal(422, "conversion_twice", { fields: ["conversions"] });
  await press("Save unit");
  expect(await screen.findByText("Each unit can only be there once.")).toBeInTheDocument();
  backend.handlers["PATCH /units/l"] = save;
  await press("Save unit");
  await waitFor(() => expect(sent).toEqual([["unit", { conversions: [] }, '"3"']]));
});

it("AC-ITM-13 a unit in use stays, and the page says who uses it", async () => {
  setUp("/items/units");
  await press("Delete: l");
  await userEvent.click((await dialog()).getByRole("button", { name: "Delete" }));
  expect(await screen.findByText("This is still in use: A00003 Varnish.")).toBeInTheDocument();
  expect(screen.getByRole("cell", { name: "l" })).toBeInTheDocument();
});

it("groups: new, edited, deleted", async () => {
  const { sent } = setUp("/items/groups");
  await press("New group");
  await userEvent.type(await screen.findByLabelText("Name"), "Products");
  await press("Save group");
  await waitFor(() => expect(sent).toEqual([["new group", { name: "Products", code: null }, null]]));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  await press("Edit: Parts");
  await userEvent.type(await screen.findByLabelText("Name"), " 2");
  await press("Save group");
  await waitFor(() =>
    expect(sent[1]).toEqual(["group", { name: "Parts 2" }, '"2"']),
  );
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  await press("Delete: Parts");
  await userEvent.click((await dialog()).getByRole("button", { name: "Delete" }));
  await waitFor(() => expect(sent[2]?.[0]).toBe("delete group"));
});

it("the same group twice is two submissions", async () => {
  const { backend } = setUp("/items/groups");
  const keys: (string | null)[] = [];
  backend.handlers["POST /item-groups"] = ({ headers }) => {
    keys.push(headers.get("Idempotency-Key"));
    return PARTS;
  };
  for (const count of [1, 2]) {
    await press("New group");
    await userEvent.type(await screen.findByLabelText("Name"), "Parts");
    await press("Save group");
    await waitFor(() => expect(keys).toHaveLength(count));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  }
  expect(keys[0]).not.toBe(keys[1]);
});

it("AC-COM-05 somebody else has saved the unit meanwhile", async () => {
  const { backend, sent } = setUp("/items/units");
  await press("Edit: l");
  const name = await screen.findByLabelText("Name, like kg");
  await userEvent.clear(name);
  await userEvent.type(name, "litre");
  const save = backend.handlers["PATCH /units/l"]!;
  const details = { actor: "member", name: "Bob", at: "2026-12-29T03:15:00Z" };
  backend.handlers["PATCH /units/l"] = (request) =>
    request.headers.get("If-Match") === '"4"'
      ? save(request)
      : refusal(409, "version_conflict", { details });
  const theirs = [...LITRE.conversions, { name: "cl", quantity: "100" }];
  backend.handlers["GET /units"] = () => [{ ...LITRE, conversions: theirs, version: 4 }];
  await press("Save unit");
  expect(await screen.findByText(/Bob saved this at/)).toBeInTheDocument();
  expect(screen.getByRole("row", { name: /Name l litre/ })).toBeInTheDocument();
  expect(screen.getByRole("row", { name: /Conversions .*1 l = 100 cl Not changed/ })).toBeInTheDocument();
  await press("Keep mine and save");
  await waitFor(() => expect(sent).toEqual([["unit", { name: "litre" }, '"4"']]));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});

it("AC-SET-12 changes the numbers of items", async () => {
  const { sent } = setUp("/settings/numbers");
  expect(await screen.findByRole("cell", { name: "A00006" })).toBeInTheDocument();
  await press("Change: Items");
  const prefix = await screen.findByLabelText("Prefix");
  await userEvent.clear(prefix);
  await userEvent.type(prefix, "ITM-");
  const width = screen.getByLabelText("Digits");
  await userEvent.clear(width);
  await userEvent.type(width, "13");
  await press("Save numbers");
  expect(await screen.findByText("Enter a whole number from 1 to 12.")).toBeInTheDocument();
  await userEvent.clear(width);
  await userEvent.type(width, "4");
  await press("Save numbers");
  // what was not changed is not sent: numbers may have been taken meanwhile
  await waitFor(() => expect(sent).toEqual([["numbers", { prefix: "ITM-", width: 4 }, null]]));
});

it("AC-SET-13 says at the field that a number was used", async () => {
  const { backend } = setUp("/settings/numbers");
  backend.handlers["PATCH /number-series/item"] = () =>
    refusal(422, "number_used", { fields: ["next_number"] });
  await press("Change: Items");
  const next = await screen.findByLabelText("Next count");
  await userEvent.clear(next);
  await userEvent.type(next, "5");
  await press("Save numbers");
  expect(await screen.findByText(/Numbers up to here may have been used/)).toBeInTheDocument();
  expect(next).toHaveValue("5");
});

it("AC-SET-14 without the right there are no number settings", async () => {
  const { backend } = setUp("/settings/numbers", ["items:read"]);
  expect(await screen.findByText(/not have the right to open this page/)).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Numbers" })).toBeNull();
  expect(screen.getByRole("link", { name: "Items" })).toBeInTheDocument();
  expect(backend.count("GET /number-series")).toBe(0);
});

it("somebody who may only look finds no buttons", async () => {
  setUp("/items/units", ["items:read"]);
  await screen.findByRole("cell", { name: "l" });
  expect(screen.queryByRole("button", { name: /New unit|Edit|Delete/ })).toBeNull();
});
