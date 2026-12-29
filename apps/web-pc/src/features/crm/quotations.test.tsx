import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ALL, ANN, Backend, cleanUp, company, open, refusal, startFresh } from "../../test/app";
import type { Calculation, Quotation } from "./quotationFields";

beforeEach(startFresh);
afterEach(cleanUp);

const TABLE = {
  description: "Oak table",
  item_id: "oak",
  item_code: "A00009",
  item_name: "Oak table",
  item_state: "draft",
  item_source: "made",
  unit_id: "pcs",
  unit_name: "pcs",
  discount: "0",
  bom_revision: null,
  prices: [
    { id: "p100", quantity: "100", price: "10", amount: "1000", chosen: false },
    { id: "p200", quantity: "200", price: null, amount: null, chosen: false },
  ],
};
const DRAFT: Quotation = {
  id: "q",
  code: "QT00001",
  title: "Oak tables",
  customer_id: "world",
  customer_code: "CU00001",
  customer_name: "Furniture World",
  inquiry_id: "asked",
  inquiry_code: "IQ00001",
  manager_id: "m-ann",
  manager_name: "Ann",
  deleted: false,
  versions: [{ number: 1, status: "draft", sent_at: null, reject_reason: null }],
  version: 1,
  number: 1,
  status: "draft",
  is_expired: false,
  currency: "THB",
  language: "th",
  tax_rate: "7",
  discount: "5",
  valid_until: "2099-01-28",
  payment_days: 30,
  payment_from: "invoice_date",
  contact_name: "Mali",
  delivery: null,
  notes: null,
  reject_reason: null,
  sent_at: null,
  lines: [TABLE],
  totals: null,
};
const SENT: Partial<Quotation> = {
  status: "sent",
  sent_at: "2026-12-29T03:15:00Z",
  versions: [{ number: 1, status: "sent", sent_at: "2026-12-29T03:15:00Z", reject_reason: null }],
};

type Body = Record<string, unknown>;
const pageOf = (items: unknown[]) => ({
  items,
  page: 1,
  page_size: 50,
  total: items.length,
  more: false,
});

/** Costs 14.5 and proposes 20.3 for everything. */
const answer = (body: { markup: string | null; lines: { prices: Body[] }[] }): Calculation => ({
  lines: body.lines.map(({ prices }) => ({
    prices: prices.map(({ price }) => ({
      amount: price ? "1234.5" : null,
      unit_cost: "14.5",
      cost_complete: true,
      without_routing: false,
      lead_time_days: 9,
      lead_time_complete: true,
      margin: price ? "28.6" : null,
      suggested: body.markup ? "20.3" : null,
    })),
  })),
  totals: { lines_total: "100", discount: "5", net: "95", tax: "6.65", gross: "101.65" },
  rate_missing: false,
});

function setUp(
  path: string,
  options: { permissions?: string[]; quotation?: Partial<Quotation> } = {},
) {
  let quotation: Quotation = { ...DRAFT, ...options.quotation };
  const sent: [string, Body | undefined, string | null][] = [];
  const asked: Record<string, string>[] = [];
  const calculated: Body[] = [];
  const note =
    (name: string, change: (body: Body) => Partial<Quotation>) =>
    ({ body, headers }: { body: Body; headers: Headers }) => {
      sent.push([name, body, headers.get("If-Match")]);
      quotation = { ...quotation, ...change(body), version: quotation.version + 1 };
      return quotation;
    };
  const listed = { gross: "101.65", ...quotation };
  const backend = new Backend({
    "GET /quotations": ({ query }) => {
      asked.push(Object.fromEntries(query));
      return pageOf([listed]);
    },
    "GET /quotations/q": () => quotation,
    "GET /quotations/q/versions/1": () => ({ ...DRAFT, ...SENT, status: "replaced", notes: "Old" }),
    "POST /quotations": note("create", () => ({})),
    "PATCH /quotations/q": note("change", () => ({})),
    "POST /quotations/calculate": ({ body }: { body: never }) => {
      calculated.push(body);
      return answer(body);
    },
    "POST /quotations/q/send": note("send", () => SENT),
    "POST /quotations/q/accept": note("accept", () => ({ status: "accepted" })),
    "POST /quotations/q/reject": note("reject", () => ({ status: "rejected" })),
    "POST /quotations/q/reopen": note("reopen", () => ({ status: "sent" })),
    "POST /quotations/q/versions": note("version", () => ({ status: "draft", number: 2 })),
    "DELETE /quotations/q/draft": note("discard", () => ({ status: "sent", number: 1 })),
    "GET /customers": () => pageOf([{ id: "world", code: "CU00001", name: "Furniture World" }]),
    "GET /customers/world": () => ({ id: "world", contacts: [{ name: "Mali" }] }),
    "GET /customer-managers": () => [{ id: "m-ann", name: "Ann", active: true }],
    "GET /units": () => [
      { id: "kg", name: "kg", conversions: [], version: 1 },
      { id: "pcs", name: "pcs", conversions: [], version: 1 },
    ],
    "GET /boms": () => pageOf([]),
    "GET /company-settings": () => ({ tax_rate: "7", quotation_days: 30, version: 0 }),
    "PATCH /company-settings": ({ body, headers }: { body: Body; headers: Headers }) => {
      sent.push(["settings", body, headers.get("If-Match")]);
      return { tax_rate: "10", quotation_days: 30, version: 1 };
    },
  });
  const { permissions = ALL } = options;
  backend.me = { ...ANN, companies: [company("a", "Company A", permissions, "manager")] };
  open(`/c/a${path}`);
  return { asked, backend, calculated, sent };
}

const press = async (name: string) => userEvent.click(await screen.findByRole("button", { name }));
const type = async (field: string, text: string) => {
  const input = await screen.findByLabelText(field);
  await userEvent.clear(input);
  if (text) await userEvent.type(input, text);
};
const dialog = async () => within(await screen.findByRole("dialog"));

it("AC-INQ-16 shows the sums of what is being typed, from the server", async () => {
  const { calculated } = setUp("/quotations/q");
  await type("Price 2", "9.50");
  await waitFor(() => expect(calculated.at(-1)).toBeDefined());
  await waitFor(() =>
    expect(calculated.at(-1)).toEqual({
      currency: "THB",
      discount: "5",
      tax_rate: "7",
      markup: null,
      lines: [
        {
          item_id: "oak",
          discount: "0",
          prices: [
            { quantity: "100", price: "10" },
            { quantity: "200", price: "9.5" },
          ],
        },
      ],
    }),
  );
  expect(await screen.findByText("101.65 THB")).toBeInTheDocument();
  expect((await screen.findAllByText("1,234.50 THB")).length).toBe(2);
});

it("asks nothing while there is something that is no number", async () => {
  const { calculated } = setUp("/quotations/q");
  await screen.findByText("101.65 THB");
  const before = calculated.length;
  await type("Quantity 1", "1,5");
  await waitFor(() => expect(screen.queryByText("101.65 THB")).toBeNull());
  await new Promise((done) => setTimeout(done, 400));
  expect(
    calculated
      .slice(before)
      .map((one) => JSON.stringify(one))
      .join(),
  ).not.toContain("1,5");
  await press("Save quotation");
  expect(await screen.findByText(/^Enter a number above 0/)).toBeInTheDocument();
});

it("AC-INQ-15 only what was changed is sent", async () => {
  const { sent } = setUp("/quotations/q");
  await type("Price 2", "9.50");
  await type("Discount on everything", "");
  await press("Save quotation");
  await waitFor(() => expect(sent).toHaveLength(1));
  const prices = [
    { quantity: "100", price: "10" },
    { quantity: "200", price: "9.5" },
  ];
  const line = { description: "Oak table", item_id: "oak", unit_id: "pcs", discount: "0", prices };
  expect(sent[0]).toEqual(["change", { discount: "0", lines: [line] }, '"1"']);
});

it("AC-INQ-15 somebody else has changed a price meanwhile: both are shown", async () => {
  const { backend } = setUp("/quotations/q");
  await type("Price 2", "9");
  const details = { actor: "member", name: "Bob", at: "2026-12-29T03:15:00Z" };
  backend.handlers["PATCH /quotations/q"] = () => refusal(409, "version_conflict", { details });
  const theirs = { ...TABLE, prices: [{ ...TABLE.prices[0]!, price: "8" }, TABLE.prices[1]!] };
  backend.handlers["GET /quotations/q"] = () => ({ ...DRAFT, lines: [theirs], version: 9 });
  await press("Save quotation");
  const row = await screen.findByRole("row", { name: /What is offered/ });
  expect(row).toHaveTextContent("Oak table (A00009): 100 × 8.00 / 200 × ? pcs");
  expect(row).toHaveTextContent("Oak table (A00009): 100 × 10.00 / 200 × 9.00 pcs");
});

it("AC-INQ-19 proposed prices are taken over, and count as a change", async () => {
  const { sent } = setUp("/quotations/q");
  expect((await screen.findAllByText(/Costs 14.50 THB each · margin 28.6 %/)).length).toBe(1);
  expect(screen.getByRole("button", { name: "Use proposed prices" })).toBeDisabled();
  await type("Markup on costs", "40");
  expect((await screen.findAllByText(/proposed 20.30/)).length).toBe(2);
  const use = screen.getByRole("button", { name: "Use proposed prices" });
  await waitFor(() => expect(use).toBeEnabled());
  await userEvent.click(use);
  expect(screen.getByLabelText("Price 1")).toHaveValue("20.3");
  expect(screen.getByRole("button", { name: "Mark as sent" })).toBeDisabled();
  await press("Save quotation");
  await waitFor(() => expect(sent).toHaveLength(1));
  const [line] = sent[0]![1]!.lines as { prices: Body[] }[];
  expect(line!.prices.map(({ price }) => price)).toEqual(["20.3", "20.3"]);
});

it("AC-INQ-19 an answer to an earlier question is not taken over", async () => {
  const { backend } = setUp("/quotations/q");
  await type("Markup on costs", "40");
  await screen.findAllByText(/proposed 20.30/);
  const use = screen.getByRole("button", { name: "Use proposed prices" });
  await waitFor(() => expect(use).toBeEnabled());
  backend.handlers["POST /quotations/calculate"] = () => new Promise(() => undefined);
  await type("Markup on costs", "60");
  expect(screen.getAllByText(/proposed 20.30/).length).toBe(2);
  expect(use).toBeDisabled();
});

it("AC-INQ-20 without the right to see costs nothing is said about them", async () => {
  const permissions = ALL.filter((one) => !one.startsWith("costs:"));
  const { backend } = setUp("/quotations/q", { permissions });
  backend.handlers["POST /quotations/calculate"] = () => ({
    lines: [{ prices: [{ amount: "1000" }, { amount: null }] }],
    totals: null,
  });
  expect(await screen.findByText("1,000.00 THB")).toBeInTheDocument();
  expect(screen.queryByText(/[Cc]osts/)).toBeNull();
  expect(screen.queryByLabelText("Markup on costs")).toBeNull();
});

it("AC-INQ-12, 23 is marked as sent; a missing price is said", async () => {
  const { backend, sent } = setUp("/quotations/q");
  const send = backend.handlers["POST /quotations/q/send"]!;
  backend.handlers["POST /quotations/q/send"] = () =>
    refusal(409, "prices_missing", { fields: ["lines"] });
  await press("Mark as sent");
  const inside = await dialog();
  await userEvent.click(inside.getByRole("button", { name: "Mark as sent" }));
  expect(await inside.findByText(/has no price yet/)).toBeInTheDocument();
  backend.handlers["POST /quotations/q/send"] = send;
  await userEvent.click(inside.getByRole("button", { name: "Mark as sent" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(sent).toEqual([["send", undefined, '"1"']]);
  // from now on it is only to be read
  expect(screen.queryByRole("button", { name: "Save quotation" })).toBeNull();
  expect(screen.queryByLabelText("Price 1")).toBeNull();
  expect(screen.getByText("Sent")).toBeInTheDocument();
});

it("AC-INQ-24 one of several quantities is accepted", async () => {
  const { sent } = setUp("/quotations/q", { quotation: SENT });
  await press("Accepted");
  const inside = await dialog();
  await userEvent.click(inside.getByRole("button", { name: "Accepted" }));
  expect(await inside.findByText("Choose a quantity.")).toBeInTheDocument();
  await userEvent.click(inside.getByRole("radio", { name: /^200 pcs/ }));
  await userEvent.click(inside.getByRole("button", { name: "Accepted" }));
  await waitFor(() => expect(sent).toEqual([["accept", { chosen: ["p200"] }, '"1"']]));
  await press("Take back");
  await waitFor(() => expect(sent.at(-1)).toEqual(["reopen", undefined, '"2"']));
});

it("is not accepted for a reason", async () => {
  const { sent } = setUp("/quotations/q", { quotation: SENT });
  await press("Not accepted");
  const inside = await dialog();
  await userEvent.click(inside.getByRole("button", { name: "Save" }));
  expect(await inside.findByText("Fill in this field.")).toBeInTheDocument();
  await userEvent.type(inside.getByLabelText("Why it was not accepted"), "Too expensive");
  await userEvent.click(inside.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(sent).toEqual([["reject", { reason: "Too expensive" }, '"1"']]));
});

it("AC-INQ-22 a new version, what was there before, and giving it up", async () => {
  const versions: Quotation["versions"] = [
    { number: 2, status: "draft", sent_at: null, reject_reason: null },
    { number: 1, status: "sent", sent_at: "2026-12-29T03:15:00Z", reject_reason: null },
  ];
  const { sent } = setUp("/quotations/q", { quotation: { ...SENT, versions } });
  await press("New version");
  await waitFor(() => expect(sent).toEqual([["version", undefined, '"1"']]));
  expect(await screen.findByLabelText("Price 1")).toBeInTheDocument();
  await press("Version 1");
  expect(await (await dialog()).findByText("Old")).toBeInTheDocument();
  await userEvent.click((await dialog()).getAllByRole("button", { name: "Close" })[0]!);
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  await press("Give up draft");
  await userEvent.click((await dialog()).getByRole("button", { name: "Give up draft" }));
  await waitFor(() => expect(sent.at(-1)).toEqual(["discard", undefined, '"2"']));
});

it("a state that somebody else has changed shows as a conflict", async () => {
  const { backend } = setUp("/quotations/q", { quotation: SENT });
  const details = { actor: "member", name: "Bob", at: "2026-12-29T03:15:00Z" };
  backend.handlers["POST /quotations/q/versions"] = () =>
    refusal(409, "version_conflict", { details });
  await press("New version");
  expect(await screen.findByText(/Bob/)).toBeInTheDocument();
});

it("a conflict takes the place of the question that led to it", async () => {
  const { backend } = setUp("/quotations/q");
  const details = { actor: "member", name: "Bob", at: "2026-12-29T03:15:00Z" };
  backend.handlers["POST /quotations/q/send"] = () => refusal(409, "version_conflict", { details });
  await press("Mark as sent");
  await userEvent.click((await dialog()).getByRole("button", { name: "Mark as sent" }));
  expect(await screen.findByText(/Bob/)).toBeInTheDocument();
  await waitFor(() => expect(screen.getAllByRole("dialog")).toHaveLength(1));
});

it("AC-INQ-25 the list shows what is expired, and begins a quotation", async () => {
  const { asked, sent } = setUp("/quotations?status=sent&sort=valid_until", {
    quotation: { ...SENT, is_expired: true },
  });
  const row = await screen.findByRole("row", { name: /Oak tables/ });
  expect(row).toHaveTextContent("Sent Expired");
  expect(row).toHaveTextContent("101.65 THB");
  expect(asked.at(-1)).toMatchObject({ status: "sent", sort: "valid_until" });
  await press("New quotation");
  const inside = await dialog();
  await userEvent.click(inside.getByRole("combobox", { name: "Customer" }));
  await userEvent.click(await screen.findByTitle("CU00001 Furniture World"));
  await userEvent.type(inside.getByLabelText("Title"), "Chairs");
  await userEvent.click(inside.getByRole("button", { name: "Begin quotation" }));
  await waitFor(() =>
    expect(sent).toEqual([["create", { customer_id: "world", title: "Chairs" }, null]]),
  );
  expect(await screen.findByRole("heading", { name: "QT00001 Oak tables" })).toBeInTheDocument();
});

it("AC-INQ-28 without the right there is no menu", async () => {
  setUp("/units", { permissions: ["items:read", "inquiries:read"] });
  await screen.findByRole("link", { name: "Inquiries" });
  expect(screen.queryByRole("link", { name: "Quotations" })).toBeNull();
});

it("AC-SET-15 the tax of new documents", async () => {
  const { sent } = setUp("/settings/company");
  expect(await screen.findByText("7 %")).toBeInTheDocument();
  await press("Edit: New documents");
  const inside = await dialog();
  const days = inside.getByLabelText("A quotation is valid for");
  fireEvent.change(days, { target: { value: "0" } });
  await userEvent.click(inside.getByRole("button", { name: "Save settings" }));
  expect(await inside.findByText("Enter a whole number from 1 to 365.")).toBeInTheDocument();
  fireEvent.change(days, { target: { value: "30" } });
  fireEvent.change(inside.getByLabelText("Tax for customers in Thailand"), {
    target: { value: "10.0" },
  });
  await userEvent.click(inside.getByRole("button", { name: "Save settings" }));
  await waitFor(() => expect(sent).toEqual([["settings", { tax_rate: "10" }, '"0"']]));
});

it("AC-SET-16, 17 about the company, with a logo", async () => {
  const { sent } = setUp("/settings/company");
  await press("Edit: About the company");
  const inside = await dialog();
  await userEvent.type(inside.getByLabelText("Name in Thai"), " บริษัท ");
  const input = inside.getByLabelText("Choose a logo");
  fireEvent.change(input, {
    target: { files: [new File(["x"], "a.svg", { type: "image/svg+xml" })] },
  });
  expect(await inside.findByRole("alert")).toHaveTextContent("PNG or JPG, at most 2 MB");
  fireEvent.change(input, { target: { files: [new File(["x"], "a.png", { type: "image/png" })] } });
  expect(await inside.findByRole("img", { name: "Logo" })).toBeInTheDocument();
  await userEvent.click(inside.getByRole("button", { name: "Save settings" }));
  const body = { name_th: "บริษัท", logo: "data:image/png;base64,eA==" };
  await waitFor(() => expect(sent).toEqual([["settings", body, '"0"']]));
});

it("AC-DOC-10 saves the paper of a version", async () => {
  const { backend } = setUp("/quotations/q", { quotation: SENT });
  const saved: string[] = [];
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
    this: HTMLAnchorElement,
  ) {
    saved.push(`${this.download} ${this.href}`);
  });
  vi.stubGlobal(
    "URL",
    Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined }),
  );
  backend.handlers["GET /quotations/q/versions/1/document"] = () =>
    new Response("%PDF-", {
      headers: {
        "Content-Type": "application/pdf",
        "Content-Disposition": 'inline; filename="QT00001-v1.pdf"',
      },
    });
  await press("PDF");
  await waitFor(() => expect(saved).toEqual(["QT00001-v1.pdf blob:x"]));
  backend.handlers["GET /quotations/q/versions/1/document"] = () => refusal(503, "pdf_unavailable");
  await press("PDF");
  expect(await screen.findByText(/PDF files cannot be made here/)).toBeInTheDocument();
  click.mockRestore();
});
