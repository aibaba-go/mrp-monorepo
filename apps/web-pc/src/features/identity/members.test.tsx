import { cleanup, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ALL, ANN, Backend, cleanUp, company, open, refusal, startFresh } from "../../test/app";

beforeEach(startFresh);
afterEach(cleanUp);

const role = (id: string) => ({ id, name: null, preset: id, is_administrator: id === "administrator" });
const ROLES = ["administrator", "manager", "sales", "viewer"].map(role);
const link = (n: number) => ({ link: `http://x/invitation#token=${n}`, email_sent: false });

/** A company with Ann (administrator), Bob (sales) and an expired invitation of Cid. */
function setUp(permissions = ALL, preset = "administrator") {
  const members = [
    { id: "ann", name: "Ann", email: ANN.email, status: "active", role: role(preset) },
    { id: "bob", name: "Bob", email: "bob@example.com", status: "active", role: role("sales") },
  ];
  let invitations = [
    {
      id: "cid",
      email: "cid@example.com",
      role: role("viewer"),
      expires_at: "2026-12-20T00:00:00Z",
      expired: true,
    },
  ];
  const sent: unknown[] = [];
  const backend = new Backend({
    "GET /members": () => members,
    "GET /invitations": () => invitations,
    "GET /roles/assignable": () =>
      preset === "administrator" ? ROLES : ROLES.filter((r) => !r.is_administrator),
    "POST /invitations": ({ body }: { body: { email: string } }) => {
      sent.push(body);
      if (body.email === "bob@example.com") return refusal(409, "already_member");
      const added = { ...invitations[0]!, id: body.email, email: body.email, expired: false };
      invitations = [...invitations, { ...added, role: role("sales") }];
      return link(1);
    },
    "POST /invitations/cid/renew": () => {
      invitations = [{ ...invitations[0]!, expired: false }];
      return link(2);
    },
    "DELETE /invitations/cid": () => void (invitations = []),
    "PATCH /members/bob": ({ body }: { body: { status?: string; role_id?: string } }) => {
      if (body.status) members[1]!.status = body.status;
      if (body.role_id) members[1]!.role = role(body.role_id);
      return members[1];
    },
    "PATCH /members/ann": () => refusal(409, "last_administrator"),
    "DELETE /members/bob": () => void members.pop(),
  });
  backend.me = { ...ANN, companies: [company("a", "Company A", permissions, preset)] };
  open("/c/a/settings/members");
  return { backend, sent };
}

const row = async (text: string) =>
  within((await screen.findByRole("cell", { name: text })).closest("tr")!);
const press = async (name: string | RegExp) =>
  userEvent.click(await screen.findByRole("button", { name }));
const inDialog = async () => within(await screen.findByRole("dialog"));
/** In an open list; the menu may have a group with the same title. */
const choice = (name: string) =>
  waitFor(() => {
    const found = document.querySelector(`.ant-select-item[title="${name}"]`);
    expect(found).not.toBeNull();
    return found!;
  });
const choose = async (name: string) => {
  await userEvent.click(await screen.findByRole("combobox", { name: "Role" }));
  await userEvent.click(await choice(name));
};

it("AC-IAM-49 invites, and shows the link once", async () => {
  const { sent } = setUp();
  await press("Invite");
  let dialog = await inDialog();
  await userEvent.type(dialog.getByLabelText("Email"), "dan@example.com");
  await choose("Sales");
  await userEvent.click(dialog.getByRole("button", { name: "Invite" }));
  expect(await screen.findByText(/No email was sent.*dan@example.com/)).toBeInTheDocument();
  dialog = await inDialog();
  expect(dialog.getByLabelText("Link")).toHaveValue(link(1).link);
  expect(dialog.getByText(/for 7 days/)).toBeInTheDocument();
  expect(dialog.getByText(/After closing you cannot see it again/)).toBeInTheDocument();
  expect(sent).toEqual([{ email: "dan@example.com", role_id: "sales" }]);
  await userEvent.click(dialog.getByRole("button", { name: "Close" }));
  expect((await row("dan@example.com")).getByText("Invited")).toBeInTheDocument();
  expect(screen.queryByText(/token=1/)).toBeNull();
  expect(screen.getByRole("button", { name: "Invite" })).toHaveFocus(); // AC-COM-34
});

it("a refused invitation says why at the email", async () => {
  setUp();
  await press("Invite");
  const dialog = await inDialog();
  await userEvent.type(dialog.getByLabelText("Email"), "bob@example.com");
  await choose("Sales");
  await userEvent.click(dialog.getByRole("button", { name: "Invite" }));
  expect(await dialog.findByText(/already a member/)).toBeInTheDocument();
  expect(dialog.getByLabelText("Email")).toHaveValue("bob@example.com");
});

it("AC-IAM-50 renews an expired invitation", async () => {
  setUp();
  expect((await row("cid@example.com")).getByText("Expired")).toBeInTheDocument();
  await press("New link: cid@example.com");
  await userEvent.click((await inDialog()).getByRole("button", { name: "New link" }));
  expect(await screen.findByLabelText("Link")).toHaveValue(link(2).link);
  await press("Close");
  expect((await row("cid@example.com")).getByText("Invited")).toBeInTheDocument();
});

it("withdraws an invitation after asking", async () => {
  setUp();
  await press("Withdraw: cid@example.com");
  await userEvent.click((await inDialog()).getByRole("button", { name: "Withdraw" }));
  await waitFor(() => expect(screen.queryByText("cid@example.com")).toBeNull());
});

it("AC-IAM-51 asks before it deactivates", async () => {
  const { backend } = setUp();
  await press("Deactivate: Bob");
  let dialog = await inDialog();
  expect(dialog.getByText("Deactivate Bob?")).toBeInTheDocument();
  expect(dialog.getByText(/no longer use this company.*All data stays.*reactivate/)).toBeInTheDocument();
  await userEvent.click(dialog.getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(backend.count("PATCH /members/bob")).toBe(0);
  await press("Deactivate: Bob");
  dialog = await inDialog();
  await userEvent.click(dialog.getByRole("button", { name: "Deactivate" }));
  expect(await screen.findByText("Deactivated")).toBeInTheDocument();
  await press("Reactivate: Bob");
  await userEvent.click((await inDialog()).getByRole("button", { name: "Reactivate" }));
  await waitFor(() => expect(screen.queryByText("Deactivated")).toBeNull());
});

it("AC-IAM-52 keeps the last administrator", async () => {
  setUp();
  await press("Deactivate: Ann");
  await userEvent.click((await inDialog()).getByRole("button", { name: "Deactivate" }));
  expect(await screen.findByText(/at least one active administrator/)).toBeInTheDocument();
  await userEvent.click((await inDialog()).getByRole("button", { name: "Cancel" }));
  expect((await row("Ann")).getByText("Active")).toBeInTheDocument();
});

it("changes the role of others and removes them, but not the own role", async () => {
  setUp();
  await press("Change role: Bob");
  await choose("Viewer");
  await press("Save role");
  await waitFor(async () => expect((await row("Bob")).getByText("Viewer")).toBeInTheDocument());
  expect(screen.queryByRole("button", { name: "Change role: Ann" })).toBeNull();
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  await press("Remove: Bob");
  await userEvent.click((await inDialog()).getByRole("button", { name: "Remove" }));
  await waitFor(() => expect(screen.queryByText("bob@example.com")).toBeNull());
});

it("AC-COM-20 who may only look sees no actions", async () => {
  const { backend } = setUp(["members:read"], "viewer");
  await row("Bob");
  expect(screen.queryByRole("button", { name: /Invite|Bob|cid/ })).toBeNull();
  expect(backend.count("GET /roles/assignable")).toBe(0);
});

it("offers nothing against members with more rights", async () => {
  const { backend } = setUp(["members:read", "members:delete"], "manager");
  expect(await screen.findByRole("button", { name: "Remove: Bob" })).toBeInTheDocument();
  expect(backend.count("GET /roles/assignable")).toBe(1);
  backend.handlers["GET /roles/assignable"] = () => [role("viewer")];
  cleanup();
  open("/c/a/settings/members");
  await row("Bob");
  await waitFor(() => expect(backend.count("GET /roles/assignable")).toBe(2));
  expect(screen.queryByRole("button", { name: "Remove: Bob" })).toBeNull();
});

it("a dialog cannot be cancelled while its request runs", async () => {
  const { backend } = setUp();
  let finish = () => {};
  backend.handlers["PATCH /members/bob"] = () =>
    new Promise<object>((done) => (finish = () => done({})));
  await press("Deactivate: Bob");
  const dialog = await inDialog();
  await userEvent.click(dialog.getByRole("button", { name: "Deactivate" }));
  expect(dialog.getByRole("button", { name: "Cancel" })).toBeDisabled();
  await userEvent.keyboard("{Escape}");
  expect(screen.getByRole("dialog")).toBeInTheDocument();
  finish();
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
});

it("AC-COM-30 asks before a filled-in dialog is closed", async () => {
  setUp();
  await press("Invite");
  await userEvent.type((await inDialog()).getByLabelText("Email"), "dan");
  await press("Cancel");
  await press("Keep editing");
  expect(screen.getByLabelText("Email")).toHaveValue("dan");
  await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
  await press("Discard changes");
  await waitFor(() => expect(screen.queryByLabelText("Email")).toBeNull());
});

it("AC-IAM-56 without the right to see roles one can still choose one", async () => {
  setUp(["members:read", "members:create"], "manager");
  await press("Invite");
  await userEvent.click(await screen.findByRole("combobox", { name: "Role" }));
  expect(await choice("Sales")).toBeInTheDocument();
  expect(screen.queryByTitle("Administrator")).toBeNull();
});

it("AC-COM-21 a right lost meanwhile is refused, and the action goes away", async () => {
  const { backend } = setUp();
  await press("Deactivate: Bob");
  backend.handlers["PATCH /members/bob"] = () => refusal(403, "forbidden");
  backend.me = { ...ANN, companies: [company("a", "Company A", ["members:read"], "viewer")] };
  await userEvent.click((await inDialog()).getByRole("button", { name: "Deactivate" }));
  expect(await screen.findByText("Your role does not allow this.")).toBeInTheDocument();
  await userEvent.click((await inDialog()).getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: "Deactivate: Bob" })).toBeNull());
  expect((await row("Bob")).getByText("Active")).toBeInTheDocument();
});
