// Talking to the API: one small function every screen uses.
//
// Requests go to /api/..., which Vite forwards to the API locally, so they
// stay on the dashboard's own site and carry the sign-in cookie. The
// response types come from schema.d.ts, generated from the API's own schema,
// so a field renamed in the API breaks the type check here.
import type { components } from "./schema";

// The API's response and request shapes, e.g. Schemas["UserOut"].
export type Schemas = components["schemas"];

// Every failure comes out as this, so a screen has one thing to handle.
export class ApiError extends Error {
  // status is 0 when the API couldn't be reached at all. detail is the API's
  // own message when it sent one as text (they're fixed text, never data),
  // and null otherwise, e.g. for a validation error's list of problems.
  constructor(
    readonly status: number,
    readonly detail: string | null,
  ) {
    super(status === 0 ? "Couldn't reach the API" : `The API answered ${status}`);
    this.name = "ApiError";
  }
}

// Where the API is, from the browser's side. Also for the few links that
// open an API page directly, like the printable summary.
export const API_BASE = "/api";

export type Method = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

export async function request<T>(method: Method, path: string, body?: unknown): Promise<T> {
  return (await requestWithStatus<T>(method, path, body)).body;
}

// The same, for the few routes whose success status means something, e.g.
// 201 for added against 200 for already there.
export async function requestWithStatus<T>(
  method: Method,
  path: string,
  body?: unknown,
): Promise<{ status: number; body: T }> {
  return send<T>(method, path, body === undefined ? undefined : { type: "application/json", data: JSON.stringify(body) });
}

// A file as the whole request body, e.g. a lab report PDF. Its type is said
// outright: a picked file's own type can be empty.
export async function sendFile<T>(path: string, file: Blob, type: string): Promise<T> {
  return (await send<T>("POST", path, { type, data: file })).body;
}

async function send<T>(
  method: Method,
  path: string,
  body?: { type: string; data: string | Blob },
): Promise<{ status: number; body: T }> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": body.type },
      body: body?.data,
      credentials: "same-origin",
    });
  } catch {
    throw new ApiError(0, null);
  }
  if (!response.ok) {
    throw new ApiError(response.status, await detailOf(response));
  }
  if (response.status === 204) {
    return { status: 204, body: undefined as T };
  }
  return { status: response.status, body: (await response.json()) as T };
}

async function detailOf(response: Response): Promise<string | null> {
  try {
    const body: unknown = await response.json();
    if (typeof body === "object" && body !== null && "detail" in body) {
      return typeof body.detail === "string" ? body.detail : null;
    }
  } catch {
    // Not JSON: nothing to show.
  }
  return null;
}
