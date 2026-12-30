import { RESOURCES } from "@mrp/api-client";
import { FakeBackend, openApp, signInAs, type Handler } from "@mrp/ui/test/app";

import type { Me, MyCompany } from "../layout/company";
import { routes } from "../routes";

export { cleanUp, refusal, startFresh } from "@mrp/ui/test/app";

export const ALL = Object.entries(RESOURCES).flatMap(([resource, actions]) =>
  actions.map((action) => `${resource}:${action}`),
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
  visiting: false,
};
/** An operator inside company A. */
export const OPS: Me = { ...ANN, id: "ops", name: "ops1", email: "", visiting: true };
export const BOB: Me = { ...ANN, id: "bob", name: "Bob", email: "bob@example.com" };

export class Backend extends FakeBackend<Me> {
  constructor(handlers: Record<string, Handler> = {}) {
    super([ANN, BOB], handlers);
  }
}

export const open = (path: string) => openApp(routes, path);
export const signIn = (email: string, password?: string) => signInAs("Email", email, password);

/** Files that are given to the person. */
export function savedFiles(): string[] {
  const saved: string[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
    this: HTMLAnchorElement,
  ) {
    saved.push(this.download);
  });
  vi.stubGlobal(
    "URL",
    Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined }),
  );
  return saved;
}

export const pdfNamed = (name: string) =>
  new Response("%PDF-", {
    headers: {
      "Content-Type": "application/pdf",
      "Content-Disposition": `inline; filename="${name}"`,
    },
  });
