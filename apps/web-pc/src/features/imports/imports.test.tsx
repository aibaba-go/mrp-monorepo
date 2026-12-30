import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ALL, ANN, Backend, cleanUp, company, open, refusal, startFresh } from "../../test/app";

beforeEach(startFresh);
afterEach(cleanUp);

const COLUMNS = [
  { key: "code", title: "Number", required: false },
  { key: "name", title: "Name", required: true },
  { key: "unit", title: "Unit", required: true },
  { key: "selling_price", title: "Selling price", required: false },
];
const JOB = {
  id: "job",
  kind: "items",
  file_name: "items.xlsx",
  sheet: "Sheet1",
  header: ["Name", "Unit", "Cost"],
  first_rows: [["Table", "pcs", "abc"]],
  mapping: ["name", "unit", null] as (string | null)[],
  create_missing: false,
  phase: "new",
  groups: 2,
  position: 0,
  counts: { open: 2 } as Record<string, number>,
  warnings: 0,
  created_at: "2026-12-30T03:15:00Z",
};
const ROWS = [
  {
    line: 2,
    cells: ["Table", "pcs", "abc"],
    status: "refused",
    record_code: null,
    record_name: null,
    problems: [
      { column: "selling_price", message_key: "error.not_a_number", details: {}, warning: false },
    ],
  },
  {
    line: 3,
    cells: ["Chair", "pcs", "5"],
    status: "created",
    record_code: null,
    record_name: "Chair",
    problems: [
      {
        column: "name",
        message_key: "error.same_name",
        details: { record: "A00001 Chair" },
        warning: true,
      },
    ],
  },
];

type Body = Record<string, unknown>;

function setUp(path: string, options: { permissions?: string[]; job?: Partial<typeof JOB> } = {}) {
  let job = { ...JOB, ...options.job };
  const sent: [string, Body | undefined][] = [];
  const asked: Record<string, string>[] = [];
  const now = (change: Partial<typeof JOB>) => (job = { ...job, ...change });
  const backend = new Backend({
    "GET /imports/kinds/items": () => ({ columns: COLUMNS, identifies: "code" }),
    "POST /imports": ({ body }: { body: Body }) => {
      sent.push(["upload", body]);
      return job;
    },
    "GET /imports/job": () => job,
    "POST /imports/job/check": ({ body }: { body: Body }) => {
      sent.push(["check", body]);
      return now({ ...(body as object), phase: "checking", position: 0 });
    },
    "POST /imports/job/run": () => {
      sent.push(["run", undefined]);
      return now({ phase: "running", position: 0 });
    },
    "POST /imports/job/step": () => {
      sent.push(["step", undefined]);
      const position = job.position + 1;
      const over = position === job.groups;
      return now({
        position,
        ...(over && {
          phase: job.phase === "checking" ? "checked" : "done",
          counts: { created: 1, refused: 1 },
          warnings: 1,
        }),
      });
    },
    "GET /imports/job/rows": ({ query }) => {
      asked.push(Object.fromEntries(query));
      const status = query.get("status");
      const items = ROWS.filter((row) => !status || row.status === status);
      return { items, page: 1, page_size: 50, total: items.length, more: false };
    },
    "POST /imports/job/result": ({ body }: { body: Body }) => {
      sent.push(["result", body]);
      return new Response("xlsx");
    },
    "GET /items": () => ({ items: [], page: 1, page_size: 50, total: 0, more: false }),
    "GET /item-groups": () => [],
  });
  const { permissions = ALL } = options;
  backend.me = { ...ANN, companies: [company("a", "Company A", permissions, "manager")] };
  open(`/c/a${path}`);
  return { asked, backend, sent };
}

const press = async (name: string | RegExp) =>
  userEvent.click(await screen.findByRole("button", { name }));

it("AC-COM-41 a file is sent, and its columns are shown", async () => {
  const { sent } = setUp("/items");
  await press("Import");
  const input = await screen.findByLabelText("Choose a file");
  expect(screen.getByRole("menuitem", { name: "Items" })).toHaveClass("ant-menu-item-selected");
  await userEvent.upload(input, new File(["Name"], "items.csv", { type: "text/csv" }));
  await waitFor(() =>
    expect(sent).toEqual([
      ["upload", { kind: "items", file_name: "items.csv", content: "TmFtZQ==" }],
    ]),
  );
  expect(await screen.findByText("items.xlsx · Sheet “Sheet1”")).toBeInTheDocument();
  expect(screen.getByRole("cell", { name: "Table" })).toBeInTheDocument();
});

it("AC-COM-43 a file that cannot be read", async () => {
  const { backend } = setUp("/import/items");
  backend.handlers["POST /imports"] = () =>
    refusal(422, "file_unreadable", { fields: ["content"] });
  const input = await screen.findByLabelText("Choose a file");
  await userEvent.upload(input, new File(["x"], "a.xlsx"));
  expect(await screen.findByText(/not an Excel file/)).toBeInTheDocument();
  const large = new File(["x"], "a.csv");
  Object.defineProperty(large, "size", { value: 6 * 1024 * 1024 });
  await userEvent.upload(input, large);
  expect(await screen.findByRole("alert")).toHaveTextContent("at most 5 MB");
});

const choose = async (column: string, option: string) => {
  await userEvent.click(await screen.findByRole("combobox", { name: `What “${column}” is` }));
  // of the list that is open now, which is the last one
  await waitFor(() => expect(screen.getAllByTitle(option).length).toBeGreaterThan(0));
  await userEvent.click(screen.getAllByTitle(option).at(-1)!);
};

it("AC-COM-08 is checked, looked at, and imported", async () => {
  const { sent } = setUp("/import/items/job");
  await choose("Cost", "Selling price");
  await userEvent.click(screen.getByRole("checkbox", { name: /Create groups and units/ }));
  await press("Check");
  const result = within(await screen.findByRole("status", { name: "Result" }));
  expect(result.getByText("What will happen")).toBeInTheDocument();
  const mapping = ["name", "unit", "selling_price"];
  expect(sent).toEqual([
    ["check", { mapping, create_missing: true }],
    ["step", undefined],
    ["step", undefined],
  ]);
  const refused = await screen.findByRole("row", { name: /^2 With a problem/ });
  expect(refused).toHaveTextContent("Table · pcs");
  expect(refused).toHaveTextContent("Cost “abc”: This is not a number, or has too many decimals.");
  const warned = screen.getByRole("row", { name: /^3 Will be created/ });
  expect(warned).toHaveTextContent("Name “Chair”: There is already A00001 Chair.");
  await press("Import 1 rows");
  expect(await screen.findByText("Imported")).toBeInTheDocument();
  expect(sent.slice(3).map(([name]) => name)).toEqual(["run", "step", "step"]);
  expect(screen.queryByRole("button", { name: /^Import \d/ })).toBeNull();
  expect(screen.getByRole("link", { name: "To the list" })).toBeInTheDocument();
});

it("needs what is required, unless there are numbers; each column is chosen once", async () => {
  setUp("/import/items/job");
  await choose("Cost", "Unit *");
  expect(screen.queryByText(/Still needed/)).toBeNull(); // taken from the other column
  await choose("Cost", "Selling price");
  expect(await screen.findByText("Still needed: Unit")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Check" })).toBeDisabled();
  await choose("Unit", "Number");
  await waitFor(() => expect(screen.queryByText(/Still needed/)).toBeNull());
  expect(screen.getByRole("button", { name: "Check" })).toBeEnabled();
});

it("AC-COM-46 goes on only when somebody asks for it", async () => {
  const { sent } = setUp("/import/items/job", { job: { phase: "running", position: 1 } });
  expect(await screen.findByText(/You can leave this page/)).toBeInTheDocument();
  expect(sent).toEqual([]);
  await press("Continue");
  expect(await screen.findByText("Imported")).toBeInTheDocument();
  expect(sent).toEqual([["step", undefined]]);
});

it("a step that fails can be repeated", async () => {
  const { backend } = setUp("/import/items/job", { job: { phase: "running", position: 1 } });
  const step = backend.handlers["POST /imports/job/step"]!;
  backend.handlers["POST /imports/job/step"] = () => {
    throw new Error("offline");
  };
  await press("Continue");
  expect(await screen.findByText(/Cannot reach the server/)).toBeInTheDocument();
  backend.handlers["POST /imports/job/step"] = step;
  await press("Continue");
  expect(await screen.findByText("Imported")).toBeInTheDocument();
});

it("AC-COM-52 the result has the texts of this page", async () => {
  const { sent } = setUp("/import/items/job", {
    job: { phase: "checked", counts: { refused: 2 } },
  });
  const saved: string[] = [];
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
    this: HTMLAnchorElement,
  ) {
    saved.push(this.download);
  });
  vi.stubGlobal(
    "URL",
    Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined }),
  );
  expect(await screen.findByRole("button", { name: "Import 0 rows" })).toBeDisabled();
  await press("Download result");
  await waitFor(() => expect(saved).toEqual(["items – result.xlsx"]));
  const body = sent[0]![1] as { statuses: Body; messages: Record<string, string> };
  expect(body.statuses.refused).toBe("With a problem");
  expect(body.messages["error.not_there"]).toContain("{value}");
  click.mockRestore();
});

it("rows are filtered on the server", async () => {
  const { asked } = setUp("/import/items/job?status=refused", { job: { phase: "checked" } });
  await screen.findByRole("row", { name: /^2 With a problem/ });
  expect(asked.at(-1)).toMatchObject({ status: "refused" });
});

it("AC-COM-53 without the rights there is neither a button nor a page", async () => {
  const permissions = ["items:read", "items:create"];
  setUp("/items", { permissions });
  await screen.findByRole("button", { name: "New item" });
  expect(screen.queryByRole("button", { name: "Import" })).toBeNull();
});

it("an address without the right or of nothing leads home", async () => {
  setUp("/import/items", { permissions: ["items:read"] });
  expect(await screen.findByText(/Hello, /)).toBeInTheDocument();
});
