import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import { EMPTY_TODAY, fakeApi, renderAt } from "./test/helpers";

afterEach(() => {
  vi.unstubAllGlobals();
});

const SET_UP = { id: "u1", email: "made-up@example.com", name: "Asha", timezone: "Asia/Kolkata", set_up: true };
const NOT_SET_UP = { ...SET_UP, name: null, set_up: false };
const CATALOG = { core: [{ key: "bloating", label: "Bloating" }], packs: [] };

const address = () => screen.getByTestId("address").textContent;

test("someone signed out is sent to sign in", async () => {
  fakeApi({ "GET /auth/me": { status: 401, body: { detail: "Not signed in" } } });

  renderAt("/");

  expect(await screen.findByRole("heading", { name: "Sign in to Nudge" })).toBeDefined();
  expect(address()).toBe("REPLACE /sign-in");
});

test("someone not set up is sent to setup, with no menu", async () => {
  fakeApi({ "GET /auth/me": { status: 200, body: NOT_SET_UP }, "GET /catalog": { status: 200, body: CATALOG } });

  renderAt("/");

  expect(await screen.findByRole("heading", { name: "Set up Nudge" })).toBeDefined();
  expect(address()).toBe("REPLACE /setup");
  expect(screen.queryByRole("navigation")).toBeNull();
  expect(screen.getByRole("button", { name: "Sign out" })).toBeDefined();
});

test("someone set up goes to Today, with the menu, and can't go back to setup", async () => {
  fakeApi({ "GET /auth/me": { status: 200, body: SET_UP }, ...EMPTY_TODAY });

  renderAt("/setup");

  expect(await screen.findByRole("heading", { name: "Today" })).toBeDefined();
  expect(address()).toBe("REPLACE /");
  const menu = within(screen.getByRole("navigation", { name: "Main" }));
  expect(menu.getByRole("link", { name: "Today" }).getAttribute("href")).toBe("/");
});

test("the menu marks the page you're on, and only that one", async () => {
  fakeApi({ "GET /auth/me": { status: 200, body: SET_UP }, ...EMPTY_TODAY });
  renderAt("/");
  await screen.findByRole("heading", { name: "Today" });
  const menu = within(screen.getByRole("navigation", { name: "Main" }));
  const current = () =>
    menu.getAllByRole("link").filter((link) => link.getAttribute("aria-current") === "page").map((link) => link.textContent);

  expect(current()).toEqual(["Today"]);

  fakeApi({
    "GET /auth/me": { status: 200, body: SET_UP },
    "GET /insights": { status: 200, body: [] },
  });
  await userEvent.click(menu.getByRole("link", { name: "Patterns" }));

  // Today is "/", but it isn't current on every page.
  await screen.findByRole("heading", { level: 1, name: "Possible patterns" });
  expect(current()).toEqual(["Patterns"]);
});

test.each([
  ["offline" as const, "Couldn't reach Nudge. Check your connection and try again."],
  [{ status: 500 }, "Something went wrong. Please try again."],
])("if the API can't say who's signed in, it can be asked again", async (answer, message) => {
  fakeApi({ "GET /auth/me": answer });
  renderAt("/");

  expect(await screen.findByRole("alert")).toHaveProperty("textContent", message);
  fakeApi({ "GET /auth/me": { status: 200, body: SET_UP }, ...EMPTY_TODAY });
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));

  expect(await screen.findByRole("heading", { name: "Today" })).toBeDefined();
});

test("signing out ends the session and goes to sign in", async () => {
  const calls = fakeApi({ "GET /auth/me": { status: 200, body: SET_UP }, ...EMPTY_TODAY, "POST /auth/sign-out": { status: 204 } });
  renderAt("/");
  await screen.findByRole("heading", { name: "Today" });

  await userEvent.click(screen.getByRole("button", { name: "Sign out" }));

  expect(await screen.findByRole("heading", { name: "Sign in to Nudge" })).toBeDefined();
  expect(address()).toBe("REPLACE /sign-in");
  expect(calls.at(-1)).toEqual({ method: "POST", path: "/auth/sign-out", body: undefined });
});

test("if signing out fails, it says so and stays", async () => {
  fakeApi({ "GET /auth/me": { status: 200, body: SET_UP }, ...EMPTY_TODAY, "POST /auth/sign-out": "offline" });
  renderAt("/");
  await screen.findByRole("heading", { name: "Today" });

  await userEvent.click(screen.getByRole("button", { name: "Sign out" }));

  expect(await screen.findByRole("alert")).toHaveProperty(
    "textContent",
    "Couldn't reach Nudge. Check your connection and try again.",
  );
  expect(screen.getByRole("heading", { name: "Today" })).toBeDefined();
});

test("an unknown address says so, without asking who's signed in", async () => {
  const calls = fakeApi({});

  renderAt("/no-such-page");

  expect(screen.getByRole("heading", { name: "Page not found" })).toBeDefined();
  expect(screen.getByRole("link", { name: "Go to the start" }).getAttribute("href")).toBe("/");
  expect(calls).toEqual([]);
});
