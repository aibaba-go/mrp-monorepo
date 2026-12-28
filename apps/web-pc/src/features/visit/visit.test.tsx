import { announceSessionChange } from "@mrp/ui";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ANN, Backend, cleanUp, company, OPS, open, refusal, startFresh } from "../../test/app";

beforeEach(startFresh);
afterEach(cleanUp);

const pages = {
  "GET /members": () => [],
  "GET /invitations": () => [],
  "GET /roles/assignable": () => [],
  "GET /roles": () => [],
};

it("AC-ADM-24 enters once, and the secret is gone", async () => {
  const sent: unknown[] = [];
  new Backend({
    "POST /auth/visit": ({ body }) => {
      sent.push(body);
      return { company_id: "a" };
    },
  });
  const app = open("/visit#token=t1");
  await waitFor(() => expect(app.left).toEqual(["/c/a"]));
  expect(app.address()).toBe("/visit");
  expect(sent).toEqual([{ token: "t1" }]);
});

it("AC-ADM-20 a used link says what to do", async () => {
  new Backend({ "POST /auth/visit": () => refusal(410, "visit_link_invalid") });
  open("/visit#token=old");
  expect(await screen.findByText(/Enter the company again/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("AC-ADM-24 every page says where the operator is, and lets them leave", async () => {
  const backend = new Backend(pages);
  backend.me = OPS;
  const app = open("/c/a");
  const notice = async () => within(await screen.findByRole("note"));
  expect((await notice()).getByText(/You are in Company A as a platform operator/)).toBeVisible();
  await userEvent.click(screen.getByRole("menuitem", { name: "Members" }).querySelector("a")!);
  await screen.findByRole("heading", { name: "Members" });
  await userEvent.click((await notice()).getByRole("link", { name: "Leave" }));
  await waitFor(() => expect(app.left).toEqual(["/sign-in"]));
  expect(backend.count("POST /auth/sign-out")).toBe(1);
});

it("a member sees no such notice", async () => {
  new Backend(pages).me = ANN;
  open("/c/a");
  await screen.findByText("Hello, Ann");
  expect(screen.queryByRole("note")).toBeNull();
});

it("AC-ADM-23 there is no account, and the language is not saved", async () => {
  const backend = new Backend(pages);
  backend.me = OPS;
  const app = open("/c/a");
  await userEvent.click(await screen.findByRole("button", { name: "ops1" }));
  // in the notice and in the menu of the person
  await waitFor(() => expect(screen.getAllByRole("link", { name: "Leave" })).toHaveLength(2));
  expect(screen.queryByRole("link", { name: "My account" })).toBeNull();
  await userEvent.click(screen.getByRole("combobox", { name: "Language" }));
  await userEvent.click(await screen.findByTitle("ไทย"));
  expect(backend.count("PATCH /me")).toBe(0);
  await act(() => app.goTo("/account"));
  expect(await screen.findByText("This page does not exist")).toBeInTheDocument();
});

describe("AC-ADM-25 after half an hour", () => {
  async function ended() {
    const backend = new Backend({ ...pages, "POST /roles": () => ({}) });
    backend.me = OPS;
    const app = open("/c/a/settings/roles/new");
    await userEvent.type(await screen.findByLabelText("Name"), "Day shift");
    backend.me = null;
    await userEvent.click(screen.getByRole("button", { name: "Save role" }));
    await screen.findByText(/enter this company again/);
    expect(screen.queryByLabelText("Password")).toBeNull();
    return { app, backend };
  }

  it("entering again in another tab lets this one go on", async () => {
    const { app, backend } = await ended();
    backend.me = OPS;
    announceSessionChange();
    await waitFor(() => expect(screen.queryByText(/enter this company again/)).toBeNull());
    expect(screen.getByLabelText("Name")).toHaveValue("Day shift");
    await userEvent.click(screen.getByRole("button", { name: "Save role" }));
    await waitFor(() => expect(app.at()).toBe("/c/a/settings/roles"));
  });

  it("entering another company starts afresh", async () => {
    const { app, backend } = await ended();
    backend.me = { ...OPS, companies: [company("b", "Company B")] };
    announceSessionChange();
    await waitFor(() => expect(app.left).toEqual(["/"]));
  });
});
