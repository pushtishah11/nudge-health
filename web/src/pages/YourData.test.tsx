import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import { OFFLINE } from "../errors";
import { fakeApi, renderAt } from "../test/helpers";
import { DELETE_ABOUT, DELETED, DOWNLOAD_ABOUT, TYPE_IT } from "./YourData";

afterEach(() => {
  vi.unstubAllGlobals();
});

const USER = { id: "u1", email: "made-up@example.com", name: "Asha", timezone: "Asia/Kolkata", set_up: true };
const SETTINGS = { name: "Asha", timezone: "Asia/Kolkata", packs: [], symptoms: [] };

function openSettings(answers: Parameters<typeof fakeApi>[0] = {}) {
  const calls = fakeApi({
    "GET /auth/me": { status: 200, body: USER },
    "GET /catalog": { status: 200, body: { core: [], packs: [], meal_tags: [] } },
    "GET /settings": { status: 200, body: SETTINGS },
    ...answers,
  });
  renderAt("/settings");
  return calls;
}
const yourData = async () => within(await screen.findByRole("region", { name: "Your data" }));
const deleteForm = () => within(screen.getByRole("form", { name: "Delete my account" }));
const deleteButton = () => deleteForm().getByRole("button", { name: "Delete my account" });
const typeIt = (words: string) => userEvent.type(deleteForm().getByLabelText(TYPE_IT), words);
const deletes = (calls: ReturnType<typeof fakeApi>) => calls.filter((c) => c.method === "DELETE");

test("the data downloads from a link to the API, saying what's in it", async () => {
  openSettings();
  const section = await yourData();

  expect(section.getByText(DOWNLOAD_ABOUT)).toBeDefined();
  const link = section.getByRole("link", { name: "Download my data" });
  expect(link.getAttribute("href")).toBe("/api/account/export");
  expect(link.hasAttribute("download")).toBe(true);
});

test("deleting says what it deletes and what it can't reach, and waits for the words", async () => {
  const calls = openSettings();
  await yourData();

  for (const line of DELETE_ABOUT) expect(deleteForm().getByText(line)).toBeDefined();
  expect(TYPE_IT).toBe('To delete your account, type "delete my account".');
  expect(deleteButton()).toHaveProperty("disabled", true);
  await typeIt("delete my");
  expect(deleteButton()).toHaveProperty("disabled", true);
  await userEvent.click(deleteButton());
  expect(deletes(calls)).toEqual([]);
});

test.each(["delete my account", "  Delete My Account "])(
  "once %j is typed, it deletes and goes to sign-in, which says so",
  async (words) => {
    const calls = openSettings({ "DELETE /account": { status: 204 } });
    await yourData();

    await typeIt(words);
    await userEvent.click(deleteButton());

    expect(await screen.findByRole("heading", { name: "Sign in to Nudge" })).toBeDefined();
    expect(screen.getByRole("status")).toHaveProperty("textContent", DELETED);
    // The API's own words are sent, whatever the case typed.
    expect(deletes(calls)).toEqual([{ method: "DELETE", path: "/account", body: { confirm: "delete my account" } }]);
    // Replaced, so Back doesn't return to a page for an account that's gone.
    expect(screen.getByTestId("address").textContent).toBe("REPLACE /sign-in");
  },
);

test("sign-in opened any other way doesn't say an account was deleted", async () => {
  fakeApi({});
  renderAt("/sign-in");

  await screen.findByRole("heading", { name: "Sign in to Nudge" });
  expect(screen.queryByText(DELETED)).toBeNull();
});

test("signed out meanwhile, it goes to sign-in without saying anything was deleted", async () => {
  openSettings({ "DELETE /account": { status: 401, body: { detail: "Not signed in" } } });
  await yourData();

  await typeIt("delete my account");
  await userEvent.click(deleteButton());

  expect(await screen.findByRole("heading", { name: "Sign in to Nudge" })).toBeDefined();
  expect(screen.queryByText(DELETED)).toBeNull();
});

test("if it can't be deleted, it says so and can be tried again", async () => {
  openSettings({ "DELETE /account": "offline" });
  await yourData();

  await typeIt("delete my account");
  await userEvent.click(deleteButton());

  expect(await deleteForm().findByRole("alert")).toHaveProperty("textContent", OFFLINE);
  expect(screen.getByRole("heading", { name: "Settings" })).toBeDefined();
  expect(deleteButton()).toHaveProperty("disabled", false);
});

test("it can't be pressed again while deleting", async () => {
  openSettings();
  await yourData();
  const fetch = globalThis.fetch;
  const held = vi.fn(() => new Promise<Response>(() => {}));
  vi.stubGlobal("fetch", (url: string, init: RequestInit) => (init.method === "DELETE" ? held() : fetch(url, init)));

  await typeIt("delete my account");
  await userEvent.click(deleteButton());

  expect(deleteButton()).toHaveProperty("disabled", true);
  await userEvent.click(deleteButton());
  expect(held).toHaveBeenCalledTimes(1);
});
