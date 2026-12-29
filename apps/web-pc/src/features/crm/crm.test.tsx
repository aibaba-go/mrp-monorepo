import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { dayFromToday, fromMomentField, momentField } from "@mrp/ui";

import { ALL, ANN, Backend, cleanUp, company, open, refusal, startFresh } from "../../test/app";
import type { Customer } from "./fields";

beforeEach(startFresh);
afterEach(cleanUp);

const WORLD: Customer = {
  id: "world",
  code: "CU00001",
  name: "Furniture World",
  other_name: null,
  status: "no_contact",
  manager_id: "m-ann",
  manager_name: "Ann",
  country: "TH",
  tax_id: null,
  branch_code: null,
  phone: "02 123",
  email: null,
  website: null,
  currency: "THB",
  language: "th",
  discount: null,
  payment_days: null,
  payment_from: "invoice_date",
  next_contact_on: "2020-01-01",
  is_due: true,
  last_contact_at: null,
  notes: null,
  addresses: [],
  contacts: [{ name: "Mali", job_title: null, phone: null, email: null }],
  deleted: false,
  version: 1,
};
const ROAD = {
  kind: "shipping" as const,
  is_default: true,
  recipient: null,
  line1: "Road 1",
  line2: null,
  district: null,
  province: null,
  postcode: null,
  country: "TH",
  phone: null,
};
const TALK = {
  id: "talk",
  kind: "call",
  happened_at: "2026-12-28T03:15:20Z",
  contact_name: "Mali",
  author_kind: "member",
  author_name: "Ann",
  text: "Wants 200 tables",
  version: 3,
};

type Body = Record<string, unknown>;
const pageOf = (items: unknown[]) => ({
  items,
  page: 1,
  page_size: 50,
  total: items.length,
  more: false,
});

function setUp(
  path: string,
  options: { permissions?: string[]; customer?: Partial<Customer> } = {},
) {
  let customer: Customer = { ...WORLD, ...options.customer };
  const sent: [string, Body | undefined, string | null][] = [];
  const asked: Record<string, string>[] = [];
  const change = (body: Body = {}) =>
    (customer = { ...customer, ...body, version: customer.version + 1 });
  const note =
    (name: string, answer: (body: Body) => object) =>
    ({ body, headers }: { body: Body; headers: Headers }) => {
      sent.push([name, body, headers.get("If-Match")]);
      return answer(body);
    };
  const backend = new Backend({
    "GET /customers": ({ query }) => {
      asked.push(Object.fromEntries(query));
      const named = query.get("name");
      const listed = { ...customer, last_note: "Wants 200 tables" };
      return pageOf(named === null || named.toLowerCase() === "furniture world" ? [listed] : []);
    },
    "GET /customers/world": () => customer,
    "POST /customers": note("create", () => customer),
    "PATCH /customers/world": note("change", change),
    "GET /customer-managers": () => [
      { id: "m-ann", name: "Ann", active: true },
      { id: "m-bob", name: "Bob", active: false },
    ],
    "GET /customer-contacts": ({ query }) => {
      asked.push(Object.fromEntries(query));
      const mali = { ...WORLD.contacts[0], id: "mali", phone: "081 234 5678" };
      return pageOf([
        {
          ...mali,
          customer_id: "world",
          customer_code: "CU00001",
          customer_name: "Furniture World",
        },
      ]);
    },
    "GET /customers/world/interactions": () => pageOf([TALK]),
    "GET /inquiries": ({ query }) => {
      asked.push(Object.fromEntries(query));
      const more = { customer_name: "Furniture World", status: "new", received_on: "2026-12-01" };
      return pageOf([{ id: "tables", code: "IQ00001", title: "Oak tables", ...more }]);
    },
    "POST /customers/world/interactions": note("talk", ({ next_contact_on, status }) =>
      change({
        next_contact_on,
        ...(status ? { status } : {}),
        last_contact_at: "2026-12-29T03:15:00Z",
      }),
    ),
    "PATCH /interactions/talk": note("edit talk", () => customer),
    "DELETE /interactions/talk": note("delete talk", () => customer),
  });
  const { permissions = ALL } = options;
  backend.me = {
    ...ANN,
    companies: [company("a", "Company A", permissions, "manager")],
  };
  open(`/c/a${path}`);
  return { asked, backend, sent, others: change };
}

const press = async (name: string) => userEvent.click(await screen.findByRole("button", { name }));
const type = async (field: string, text: string) => {
  const input = await screen.findByLabelText(field);
  await userEvent.clear(input);
  if (text) await userEvent.type(input, text);
};
const dialog = async () => within(await screen.findByRole("dialog"));
const talk = async (text = "Called back") => {
  await press("Write down a contact");
  const inside = await dialog();
  await userEvent.type(inside.getByLabelText("What was said"), text);
  return inside;
};
const saveTalk = async () => {
  await press("Save contact");
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
};

it("AC-CRM-08 a new customer needs only a name", async () => {
  const { sent } = setUp("/customers/new");
  await press("Save customer");
  expect(await screen.findByText("Fill in this field.")).toBeInTheDocument();
  await type("Name", " Alley ");
  await press("Save customer");
  await waitFor(() => expect(sent).toHaveLength(1));
  // without the manager: the server takes the person who is signed in
  expect(sent[0]![1]).toEqual({
    name: "Alley",
    status: "no_contact",
    country: "TH",
    currency: "THB",
    language: "th",
    addresses: [],
    contacts: [],
  });
});

it("AC-CRM-09 says that the name is there already, and saves all the same", async () => {
  const { sent } = setUp("/customers/new");
  await type("Name", "furniture world");
  const link = await screen.findByRole("link", {
    name: "CU00001 Furniture World",
  });
  expect(link).toHaveAttribute("href", expect.stringContaining("/customers/world"));
  await press("Save customer");
  await waitFor(() => expect(sent).toHaveLength(1));
});

it("AC-CRM-12 a second default takes the first one's place", async () => {
  const { sent } = setUp("/customers/world", {
    customer: { addresses: [ROAD] },
  });
  await press("Add an address");
  const second = within(await screen.findByRole("group", { name: "Address 2" }));
  await userEvent.type(second.getByLabelText("Address"), "Gate 2");
  await userEvent.click(second.getByRole("checkbox"));
  const first = within(screen.getByRole("group", { name: "Address 1" }));
  expect(first.getByRole("checkbox")).not.toBeChecked();
  await press("Save customer");
  const addresses = [
    { ...ROAD, is_default: false },
    { ...ROAD, line1: "Gate 2" },
  ];
  await waitFor(() => expect(sent).toEqual([["change", { addresses }, '"1"']]));
});

it("AC-INQ-09 shows the inquiries of the customer, and begins another", async () => {
  const { asked } = setUp("/customers/world");
  const section = within(await screen.findByRole("region", { name: "Inquiries" }));
  const link = await section.findByRole("link", { name: "Oak tables" });
  expect(link).toHaveAttribute("href", expect.stringContaining("/inquiries/tables"));
  expect(asked).toContainEqual({ customer_id: "world", page_size: "10" });
  expect(section.getByRole("button", { name: "New inquiry" })).toBeInTheDocument();
});

it("a discount is a percentage with at most two decimals", async () => {
  const { sent } = setUp("/customers/world");
  for (const wrong of ["100.01", "5.555", "-1", "x"]) {
    await type("Usual discount", wrong);
    await press("Save customer");
    expect(await screen.findByText(/Enter a number from 0 to 100/)).toBeInTheDocument();
  }
  await type("Usual discount", "7.5");
  await press("Save customer");
  await waitFor(() => expect(sent).toEqual([["change", { discount: "7.5" }, '"1"']]));
});

it("AC-CRM-16 a call written down while the customer is being edited", async () => {
  const { sent } = setUp("/customers/world");
  await type("Notes", "Pays late");
  await talk();
  await saveTalk();
  expect(screen.getByLabelText("Notes")).toHaveValue("Pays late");
  await press("Save customer");
  await waitFor(() => expect(sent).toHaveLength(2));
  expect(sent[1]).toEqual(["change", { notes: "Pays late" }, '"2"']);
});

it("a call does not hide what somebody else has written into the same field", async () => {
  const { sent, others } = setUp("/customers/world");
  await type("Notes", "Pays late");
  others({ notes: "Pays early" });
  await talk();
  await saveTalk();
  await press("Save customer");
  await waitFor(() => expect(sent).toHaveLength(2));
  expect(sent[1]![2]).toBe('"1"'); // refused by the server, which shows both values
});

it("AC-CRM-02 a call says what comes next", async () => {
  const { sent } = setUp("/customers/world");
  const inside = await talk();
  const next = inside.getByLabelText("Next contact");
  expect(next).toHaveValue(""); // that day has come
  await userEvent.click(inside.getByRole("button", { name: "In a week" }));
  expect(next).toHaveValue(dayFromToday(7));
  await saveTalk();
  const body = {
    kind: "call",
    text: "Called back",
    contact_name: null,
    happened_at: expect.any(String) as string,
    next_contact_on: dayFromToday(7),
  };
  expect(sent).toEqual([["talk", body, null]]);
  expect(screen.getByLabelText("Next contact")).toHaveValue(dayFromToday(7));
});

it("only what was chosen in the dialog is sent; a day typed in the form stays", async () => {
  const { sent } = setUp("/customers/world");
  const day = dayFromToday(5);
  const field = await screen.findByLabelText("Next contact");
  fireEvent.change(field, { target: { value: day } });
  await talk();
  await saveTalk();
  expect(Object.keys(sent[0]![1]!)).toEqual(["kind", "text", "contact_name", "happened_at"]);
  expect(field).toHaveValue(day);
  await press("Save customer");
  await waitFor(() => expect(sent.at(-1)).toEqual(["change", { next_contact_on: day }, '"2"']));
});

it("stores the moment that the dialog shows, however long the notes take", async () => {
  const { sent } = setUp("/customers/world");
  const inside = await talk();
  const shown = (inside.getByLabelText("When") as HTMLInputElement).value;
  vi.useFakeTimers({ now: Date.now() + 45 * 60_000, toFake: ["Date"] });
  try {
    await saveTalk();
  } finally {
    vi.useRealTimers();
  }
  expect(momentField(sent[0]![1]!.happened_at as string)).toBe(shown);
});

it("somebody else has changed the entry meanwhile: both values, then mine", async () => {
  const { sent, backend } = setUp("/customers/world");
  const details = { actor: "member", name: "Bob", at: "2026-12-29T03:15:00Z" };
  const save = backend.handlers["PATCH /interactions/talk"]!;
  backend.handlers["PATCH /interactions/talk"] = (request) =>
    request.headers.get("If-Match") === '"9"'
      ? save(request)
      : refusal(409, "version_conflict", { details });
  backend.handlers["GET /interactions/talk"] = () => ({ ...TALK, kind: "visit", version: 9 });
  const row = within(await screen.findByRole("row", { name: /Wants 200 tables/ }));
  await userEvent.click(row.getByRole("button", { name: /Edit/ }));
  await userEvent.type((await dialog()).getByLabelText("What was said"), " soon");
  await press("Save contact");
  expect(
    await screen.findByRole("row", { name: "How Visit Not changed by you" }),
  ).toBeInTheDocument();
  await press("Keep mine and save");
  await waitFor(() =>
    expect(sent).toEqual([["edit talk", { text: "Wants 200 tables soon" }, '"9"']]),
  );
});

it("only a day that is over is red", async () => {
  setUp("/customers", { customer: { next_contact_on: dayFromToday(), is_due: true } });
  const today = await screen.findByText(dayFromToday());
  expect(today).not.toHaveClass("ant-typography-danger");
  cleanUp();
  await startFresh();
  setUp("/customers");
  expect(await screen.findByText("2020-01-01")).toHaveClass("ant-typography-danger");
});

it("the customers of somebody who is not active any more can be found", async () => {
  setUp("/customers");
  await userEvent.click(await screen.findByRole("combobox", { name: "Account manager" }));
  expect(await screen.findByTitle("Bob")).toBeInTheDocument();
});

it("who is not active any more gets no more customers", async () => {
  setUp("/customers/world");
  await userEvent.click(await screen.findByRole("combobox", { name: "Account manager" }));
  expect((await screen.findAllByTitle("Ann")).length).toBeGreaterThan(0);
  expect(screen.queryByTitle("Bob")).toBeNull();
});

it("a day that is still to come stays", async () => {
  const day = dayFromToday(3);
  setUp("/customers/world", {
    customer: { next_contact_on: day, is_due: false },
  });
  const inside = await talk();
  expect(inside.getByLabelText("Next contact")).toHaveValue(day);
});

it("a chosen day counts as a change: leaving asks first", async () => {
  setUp("/customers/world");
  await press("Tomorrow");
  await userEvent.click(await screen.findByRole("link", { name: "Items" }));
  expect(await screen.findByRole("button", { name: "Discard changes" })).toBeInTheDocument();
});

it("AC-CRM-15 an entry is changed and deleted with its own version", async () => {
  const { sent } = setUp("/customers/world");
  const history = within(await screen.findByRole("region", { name: "Contact history" }));
  const row = within(await history.findByRole("row", { name: /Wants 200 tables/ }));
  await userEvent.click(row.getByRole("button", { name: /Edit/ }));
  const inside = await dialog();
  expect(inside.getByLabelText("When")).toHaveValue("2026-12-28T10:15");
  await userEvent.type(inside.getByLabelText("What was said"), " soon");
  await saveTalk();
  const body = { text: "Wants 200 tables soon" };
  expect(sent).toEqual([["edit talk", body, '"3"']]); // the moment keeps its seconds
  await userEvent.click(row.getByRole("button", { name: /Delete/ }));
  await userEvent.click((await dialog()).getByRole("button", { name: "Delete" }));
  await waitFor(() => expect(sent.at(-1)![0]).toBe("delete talk"));
});

it("AC-CRM-01, 17 whom to contact today, first only one's own", async () => {
  const { asked, sent } = setUp("/customers/today");
  const row = await screen.findByRole("row", { name: /Furniture World/ });
  expect(row).toHaveTextContent("Wants 200 tables");
  expect(asked.at(-1)).toMatchObject({
    due: "true",
    mine: "true",
    sort: "next_contact_on",
  });
  await userEvent.click(screen.getByRole("combobox", { name: "Whose customers" }));
  await userEvent.click(await screen.findByTitle("Everybody's"));
  await waitFor(() => expect(asked.at(-1)).toMatchObject({ due: "true", mine: "false" }));
  await press("Done: Furniture World");
  await userEvent.type((await dialog()).getByLabelText("What was said"), "Agreed");
  await saveTalk();
  expect(sent[0]![1]).toMatchObject({ text: "Agreed" });
});

it("AC-CRM-18 the list filters by manager on the server", async () => {
  const id = "11111111-1111-4111-8111-111111111111";
  const { asked } = setUp(`/customers?manager=${id}&status=regular`);
  await screen.findByRole("link", { name: "Furniture World" });
  expect(asked.at(-1)).toMatchObject({ manager_id: id, status: "regular" });
});

it("AC-CRM-14 finds a contact and the customer", async () => {
  const { asked } = setUp("/customers/contacts");
  await userEvent.type(await screen.findByRole("searchbox"), "081 234{Enter}");
  await waitFor(() => expect(asked.at(-1)).toMatchObject({ q: "081 234" }));
  expect(await screen.findByRole("row", { name: /Mali.*Furniture World/ })).toBeInTheDocument();
});

it("AC-CRM-20 without the right there is no menu, and nothing can be written down", async () => {
  setUp("/items", { permissions: ["items:read"] });
  await screen.findByRole("link", { name: "Items" });
  expect(screen.queryByRole("link", { name: "Customers" })).toBeNull();
  cleanUp();
  await startFresh();
  setUp("/customers/world", { permissions: ["customers:read"] });
  await screen.findByRole("row", { name: /Wants 200 tables/ });
  expect(screen.queryByRole("button", { name: "Write down a contact" })).toBeNull();
});

it("days and moments are those of Thailand", () => {
  vi.useFakeTimers({ now: new Date("2027-01-30T18:00:00Z"), toFake: ["Date"] });
  try {
    expect(dayFromToday(1)).toBe("2027-02-01");
    expect(dayFromToday(0, 1)).toBe("2027-02-28"); // the 31st of a shorter month
    expect(momentField(new Date().toISOString())).toBe("2027-01-31T01:00");
    expect(fromMomentField("2027-01-31T01:00")).toBe("2027-01-31T01:00:00+07:00");
  } finally {
    vi.useRealTimers();
  }
});
