import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import { EMPTY_TODAY, fakeApi, renderAt } from "../test/helpers";

afterEach(() => {
  vi.unstubAllGlobals();
});

const USER = { id: "u1", email: "made-up@example.com", name: null, timezone: "Asia/Kolkata", set_up: true };

test("asking for a link says the same thing whether or not there's an account", async () => {
  const calls = fakeApi({ "POST /auth/sign-in": { status: 202, body: { detail: "ignored" } } });
  renderAt("/sign-in");

  await userEvent.type(screen.getByLabelText("Email"), " made-up@example.com ");
  await userEvent.click(screen.getByRole("button", { name: "Email me a link" }));

  expect(await screen.findByRole("status")).toHaveProperty(
    "textContent",
    "If that email has an account, a sign-in link is on its way. It works once, for 15 minutes.",
  );
  expect(calls).toEqual([{ method: "POST", path: "/auth/sign-in", body: { email: "made-up@example.com" } }]);
});

test("a network that asked for too many links is told to wait, and the email stays", async () => {
  fakeApi({ "POST /auth/sign-in": { status: 429, body: { detail: "made-up detail the page never shows" } } });
  renderAt("/sign-in");

  await userEvent.type(screen.getByLabelText("Email"), "made-up@example.com");
  await userEvent.click(screen.getByRole("button", { name: "Email me a link" }));

  expect(await screen.findByRole("alert")).toHaveProperty(
    "textContent",
    "Too many sign-in requests from this network. Please try again in an hour.",
  );
  expect(screen.getByLabelText("Email")).toHaveProperty("value", "made-up@example.com");
  expect(screen.queryByRole("status")).toBeNull();
});

test("a link's token is sent once and the address leaves the history", async () => {
  const calls = fakeApi({
    "POST /auth/verify": { status: 200, body: USER },
    "GET /auth/me": { status: 200, body: USER },
    ...EMPTY_TODAY,
  });

  renderAt("/sign-in#token=made-up-token");

  expect(await screen.findByRole("heading", { name: "Today" })).toBeDefined();
  expect(screen.getByTestId("address").textContent).toBe("REPLACE /");
  // Once, though StrictMode runs the effect twice.
  expect(calls.filter((c) => c.path === "/auth/verify")).toEqual([
    { method: "POST", path: "/auth/verify", body: { token: "made-up-token" } },
  ]);
});

test("a used or expired link says so and offers a new one", async () => {
  fakeApi({ "POST /auth/verify": { status: 400, body: { detail: "This sign-in link is invalid or has expired" } } });

  renderAt("/sign-in#token=used-token");

  expect(await screen.findByRole("alert")).toHaveProperty(
    "textContent",
    "This sign-in link has expired or was already used.",
  );
  expect(screen.getByRole("link", { name: "Get a new link" }).getAttribute("href")).toBe("/sign-in");
});

test("a link that can't reach the API says so", async () => {
  fakeApi({ "POST /auth/verify": "offline" });

  renderAt("/sign-in#token=made-up-token");

  expect(await screen.findByRole("alert")).toHaveProperty(
    "textContent",
    "Couldn't reach Nudge. Check your connection and try again.",
  );
});

test("sign-in links to sign-up", () => {
  fakeApi({});
  renderAt("/sign-in");

  expect(screen.getByRole("link", { name: "Create an account" }).getAttribute("href")).toBe("/sign-up");
});
