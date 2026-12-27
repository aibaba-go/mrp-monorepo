import type { ApiClient } from "./client";
import type { components } from "./generated/schema";

type ReadyResponse = components["schemas"]["ReadyResponse"];

export type BackendStatus =
  | { state: "ok" | "unavailable"; version: string }
  | { state: "unreachable" };

function isReadyBody(body: unknown): body is ReadyResponse {
  if (typeof body !== "object" || body === null) return false;
  const b = body as Record<string, unknown>;
  return (b.status === "ok" || b.status === "unavailable") && typeof b.version === "string";
}

/** Never throws: network errors, proxy error pages and unexpected bodies are "unreachable". */
export async function getBackendStatus(client: ApiClient): Promise<BackendStatus> {
  try {
    const { data, error, response } = await client.GET("/api/v1/health/ready");
    const body: unknown = response.ok ? data : error;
    if (!isReadyBody(body)) return { state: "unreachable" };
    const ok = response.ok && body.status === "ok";
    return { state: ok ? "ok" : "unavailable", version: body.version };
  } catch {
    return { state: "unreachable" };
  }
}
