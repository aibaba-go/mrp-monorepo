import type { MESSAGE_KEYS } from "./generated/constants";

/** Why a request failed: a reason of the backend, or that no usable answer came. */
export type MessageKey = (typeof MESSAGE_KEYS)[number] | "error.network" | "error.unavailable";

export class ApiError extends Error {
  constructor(
    /** 0 when no answer came. */
    readonly status: number,
    readonly code: string,
    readonly messageKey: MessageKey,
    readonly fields: string[] = [],
    readonly details: Record<string, string | number> = {},
    /** Names the log entries of this request; for the support staff. */
    readonly requestId?: string,
  ) {
    super(code);
  }
}

type Listener = (error: ApiError) => void;
const listeners = new Set<Listener>();

/** Hears of every failed call; for what concerns the whole page, like an ended session. */
export function onApiError(listener: Listener): () => void {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

interface Result<T> {
  data?: T;
  error?: unknown;
  response: Response;
}

/** FR-PLAT-02 */
interface ErrorBody {
  code: string;
  message_key: MessageKey;
  request_id: string;
  fields: string[] | null;
  details: Record<string, string | number> | null;
}

function isErrorBody(body: unknown): body is ErrorBody {
  return typeof body === "object" && body !== null && "message_key" in body;
}

function toError({ response, error: body }: Result<unknown>): ApiError {
  // no error of ours: an answer of a proxy while the backend is away
  if (!isErrorBody(body))
    return new ApiError(response.status, "unavailable", "error.unavailable");
  return new ApiError(
    response.status,
    body.code,
    body.message_key,
    body.fields ?? [],
    body.details ?? {},
    body.request_id,
  );
}

/** Awaits a request of the client: its data, or an ApiError. */
export async function call<T>(request: Promise<Result<T>>): Promise<T> {
  let failure: ApiError;
  try {
    const result = await request;
    if (result.response.ok) return result.data as T;
    failure = toError(result);
  } catch {
    failure = new ApiError(0, "network", "error.network");
  }
  for (const listener of listeners) listener(failure);
  throw failure;
}
