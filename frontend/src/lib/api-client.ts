import { env } from "@/lib/env";
import type { ApiErrorResponse } from "@/types/api";

/** Error thrown for any failed API call (network, timeout or non-2xx response). */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number | null,
    readonly code: string,
    readonly requestId: string | null = null,
    readonly details?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

type QueryValue = string | number | boolean;
export type QueryParams = Record<string, QueryValue | readonly QueryValue[] | undefined>;

export interface RequestOptions extends Omit<RequestInit, "body"> {
  /** JSON-serialisable request body. */
  body?: unknown;
  /** Query string parameters; undefined values are skipped, arrays repeat the key. */
  query?: QueryParams;
  /** Request timeout in milliseconds (default 10s). */
  timeoutMs?: number;
}

function buildUrl(path: string, query?: RequestOptions["query"]): string {
  const url = new URL(`${env.apiBaseUrl}/${path.replace(/^\/+/, "")}`);
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value === undefined) continue;
    const values: readonly QueryValue[] = Array.isArray(value) ? value : [value as QueryValue];
    for (const v of values) url.searchParams.append(key, String(v));
  }
  return url.toString();
}

function isErrorEnvelope(value: unknown): value is ApiErrorResponse {
  return (
    typeof value === "object" &&
    value !== null &&
    "error" in value &&
    typeof (value as ApiErrorResponse).error?.message === "string"
  );
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { body, query, timeoutMs = 10_000, headers, signal, ...init } = options;

  const timeoutSignal = AbortSignal.timeout(timeoutMs);
  const combinedSignal = signal ? AbortSignal.any([signal, timeoutSignal]) : timeoutSignal;

  let response: Response;
  try {
    response = await fetch(buildUrl(path, query), {
      ...init,
      headers: {
        Accept: "application/json",
        ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
        ...headers,
      },
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: combinedSignal,
    });
  } catch (cause) {
    if (timeoutSignal.aborted) {
      throw new ApiError("The request timed out.", null, "timeout");
    }
    if (signal?.aborted) throw cause;
    throw new ApiError("Unable to reach the MedSignal API.", null, "network_error");
  }

  const payload: unknown =
    response.status === 204 ? undefined : await response.json().catch(() => undefined);

  if (!response.ok) {
    if (isErrorEnvelope(payload)) {
      const { code, message, request_id, details } = payload.error;
      throw new ApiError(message, response.status, code, request_id ?? null, details);
    }
    throw new ApiError(
      `Request failed with status ${response.status}.`,
      response.status,
      "http_error",
      response.headers.get("X-Request-ID"),
      payload,
    );
  }

  return payload as T;
}

/** Thrown when a response does not match the expected contract. */
export function invalidResponse(what: string): ApiError {
  return new ApiError(`Unexpected ${what} response from the MedSignal API.`, null, "invalid_response");
}

export const apiClient = {
  get: <T>(path: string, options?: Omit<RequestOptions, "body">) =>
    request<T>(path, { ...options, method: "GET" }),
  post: <T>(path: string, body?: unknown, options?: RequestOptions) =>
    request<T>(path, { ...options, method: "POST", body }),
  put: <T>(path: string, body?: unknown, options?: RequestOptions) =>
    request<T>(path, { ...options, method: "PUT", body }),
  patch: <T>(path: string, body?: unknown, options?: RequestOptions) =>
    request<T>(path, { ...options, method: "PATCH", body }),
  delete: <T>(path: string, options?: RequestOptions) =>
    request<T>(path, { ...options, method: "DELETE" }),
};
