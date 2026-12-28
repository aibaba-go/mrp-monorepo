import { useLanguage } from "@mrp/ui";
import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ANN, Backend, BOB, cleanUp, company, open, refusal, signIn, startFresh } from "../../test/app";

beforeEach(startFresh);
afterEach(cleanUp);

const type = async (label: string, text: string) => {
  const field = await screen.findByLabelText(label);
  await userEvent.clear(field);
  await userEvent.type(field, text);
};
const press = async (name: string) =>
  userEvent.click(await screen.findByRole("button", { name }));

describe("a forgotten password", () => {
  it("AC-IAM-44 without a mail service it says whom to ask", async () => {
    new Backend({
      "POST /auth/password-reset/request": () => refusal(503, "email_unavailable"),
    });
    open("/sign-in");
    await userEvent.click(await screen.findByRole("link", { name: "Forgot your password?" }));
    await screen.findByRole("button", { name: "Send link" });
    await type("Email", ANN.email);
    await press("Send link");
    expect(await screen.findByText(/cannot send email/)).toBeInTheDocument();
    expect(screen.getByText(/administrator of your company.*platform operator/)).toBeInTheDocument();
  });

  it("does not tell whether the email has an account", async () => {
    new Backend({ "POST /auth/password-reset/request": () => null });
    open("/forgot-password");
    await type("Email", "nobody@example.com");
    await press("Send link");
    expect(await screen.findByText(/If nobody@example.com has an account/)).toBeInTheDocument();
  });

  it("AC-IAM-45 a link sets a new password", async () => {
    let sent: unknown;
    const backend = new Backend({
      "POST /auth/password-reset/confirm": ({ body }) => void (sent = body),
    });
    const app = open("/new-password#token=s3cret");
    await type("New password", "a-good-password");
    expect(app.address()).toBe("/new-password");
    await type("Repeat the password", "another-password");
    await press("Set password");
    expect(await screen.findByText("The two passwords are different.")).toBeInTheDocument();
    expect(backend.count("POST /auth/password-reset/confirm")).toBe(0);
    await type("Repeat the password", "a-good-password");
    await press("Set password");
    expect(await screen.findByText(/new password is set/)).toBeInTheDocument();
    expect(app.at()).toBe("/sign-in");
    expect(sent).toEqual({ token: "s3cret", password: "a-good-password" });
    expect(JSON.stringify({ ...localStorage, ...sessionStorage })).not.toContain("s3cret");
  });

  it("says at the field why a password is refused", async () => {
    const weak = { message_key: "error.password.length", fields: ["password"] };
    const details = { minimum: 10, maximum: 128 };
    new Backend({
      "POST /auth/password-reset/confirm": () =>
        refusal(422, "weak_password", { ...weak, details }),
    });
    open("/new-password#token=s3cret");
    await type("New password", "short");
    await type("Repeat the password", "short");
    await press("Set password");
    expect(await screen.findByText("A password has 10 to 128 characters.")).toBeInTheDocument();
  });

  it("AC-IAM-46 a used link leads to asking again", async () => {
    new Backend({ "POST /auth/password-reset/confirm": () => refusal(410, "link_invalid") });
    const app = open("/new-password#token=used");
    await type("New password", "a-good-password");
    await type("Repeat the password", "a-good-password");
    await press("Set password");
    expect(await screen.findByText(/This link is not valid/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("link", { name: "Request a new link" }));
    await screen.findByRole("button", { name: "Send link" });
    expect(app.at()).toBe("/forgot-password");
  });

  it("without a secret in the address it says so", async () => {
    new Backend();
    open("/new-password");
    expect(await screen.findByText(/this page was reloaded/)).toBeInTheDocument();
  });
});

describe("an invitation", () => {
  const B = company("b", "Company B");
  function invited(has_account: boolean) {
    const backend: Backend = new Backend({
      "POST /auth/invitation/open": () => ({
        company_name: "Company B",
        email: ANN.email,
        has_account,
      }),
      "POST /auth/invitation/accept": ({ body }) => {
        accepted.push(body);
        backend.me = { ...ANN, locale: "th", companies: has_account ? [...ANN.companies, B] : [B] };
        return { company_id: "b" };
      },
      "PATCH /me": ({ body }: { body: { locale: "th" | "en" } }) => {
        backend.me = { ...backend.me!, locale: body.locale };
        return null;
      },
    });
    const accepted: unknown[] = [];
    return { backend, accepted };
  }

  it("AC-IAM-47 somebody with an account signs in and joins", async () => {
    const { accepted } = invited(true);
    const app = open("/invitation#token=inv");
    expect(await screen.findByText(/You are invited to join Company B/)).toBeInTheDocument();
    expect(app.address()).toBe("/invitation");
    expect(screen.queryByLabelText("New password")).toBeNull();
    expect(screen.getByLabelText("Email")).toHaveValue(ANN.email);
    await signIn(ANN.email);
    await press("Join");
    await screen.findByText("Hello, Ann");
    expect(app.at()).toBe("/c/b");
    expect(accepted).toEqual([{ token: "inv" }]);
    await userEvent.click(screen.getByRole("button", { name: "Company B, switch company" }));
    expect(await screen.findByRole("link", { name: "Company A" })).toBeInTheDocument();
  });

  it("AC-IAM-48 for another account it says whose it is", async () => {
    const { backend, accepted } = invited(true);
    backend.me = BOB;
    open("/invitation#token=inv");
    expect(
      await screen.findByText(/is for ann@example.com, but bob@example.com is signed in/),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Join" })).toBeNull();
    await press("Sign out and use the other account");
    await signIn(ANN.email);
    expect(accepted).toEqual([]);
    await press("Join");
    await screen.findByText("Hello, Ann");
    expect(accepted).toHaveLength(1);
  });

  it("AC-COM-32 a new account keeps the language of the page", async () => {
    const { backend, accepted } = invited(false);
    act(() => useLanguage.getState().setLang("en"));
    const app = open("/invitation#token=inv");
    await type("Your name", "Ann");
    await type("New password", "a-good-password");
    await type("Repeat the password", "a-good-password");
    await press("Create account and join");
    await screen.findByText("Hello, Ann");
    expect(app.at()).toBe("/c/b");
    expect(accepted).toEqual([{ token: "inv", name: "Ann", password: "a-good-password" }]);
    expect(backend.me?.locale).toBe("en"); // Thai without the choice
    expect(document.documentElement.lang).toBe("en");
  });

  it("that was withdrawn is explained", async () => {
    new Backend({ "POST /auth/invitation/open": () => refusal(410, "link_invalid") });
    open("/invitation#token=old");
    expect(await screen.findByText(/This link is not valid/)).toBeInTheDocument();
    expect(screen.getByText(/ask the person who invited you/)).toBeInTheDocument();
  });

  it("withdrawn while the page is open is explained after joining", async () => {
    const { backend } = invited(true);
    backend.me = ANN;
    open("/invitation#token=inv");
    const join = await screen.findByRole("button", { name: "Join" });
    backend.handlers["POST /auth/invitation/accept"] = backend.handlers[
      "POST /auth/invitation/open"
    ] = () => refusal(410, "link_invalid");
    await userEvent.click(join);
    expect(await screen.findByText(/This link is not valid/)).toBeInTheDocument();
  });
});

describe("my account", () => {
  it("AC-IAM-59 changes the password", async () => {
    const backend = new Backend({
      "PUT /me/password": ({ body }: { body: { current_password: string } }) =>
        body.current_password === "right"
          ? null
          : refusal(422, "wrong_password", { fields: ["current_password"] }),
    });
    backend.me = ANN;
    const app = open("/account");
    await type("Current password", "wrong");
    await type("New password", "a-good-password");
    await type("Repeat the password", "a-good-password");
    await press("Change password");
    expect(await screen.findByText("This is not your current password.")).toBeInTheDocument();
    await type("Current password", "right");
    await press("Change password");
    expect(await screen.findByText(/Your other devices are signed out/)).toBeInTheDocument();
    expect(screen.getByLabelText("New password")).toHaveValue("");
    expect(app.at()).toBe("/account");
  });

  it("AC-COM-18 opens without a company, and changes the name", async () => {
    const backend: Backend = new Backend({
      "PATCH /me": ({ body }: { body: { name: string } }) => {
        backend.me = { ...backend.me!, name: body.name.trim() };
        return null;
      },
    });
    backend.me = { ...ANN, companies: [] };
    open("/");
    await userEvent.click(await screen.findByRole("button", { name: "Ann" }));
    await userEvent.click(await screen.findByRole("link", { name: "My account" }));
    await type("Name", "Ann Lee ");
    await press("Save name");
    expect(await screen.findByText("The name is saved.")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Ann Lee" })).toBeInTheDocument();
  });

  it("asks before a typed name is lost", async () => {
    new Backend().me = ANN;
    const app = open("/account");
    await type("Name", "Anna");
    await userEvent.click(screen.getByRole("link", { name: "Companies" }));
    await press("Discard changes");
    await waitFor(() => expect(app.at()).toBe("/c/a"));
  });
});
