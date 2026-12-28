import { expect, it, vi } from "vitest";

import { ApiError, call, onApiError } from "./call";
import { createApiClient } from "./client";

const client = (answer: () => Promise<Response>, companyId?: string) => {
  const fetch = vi.fn<(request: Request) => Promise<Response>>(answer);
  return { fetch, api: createApiClient({ baseUrl: "http://test", fetch, companyId }) };
};
const failure = (request: Promise<unknown>) =>
  request.then(
    () => undefined,
    (error: ApiError) => error,
  );

it("marks its requests and names the company", async () => {
  const { api, fetch } = client(async () => Response.json([]), "company-a");
  expect(await call(api.GET("/api/v1/members"))).toEqual([]);
  const request = fetch.mock.calls[0]![0];
  expect(request.headers.get("X-Requested-With")).toBe("mrp");
  expect(request.headers.get("X-Tenant-Id")).toBe("company-a");
});

it("names no company unless there is one", async () => {
  const { api, fetch } = client(async () => new Response(null, { status: 204 }));
  await call(api.POST("/api/v1/auth/sign-out"));
  expect(fetch.mock.calls[0]![0].headers.has("X-Tenant-Id")).toBe(false);
});

it("turns a refusal into an error with its reason, and tells the listeners", async () => {
  const body = {
    code: "name_taken",
    message_key: "error.name_taken",
    request_id: "r-1",
    fields: null,
    details: null,
  };
  const { api } = client(async () => Response.json(body, { status: 409 }));
  const heard: string[] = [];
  const stop = onApiError((error) => heard.push(error.code));
  const error = await failure(call(api.GET("/api/v1/me")));
  stop();
  await failure(call(api.GET("/api/v1/me")));
  expect(error).toMatchObject({ status: 409, messageKey: "error.name_taken", requestId: "r-1" });
  expect(error).toMatchObject({ fields: [], details: {} });
  expect(heard).toEqual(["name_taken"]);
});

it.each([
  ["no connection", () => Promise.reject(new TypeError("Failed to fetch")), 0, "error.network"],
  ["a proxy", async () => new Response("Bad gateway", { status: 502 }), 502, "error.unavailable"],
])("an answer that is not ours: %s", async (_, answer, status, messageKey) => {
  const { api } = client(answer as () => Promise<Response>);
  expect(await failure(call(api.GET("/api/v1/me")))).toMatchObject({ status, messageKey });
});
