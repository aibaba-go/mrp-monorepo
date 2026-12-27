import { describe, expect, it } from "vitest";

import { createApiClient } from "./client";
import { getBackendStatus } from "./readiness";

const answer = (status: number, body: string, type = "application/json") =>
  createApiClient({
    baseUrl: "http://x",
    fetch: async () => new Response(body, { status, headers: { "Content-Type": type } }),
  });

const ready = (status: string) =>
  JSON.stringify({ status, version: "abc", database: "ok", draining: false });

describe("getBackendStatus", () => {
  it("ok with the version", async () => {
    expect(await getBackendStatus(answer(200, ready("ok")))).toEqual({ state: "ok", version: "abc" });
  });

  it("unavailable when the backend says so", async () => {
    expect(await getBackendStatus(answer(503, ready("unavailable")))).toEqual({
      state: "unavailable",
      version: "abc",
    });
  });

  it.each([
    ["a proxy error page", answer(502, "<html>Bad Gateway</html>", "text/html")],
    ["another JSON body", answer(200, '{"hello":1}')],
    [
      "a failed connection",
      createApiClient({
        baseUrl: "http://x",
        fetch: async () => {
          throw new TypeError("Failed to fetch");
        },
      }),
    ],
  ])("unreachable for %s", async (_, client) => {
    expect(await getBackendStatus(client)).toEqual({ state: "unreachable" });
  });
});
