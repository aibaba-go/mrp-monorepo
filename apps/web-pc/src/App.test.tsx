import { announceSessionChange, useLanguage } from "@mrp/ui";
import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ANN, Backend, BOB, cleanUp, company, open, refusal, signIn, startFresh } from "./test/app";

const member = (name: string) => ({
  id: name,
  name,
  email: `${name.toLowerCase()}@example.com`,
  status: "active",
  role: ANN.companies[0]!.role,
});
const members = {
  "GET /members": ({ company }: { company: string | null }) => [member(`Of ${company}`)],
  "GET /invitations": () => [],
  "GET /roles/assignable": () => [],
};
const A = "/c/a/settings/members";

beforeEach(startFresh);
afterEach(cleanUp);

describe("signing in", () => {
  it("AC-COM-14 opens the wanted page afterwards", async () => {
    const backend = new Backend(members);
    const app = open(A);
    await signIn(ANN.email);
    expect(await screen.findByText("Of a")).toBeInTheDocument();
    expect(app.at()).toBe(A);
    // nothing of the company was asked for before
    expect(backend.log.indexOf("GET /members")).toBeGreaterThan(
      backend.log.indexOf("POST /auth/sign-in"),
    );
  });

  it.each(["https://example.com", "//example.com", "/\\example.com", "/%09/example.com"])(
    "AC-COM-15 does not lead to %s",
    async (next) => {
      new Backend();
      const app = open(`/sign-in?next=${next.replace("https:", "https%3A")}`);
      await signIn(ANN.email);
      expect(await screen.findByText("Hello, Ann")).toBeInTheDocument();
      expect(app.at()).toBe("/c/a");
      expect(app.left).toEqual([]);
    },
  );

  it("AC-IAM-43 keeps the email, empties the password, and says why", async () => {
    let failures = 0;
    new Backend({
      "POST /auth/sign-in": () =>
        ++failures <= 5 ? refusal(401, "invalid_credentials") : refusal(429, "too_many_attempts"),
    });
    open("/sign-in");
    for (let attempt = 1; attempt <= 6; attempt++) {
      await signIn(ANN.email, "wrong");
      const text = attempt <= 5 ? /details are not correct/ : /Try again in 15 minutes/;
      expect(await screen.findByText(text)).toBeInTheDocument();
      expect(screen.getByLabelText("Email")).toHaveValue(ANN.email);
      expect(screen.getByLabelText("Password")).toHaveValue("");
      expect(screen.getByLabelText("Password")).toHaveFocus();
    }
  });
});

describe("the company", () => {
  const two = { ...ANN, companies: [company("a", "Company A"), company("b", "Company B")] };

  it("AC-COM-16 the only one opens at once", async () => {
    const backend = new Backend();
    backend.me = ANN;
    const app = open("/");
    expect(await screen.findByText("Hello, Ann")).toBeInTheDocument();
    expect(app.at()).toBe("/c/a");
    expect(screen.queryByText("Choose a company")).toBeNull();
  });

  it("AC-COM-17 is the one of the address, and the last used comes first", async () => {
    const backend = new Backend(members);
    backend.me = two;
    const app = open("/c/b/settings/members");
    expect(await screen.findByText("Of b")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Company B, switch company" })).toBeVisible();
    await act(() => app.goTo(A));
    expect(await screen.findByText("Of a")).toBeInTheDocument();
    expect(screen.queryByText("Of b")).toBeNull();
    await act(() => app.goTo("/c/b"));
    await screen.findByText("Hello, Ann");
    await act(() => app.goTo("/"));
    await screen.findByText("Choose a company");
    const cards = within(screen.getByRole("main")).getAllByRole("link");
    expect(cards.map((card) => card.getAttribute("href"))).toEqual(["/c/b", "/c/a"]);
  });

  it("can be switched", async () => {
    new Backend(members).me = two;
    const app = open("/c/a");
    await userEvent.click(await screen.findByRole("button", { name: /switch company/ }));
    await userEvent.click(await screen.findByRole("link", { name: "Company B" }));
    await waitFor(() => expect(app.at()).toBe("/c/b"));
  });

  it("AC-COM-18 says that there is none", async () => {
    new Backend().me = { ...ANN, companies: [] };
    open("/");
    expect(await screen.findByText("There is no company you can open")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Ann" }));
    expect(await screen.findByRole("link", { name: "Sign out" })).toBeInTheDocument();
  });

  it("AC-COM-19 a company of others looks like one that does not exist", async () => {
    const backend = new Backend(members);
    backend.me = ANN;
    const app = open("/c/of-somebody-else/settings/members");
    await screen.findByText("This company cannot be opened");
    const first = screen.getByRole("main").innerHTML;
    await act(() => app.goTo("/c/does-not-exist"));
    expect(screen.getByRole("main").innerHTML).toBe(first);
    expect(backend.count("GET /members")).toBe(0);
    await userEvent.click(screen.getByRole("link", { name: "To the start page" }));
    expect(await screen.findByText("Hello, Ann")).toBeInTheDocument();
  });
});

it("AC-COM-20 the menu has only pages that the role opens", async () => {
  new Backend(members).me = { ...ANN, companies: [company("a", "Company A", [], "sales")] };
  const app = open("/c/a");
  await screen.findByText(/Your role opens no pages yet/);
  expect(screen.queryByRole("link", { name: "Members" })).toBeNull();
  await act(() => app.goTo(A));
  expect(
    await screen.findByText("You do not have the right to open this page"),
  ).toBeInTheDocument();
});

describe("when the session ends", () => {
  async function endedOnMembers() {
    const backend = new Backend(members);
    backend.me = ANN;
    const app = open(A);
    await screen.findByText("Of a");
    backend.me = null;
    await act(() => app.goTo("/c/a"));
    await act(() => app.goTo(A)); // reads the list again
    await screen.findByText("Sign in to continue");
    return { backend, app };
  }

  it("AC-COM-22 the same person continues on the page", async () => {
    const { app, backend } = await endedOnMembers();
    const before = backend.count("GET /members");
    await signIn(ANN.email);
    await waitFor(() => expect(screen.queryByText("Sign in to continue")).toBeNull());
    expect(app.at()).toBe(A);
    expect(app.left).toEqual([]);
    expect(screen.getByText("Of a")).toBeInTheDocument();
    expect(backend.count("GET /members")).toBe(before + 1);
  });

  it("AC-COM-23 another person starts afresh and never sees the page", async () => {
    const { app } = await endedOnMembers();
    await signIn(BOB.email);
    await waitFor(() => expect(app.left).toContain("/"));
    expect(screen.queryByText("Bob")).toBeNull(); // nothing of Bob on Ann's page
  });

  it("AC-COM-24 signing out forgets everything", async () => {
    const backend = new Backend(members);
    backend.me = ANN;
    const app = open(A);
    await userEvent.click(await screen.findByRole("button", { name: "Ann" }));
    await userEvent.click(await screen.findByRole("link", { name: "Sign out" }));
    await waitFor(() => expect(app.left).toEqual(["/sign-in"]));
    expect(backend.count("POST /auth/sign-out")).toBe(1);
  });

  it("a link from elsewhere signs nobody out", async () => {
    const backend = new Backend(members);
    backend.me = ANN;
    open("/sign-out");
    expect(await screen.findByText("Hello, Ann")).toBeInTheDocument();
    expect(backend.count("POST /auth/sign-out")).toBe(0);
  });

  it("AC-COM-24 a sign-out in another tab asks here to sign in", async () => {
    const backend = new Backend(members);
    backend.me = ANN;
    open(A);
    await screen.findByText("Of a");
    backend.me = null;
    announceSessionChange();
    expect(await screen.findByText("Sign in to continue")).toBeInTheDocument();
  });

  it("another person in another tab makes this one start afresh", async () => {
    const backend = new Backend(members);
    backend.me = ANN;
    const app = open(A);
    await screen.findByText("Of a");
    backend.me = BOB;
    announceSessionChange();
    await waitFor(() => expect(app.left).toEqual(["/"]));
  });

  it("no request is sent without a person behind it (plan W3)", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const backend = new Backend(members);
    backend.me = ANN;
    open(A);
    await screen.findByText("Of a");
    const before = backend.log.length;
    await act(() => vi.advanceTimersByTimeAsync(60 * 60 * 1000));
    act(() => void window.dispatchEvent(new Event("online")));
    expect(backend.log.length).toBe(before);
    vi.useRealTimers();
  });
});

describe("when reading fails", () => {
  it("AC-COM-25 without a connection it says so, and Retry recovers", async () => {
    const backend = new Backend(members);
    backend.me = ANN;
    const app = open("/c/a");
    await screen.findByText("Hello, Ann");
    backend.offline = true;
    onlineManager.setOnline(false); // as the browser reports it
    await act(() => app.goTo(A));
    expect(await screen.findByText(/Cannot reach the server/)).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
    backend.offline = false;
    onlineManager.setOnline(true);
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Of a")).toBeInTheDocument();
  });

  it("AC-COM-26 an error of the server shows the problem number", async () => {
    new Backend({ "GET /members": () => refusal(500, "internal") }).me = ANN;
    open(A);
    expect(await screen.findByText("Problem number for support: r-77")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });
});

describe("the language", () => {
  it("AC-COM-31 is the one of the account after signing in", async () => {
    const backend = new Backend();
    backend.people = [{ ...ANN, locale: "th" }];
    open("/sign-in");
    expect(document.documentElement.lang).toBe("en");
    await signIn(ANN.email);
    await waitFor(() => expect(document.documentElement.lang).toBe("th"));
  });

  it("AC-COM-31 a choice is saved in the account", async () => {
    let saved: unknown;
    new Backend({ "PATCH /me": ({ body }) => void (saved = body) }).me = ANN;
    open("/c/a");
    await userEvent.click(await screen.findByRole("combobox", { name: "Language" }));
    await userEvent.click(await screen.findByTitle("ไทย"));
    await waitFor(() => expect(saved).toEqual({ locale: "th" }));
    expect(useLanguage.getState().lang).toBe("th");
  });
});

describe("the status page", () => {
  it("AC-PLAT-11 shows version and state without signing in", async () => {
    const backend = new Backend();
    open("/status");
    expect(await screen.findByText("The system is running")).toBeInTheDocument();
    expect(screen.getByText("Version abc123")).toBeInTheDocument();
    expect(backend.count("GET /me")).toBe(0);
  });

  it("AC-PLAT-12 says that the server cannot be reached, and Retry recovers", async () => {
    const backend = new Backend();
    backend.offline = true;
    open("/status");
    expect(await screen.findByText("Cannot reach the server")).toBeInTheDocument();
    backend.offline = false;
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("The system is running")).toBeInTheDocument();
  });
});

it("AC-PLAT-13 the sign-in page keeps the chosen language", async () => {
  new Backend();
  open("/sign-in");
  await userEvent.click(await screen.findByRole("combobox", { name: "Language" }));
  await userEvent.click(await screen.findByTitle("ไทย"));
  expect(document.documentElement.lang).toBe("th");
  expect(localStorage.getItem("mrp.lang")).toBe("th");
});
