import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider, type RouteObject } from "react-router";
import { vi } from "vitest";

import { AppProviders, page, useLanguage } from "../index";

export function refusal(status: number, code: string, more: object = {}): Response {
  const body = { code, message_key: `error.${code}`, request_id: "r-77", fields: null, details: null };
  return Response.json({ ...body, ...more }, { status });
}

type Answer = Response | object | null | undefined | void;
export type Handler = (request: {
  body: never;
  /** The company that the request is about. */
  company: string | null;
  headers: Headers;
  query: URLSearchParams;
}) => Answer | Promise<Answer>;

/** A backend for the pages of an application: who is signed in, and answers by "METHOD /path". */
export class FakeBackend<P extends object> {
  /** Null: nobody is signed in. */
  me: P | null = null;
  log: string[] = [];
  offline = false;

  constructor(
    /** Everybody who can sign in, all with the password "right". */
    public people: P[],
    public handlers: Record<string, Handler> = {},
    /** Before the paths about the person: "/admin" for operators. */
    private prefix = "",
  ) {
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
    if (name === `POST ${this.prefix}/auth/sign-in` && !handler) return this.signIn(body);
    if (name === `POST ${this.prefix}/auth/sign-out`) {
      this.me = null;
      return new Response(null, { status: 204 });
    }
    if (!this.me && !path.startsWith(`${this.prefix}/auth/`)) return refusal(401, "not_signed_in");
    if (name === `GET ${this.prefix}/me` && !handler) return Response.json(this.me);
    const answer = await handler?.({
      body,
      company: request.headers.get("X-Tenant-Id"),
      headers: request.headers,
      query: new URL(request.url).searchParams,
    });
    if (answer instanceof Response) return answer;
    if (!handler) return refusal(404, "not_found");
    return answer ? Response.json(answer) : new Response(null, { status: 204 });
  }

  private signIn({ password, ...who }: { password: string }): Response {
    const [name] = Object.values(who);
    const person = this.people.find((p) => Object.values(p).includes(name));
    if (!person || password !== "right") return refusal(401, "invalid_credentials");
    this.me = person;
    return new Response(null, { status: 204 });
  }

  count(name: string): number {
    return this.log.filter((entry) => entry === name).length;
  }
}

/** The whole application at an address. `left` holds the full page loads it asked for. */
export function openApp(routes: RouteObject[], path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  const left: string[] = [];
  const leave = (to: string) => {
    page.leaving = true;
    left.push(to);
  };
  vi.spyOn(page, "go").mockImplementation(leave);
  vi.spyOn(page, "replace").mockImplementation(leave);
  vi.spyOn(page, "openTab").mockImplementation(async (address) => void left.push(await address));
  render(
    <AppProviders>
      <RouterProvider router={router} />
    </AppProviders>,
  );
  const address = () => {
    const { pathname, search, hash } = router.state.location;
    return pathname + search + hash;
  };
  const goTo = (to: string | number) => router.navigate(to as string);
  return { left, address, at: () => router.state.location.pathname, goTo };
}

/** Fills in the sign-in form of a page or dialog. */
export async function signInAs(label: string, name: string, password = "right") {
  const user = userEvent.setup();
  const field = await screen.findByLabelText(label);
  await user.clear(field);
  await user.type(field, name);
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
