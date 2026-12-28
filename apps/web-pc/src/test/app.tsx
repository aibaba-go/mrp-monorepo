import { AppProviders, page, useLanguage } from "@mrp/ui";
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router";
import { vi } from "vitest";

import type { Me, MyCompany } from "../layout/company";
import { routes } from "../routes";

export const ALL = ["members", "roles"].flatMap((r) =>
  ["read", "create", "update", "delete"].map((action) => `${r}:${action}`),
);

export function company(id: string, name: string, permissions = ALL, preset = "administrator") {
  const role = {
    id: `role-${id}`,
    name: null,
    preset,
    is_administrator: preset === "administrator",
  };
  return { id, name, role, permissions } satisfies MyCompany;
}

export const ANN: Me = {
  id: "ann",
  name: "Ann",
  email: "ann@example.com",
  locale: "en",
  companies: [company("a", "Company A")],
};
export const BOB: Me = { ...ANN, id: "bob", name: "Bob", email: "bob@example.com" };

export function refusal(status: number, code: string, more: object = {}): Response {
  const body = { code, message_key: `error.${code}`, request_id: "r-77", fields: null, details: null };
  return Response.json({ ...body, ...more }, { status });
}

type Answer = Response | object | null | undefined;
type Handler = (request: { body: never; company: string | null }) => Answer | Promise<Answer>;

/** A backend for the pages: who is signed in, and answers by "METHOD /path". */
export class Backend {
  /** Null: nobody is signed in. */
  me: Me | null = null;
  /** Everybody who can sign in, all with the password "right". */
  people = [ANN, BOB];
  log: string[] = [];
  offline = false;

  constructor(public handlers: Record<string, Handler> = {}) {
    vi.stubGlobal("fetch", (request: Request) => this.fetch(request));
  }

  private async fetch(request: Request): Promise<Response> {
    if (this.offline) throw new TypeError("Failed to fetch");
    const path = new URL(request.url).pathname.replace("/api/v1", "");
    const name = `${request.method} ${path}`;
    this.log.push(name);
    const text = await request.text();
    const body = (text ? JSON.parse(text) : undefined) as never;
    const handler = this.handlers[name];
    if (path === "/health/ready")
      return Response.json({ status: "ok", version: "abc123", database: "ok", draining: false });
    if (name === "POST /auth/sign-in" && !handler) return this.signIn(body);
    if (name === "POST /auth/sign-out") {
      this.me = null;
      return new Response(null, { status: 204 });
    }
    if (!this.me && !path.startsWith("/auth/")) return refusal(401, "not_signed_in");
    if (name === "GET /me" && !handler) return Response.json(this.me);
    const answer = await handler?.({ body, company: request.headers.get("X-Tenant-Id") });
    if (answer instanceof Response) return answer;
    if (!handler) return refusal(404, "not_found");
    return answer ? Response.json(answer) : new Response(null, { status: 204 });
  }

  private signIn(body: { email: string; password: string }): Response {
    const person = this.people.find((p) => p.email === body.email);
    if (!person || body.password !== "right") return refusal(401, "invalid_credentials");
    this.me = person;
    return new Response(null, { status: 204 });
  }

  count(name: string): number {
    return this.log.filter((entry) => entry === name).length;
  }
}

/** The whole application at an address. `left` holds the full page loads it asked for. */
export function open(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  const left: string[] = [];
  vi.spyOn(page, "go").mockImplementation((to) => {
    page.leaving = true;
    left.push(to);
  });
  render(
    <AppProviders>
      <RouterProvider router={router} />
    </AppProviders>,
  );
  const address = () => {
    const { pathname, search, hash } = router.state.location;
    return pathname + search + hash;
  };
  return { left, address, at: () => router.state.location.pathname, goTo: router.navigate };
}

export async function signIn(email: string, password = "right") {
  const user = userEvent.setup();
  const name = await screen.findByLabelText("Email");
  await user.clear(name);
  await user.type(name, email);
  await user.type(screen.getByLabelText("Password"), password);
  await user.click(screen.getByRole("button", { name: "Sign in" }));
}

export function startFresh() {
  localStorage.clear();
  page.leaving = false;
  act(() => useLanguage.getState().setLang("en"));
}

export function cleanUp() {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
}
