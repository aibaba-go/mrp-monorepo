import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ALL, ANN, Backend, cleanUp, company, open, refusal, signIn, startFresh } from "../../test/app";
import { toggled } from "./permissions";

beforeEach(startFresh);
afterEach(cleanUp);

const NIGHT = {
  version: 1,
  id: "night",
  name: "Night shift" as string | null,
  preset: null as string | null,
  is_administrator: false,
  permissions: ["members:read"],
};
const ADMIN = { ...NIGHT, id: "role-a", name: null, preset: "administrator", is_administrator: true, permissions: ALL };
const SALES = { ...NIGHT, id: "sales", name: null, preset: "sales", permissions: [] };

function setUp(path: string, permissions = ALL, preset = "administrator") {
  let roles = [ADMIN, SALES, NIGHT];
  const sent: unknown[] = [];
  const save = ({ body }: { body: { name: string } }) => {
    sent.push(body);
    if (body.name === "Night shift") return refusal(409, "name_taken");
    return NIGHT;
  };
  const backend = new Backend({
    "GET /roles": () => roles,
    "GET /members": () => [],
    "GET /invitations": () => [],
    "POST /roles": save,
    "PATCH /roles/sales": save,
    "PATCH /roles/night": save,
    "DELETE /roles/night": () => void (roles = [ADMIN, SALES]),
  });
  backend.me = { ...ANN, companies: [company("a", "Company A", permissions, preset)] };
  const app = open(`/c/a/settings/roles${path}`);
  return { backend, sent, app };
}

/** Bob has saved the role after Ann had opened it. */
function changedByBob(backend: Backend, theirs: object) {
  const details = { actor: "member", name: "Bob", at: "2026-12-29T03:15:00Z" };
  const save = backend.handlers["PATCH /roles/night"]!;
  const bodies: [unknown, string | null][] = [];
  backend.handlers["PATCH /roles/night"] = (request) => {
    bodies.push([request.body, request.headers.get("If-Match")]);
    return request.headers.get("If-Match") === '"2"'
      ? save(request)
      : refusal(409, "version_conflict", { details });
  };
  const roles = [ADMIN, { ...NIGHT, ...theirs, version: 2 }];
  backend.handlers["GET /roles"] = () => roles;
  return bodies;
}

const press = async (name: string) =>
  userEvent.click(await screen.findByRole("button", { name }));
const box = (name: string) => screen.findByRole("checkbox", { name });

it("AC-IAM-53 any action includes seeing", () => {
  expect(toggled([], "members", "update")).toEqual(["members:read", "members:update"]);
  const given = ["members:read", "members:update", "roles:read"];
  expect(toggled(given, "members", "read")).toEqual(["roles:read"]);
  expect(toggled(given, "members", "update")).toEqual(["members:read", "roles:read"]);
});

it("AC-IAM-53 creates a role", async () => {
  const { app, sent } = setUp("");
  expect(await screen.findByText("Members and invitations: View")).toBeInTheDocument();
  await press("New role");
  await userEvent.type(await screen.findByLabelText("Name"), "Day shift");
  await userEvent.click(await box("Members and invitations: Edit"));
  expect(await box("Members and invitations: View")).toBeChecked();
  await userEvent.click(await box("Members and invitations: View"));
  expect(await box("Members and invitations: Edit")).not.toBeChecked();
  await userEvent.click(await box("Members and invitations: Delete"));
  await press("Save role");
  await waitFor(() => expect(app.at()).toBe("/c/a/settings/roles"));
  expect(sent).toEqual([{ name: "Day shift", permissions: ["members:read", "members:delete"] }]);
});

it("AC-COM-27 a taken name is said at the name, the rest stays", async () => {
  setUp("/new");
  await userEvent.type(await screen.findByLabelText("Name"), "Night shift");
  await userEvent.click(await box("Roles: View"));
  await press("Save role");
  expect(await screen.findByText("This name is already in use.")).toBeInTheDocument();
  expect(screen.getByLabelText("Name")).toHaveValue("Night shift");
  expect(await box("Roles: View")).toBeChecked();
});

it("AC-COM-22 what was typed survives the end of the session, and is saved once", async () => {
  const { app, backend, sent } = setUp("/new");
  await userEvent.type(await screen.findByLabelText("Name"), "Day shift");
  await userEvent.click(await box("Roles: View"));
  const { me } = backend;
  backend.me = null;
  backend.people = [me!];
  await press("Save role");
  await screen.findByText("Sign in to continue");
  await signIn(ANN.email);
  await waitFor(() => expect(screen.queryByText("Sign in to continue")).toBeNull());
  expect(screen.getByLabelText("Name")).toHaveValue("Day shift");
  expect(await box("Roles: View")).toBeChecked();
  expect(sent).toEqual([]);
  await press("Save role");
  await waitFor(() => expect(app.at()).toBe("/c/a/settings/roles"));
  expect(sent).toHaveLength(1);
});

it("a preset role that keeps its name stays translated", async () => {
  const { app, sent } = setUp("/sales");
  expect(await screen.findByLabelText("Name")).toHaveValue("Sales");
  await userEvent.click(await box("Members and invitations: View"));
  await press("Save role");
  await waitFor(() => expect(app.at()).toBe("/c/a/settings/roles"));
  expect(sent).toEqual([{ permissions: ["members:read"] }]);
});

it("the administrator role can only be looked at", async () => {
  setUp("/role-a");
  expect(await screen.findByText(/This role cannot be changed/)).toBeInTheDocument();
  expect(await box("Roles: Delete")).toBeChecked();
  expect(await box("Roles: Delete")).toBeDisabled();
  expect(screen.getByLabelText("Name")).toBeDisabled();
  expect(screen.queryByRole("button", { name: /Save|Delete/ })).toBeNull();
});

describe("AC-IAM-54 somebody without the right to delete members", () => {
  const mine = ALL.filter((permission) => permission !== "members:delete");

  it("cannot give it, and reads why", async () => {
    setUp("/night", mine, "manager");
    expect(await box("Members and invitations: Delete")).toBeDisabled();
    expect(await box("Members and invitations: Edit")).toBeEnabled();
    expect(screen.getByText(/only give permissions that you have yourself/)).toBeInTheDocument();
  });

  it("can only look at the own role and at higher ones", async () => {
    const { app, backend } = setUp("/role-a", mine, "manager");
    const own = { ...NIGHT, id: "role-a", name: "Leads", permissions: mine };
    const higher = { ...NIGHT, id: "higher", name: "Higher", permissions: ALL };
    backend.handlers["GET /roles"] = () => [own, higher];
    expect(await screen.findByText(/This is your own role/)).toBeInTheDocument();
    expect(await box("Members and invitations: View")).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Save role" })).toBeNull();
    await act(() => app.goTo("/c/a/settings/roles/higher"));
    expect(await screen.findByText(/more rights than yours/)).toBeInTheDocument();
  });
});

it("AC-IAM-55 a role in use is not deleted", async () => {
  const { app, backend } = setUp("/night");
  const free = backend.handlers["DELETE /roles/night"]!;
  backend.handlers["DELETE /roles/night"] = () => refusal(409, "role_in_use");
  await press("Delete role");
  const dialog = within(await screen.findByRole("dialog"));
  expect(dialog.getByText("Delete the role Night shift?")).toBeInTheDocument();
  await userEvent.click(dialog.getByRole("button", { name: "Delete role" }));
  expect(await dialog.findByText(/still use this role/)).toBeInTheDocument();
  expect(app.at()).toBe("/c/a/settings/roles/night");
  backend.handlers["DELETE /roles/night"] = free;
  await userEvent.click(dialog.getByRole("button", { name: "Delete role" }));
  await waitFor(() => expect(app.at()).toBe("/c/a/settings/roles"));
  expect(screen.queryByText("Night shift")).toBeNull();
});

it("AC-COM-30 asks before changed permissions are lost", async () => {
  const { app, sent } = setUp("/night");
  await userEvent.click(await box("Roles: View"));
  await userEvent.click(screen.getByRole("link", { name: "Members" }));
  await press("Keep editing");
  expect(await box("Roles: View")).toBeChecked();
  await userEvent.click(screen.getByRole("link", { name: "Members" }));
  await press("Discard changes");
  await waitFor(() => expect(app.at()).toBe("/c/a/settings/members"));
  expect(sent).toEqual([]);
});

it("AC-COM-20 the address of the roles without the right", async () => {
  const { backend } = setUp("", ["members:read"], "viewer");
  expect(await screen.findByText(/not have the right to open this page/)).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Roles" })).toBeNull();
  expect(backend.count("GET /roles")).toBe(0);
});

it("shows what others changed since the list was read", async () => {
  const { backend } = setUp("");
  await screen.findByText("Members and invitations: View");
  backend.handlers["GET /roles"] = () => [{ ...NIGHT, permissions: ["roles:read"] }];
  await userEvent.click(screen.getByRole("link", { name: "Night shift" }));
  expect(await box("Roles: View")).toBeChecked();
  expect(await box("Members and invitations: View")).not.toBeChecked();
});

describe("AC-COM-05 somebody else has saved the role meanwhile", () => {
  const theirs = { permissions: ["members:read", "roles:read"] };
  async function conflict() {
    const { app, backend } = setUp("/night");
    const name = await screen.findByLabelText("Name");
    const bodies = changedByBob(backend, theirs);
    await userEvent.clear(name);
    await userEvent.type(name, "Night team");
    await press("Save role");
    const dialog = within(await screen.findByRole("dialog"));
    return { app, bodies, dialog };
  }

  it("says who, when and what, and keeps what was typed", async () => {
    const { app, dialog } = await conflict();
    expect(dialog.getByText(/Bob saved this at 2026-12-29 10:15/)).toBeInTheDocument();
    expect(dialog.getByRole("row", { name: /Name Night shift Night team/ })).toBeInTheDocument();
    expect(dialog.getByRole("row", { name: /Permissions .*Roles: View Not changed/ })).toBeInTheDocument();
    await userEvent.click(dialog.getByRole("button", { name: "Close" }));
    expect(screen.getByLabelText("Name")).toHaveValue("Night team");
    expect(app.at()).toBe("/c/a/settings/roles/night");
  });

  it("AC-COM-38 loads theirs", async () => {
    const { bodies, dialog } = await conflict();
    await userEvent.click(dialog.getByRole("button", { name: "Load theirs" }));
    await waitFor(() => expect(screen.getByLabelText("Name")).toHaveValue("Night shift"));
    expect(await box("Roles: View")).toBeChecked();
    expect(bodies).toHaveLength(1);
  });

  it("AC-COM-38 keeps mine, and theirs where I changed nothing", async () => {
    const { app, bodies, dialog } = await conflict();
    await userEvent.click(dialog.getByRole("button", { name: "Keep mine and save" }));
    await waitFor(() => expect(app.at()).toBe("/c/a/settings/roles"));
    expect(bodies).toEqual([
      [{ name: "Night team" }, '"1"'],
      [{ name: "Night team" }, '"2"'],
    ]);
  });
});

it("AC-PLAT-55 pressing Save again after a lost answer is the same submission", async () => {
  const { app, backend } = setUp("/new");
  const keys: (string | null)[] = [];
  backend.handlers["POST /roles"] = ({ headers }) => {
    keys.push(headers.get("Idempotency-Key"));
    if (keys.length < 3) throw new TypeError("Failed to fetch");
    return NIGHT;
  };
  const name = await screen.findByLabelText("Name");
  await userEvent.type(name, "Day");
  await press("Save role");
  await screen.findByText(/Cannot reach the server/);
  await userEvent.type(name, " shift"); // other content: another submission
  await press("Save role");
  await waitFor(() => expect(keys).toHaveLength(2));
  await screen.findByText(/Cannot reach the server/);
  await press("Save role");
  await waitFor(() => expect(app.at()).toBe("/c/a/settings/roles"));
  expect(keys[0]).toMatch(/^[0-9a-f-]{36}$/);
  expect(keys[1]).not.toBe(keys[0]);
  expect(keys[2]).toBe(keys[1]);
});

it("a role that does not exist", async () => {
  setUp("/gone");
  expect(await screen.findByText("This page does not exist")).toBeInTheDocument();
});
