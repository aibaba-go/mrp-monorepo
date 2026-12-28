import createClient, { type Client } from "openapi-fetch";

import type { paths } from "./generated/schema";

export type ApiClient = Client<paths>;

export interface ApiClientOptions {
  /** Defaults to the page's own origin: Caddy or the Vite proxy routes /api to the backend. */
  baseUrl?: string;
  fetch?: (request: Request) => Promise<Response>;
  /** The company that all requests of this client are about. */
  companyId?: string;
}

export function createApiClient(options: ApiClientOptions = {}): ApiClient {
  const headers: Record<string, string> = { "X-Requested-With": "mrp" }; // see AC-IAM-20
  if (options.companyId) headers["X-Tenant-Id"] = options.companyId;
  return createClient<paths>({
    baseUrl: options.baseUrl ?? globalThis.location.origin,
    // looked up per call, so that tests can replace it
    fetch: options.fetch ?? ((request) => globalThis.fetch(request)),
    headers,
  });
}
