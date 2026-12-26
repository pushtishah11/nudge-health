import { afterEach, expect, test, vi } from "vitest";

import { ApiError, request } from "./client";

function answer(status: number, body?: unknown) {
  const fetch = vi.fn().mockResolvedValue(
    new Response(body === undefined ? null : typeof body === "string" ? body : JSON.stringify(body), {
      status,
    }),
  );
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

test("a GET goes to /api with the cookie and returns the JSON", async () => {
  const fetch = answer(200, { id: "u1", set_up: true });

  const body = await request("GET", "/auth/me");

  expect(body).toEqual({ id: "u1", set_up: true });
  expect(fetch).toHaveBeenCalledWith("/api/auth/me", {
    method: "GET",
    headers: undefined,
    body: undefined,
    credentials: "same-origin",
  });
});

test("a body is sent as JSON", async () => {
  const fetch = answer(202, { detail: "Check your email" });

  await request("POST", "/auth/sign-in", { email: "made-up@example.com" });

  expect(fetch).toHaveBeenCalledWith("/api/auth/sign-in", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: '{"email":"made-up@example.com"}',
    credentials: "same-origin",
  });
});

test("no content comes back as undefined", async () => {
  answer(204);

  expect(await request("DELETE", "/doctor-questions/q1")).toBeUndefined();
});

test("an error keeps the API's message", async () => {
  answer(400, { detail: "This sign-in link is invalid or has expired" });

  const error = await request("POST", "/auth/verify", { token: "t" }).catch((e: unknown) => e);

  expect(error).toBeInstanceOf(ApiError);
  expect(error).toMatchObject({ status: 400, detail: "This sign-in link is invalid or has expired" });
});

test.each([
  ["a list of validation problems", { detail: [{ msg: "field required" }] }],
  ["a body that isn't JSON", "Internal Server Error"],
  ["no body", undefined],
])("an error with %s has no message", async (_, body) => {
  answer(422, body);

  await expect(request("GET", "/summary")).rejects.toMatchObject({ status: 422, detail: null });
});

test("an API that can't be reached is status 0", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));

  await expect(request("GET", "/auth/me")).rejects.toMatchObject({ status: 0, detail: null });
});
