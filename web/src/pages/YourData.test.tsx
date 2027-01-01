import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import { OFFLINE } from "../errors";
import { fakeApi, renderAt } from "../test/helpers";
import { BY_LINK, DELETE_ABOUT, DELETED, DOWNLOAD_ABOUT, LINK_SENT, TOO_MANY_LINKS, TYPE_IT } from "./YourData";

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
const askButton = () => deleteForm().getByRole("button", { name: "Email me a link to delete it" });
const typeIt = (words: string) => userEvent.type(deleteForm().getByLabelText(TYPE_IT), words);
const posts = (calls: ReturnType<typeof fakeApi>) => calls.filter((c) => c.method === "POST");

test("the data downloads from a link to the API, saying what's in it", async () => {
  openSettings();
  const section = await yourData();

  expect(section.getByText(DOWNLOAD_ABOUT)).toBeDefined();
  const link = section.getByRole("link", { name: "Download my data" });
  expect(link.getAttribute("href")).toBe("/api/account/export");
  expect(link.hasAttribute("download")).toBe(true);
});

test("deleting says what it deletes, what it can't reach and that it takes a link, and waits for the words", async () => {
  const calls = openSettings();
  await yourData();

  for (const line of [...DELETE_ABOUT, BY_LINK]) expect(deleteForm().getByText(line)).toBeDefined();
  expect(TYPE_IT).toBe('To delete your account, type "delete my account".');
  expect(askButton()).toHaveProperty("disabled", true);
  await typeIt("delete my");
  expect(askButton()).toHaveProperty("disabled", true);
  await userEvent.click(askButton());
  expect(posts(calls)).toEqual([]);
});

test.each(["delete my account", "  Delete My Account "])(
  "once %j is typed, it emails a link and stays on Settings",
  async (words) => {
    const calls = openSettings({ "POST /account/delete-link": { status: 202, body: { detail: "sent" } } });
    await yourData();

    await typeIt(words);
    await userEvent.click(askButton());

    expect(await deleteForm().findByRole("status")).toHaveProperty("textContent", LINK_SENT);
    // The API's own words are sent, whatever the case typed.
    expect(posts(calls)).toEqual([{ method: "POST", path: "/account/delete-link", body: { confirm: "delete my account" } }]);
    expect(screen.getByRole("heading", { name: "Settings" })).toBeDefined();
    // Cleared, so another link takes typing the words again.
    expect(deleteForm().getByLabelText(TYPE_IT)).toHaveProperty("value", "");
    expect(askButton()).toHaveProperty("disabled", true);
  },
);

test("at the hourly limit it says so, and keeps the words", async () => {
  openSettings({ "POST /account/delete-link": { status: 429, body: { detail: "Too many" } } });
  await yourData();

  await typeIt("delete my account");
  await userEvent.click(askButton());

  expect(await deleteForm().findByRole("alert")).toHaveProperty("textContent", TOO_MANY_LINKS);
  expect(deleteForm().queryByRole("status")).toBeNull();
  expect(deleteForm().getByLabelText(TYPE_IT)).toHaveProperty("value", "delete my account");
});

test("signed out meanwhile, it goes to sign-in without saying anything was deleted", async () => {
  openSettings({ "POST /account/delete-link": { status: 401, body: { detail: "Not signed in" } } });
  await yourData();

  await typeIt("delete my account");
  await userEvent.click(askButton());

  expect(await screen.findByRole("heading", { name: "Sign in to Nudge" })).toBeDefined();
  expect(screen.queryByText(DELETED)).toBeNull();
});

test("if no link can be sent, it says so and can be tried again", async () => {
  openSettings({ "POST /account/delete-link": "offline" });
  await yourData();

  await typeIt("delete my account");
  await userEvent.click(askButton());

  expect(await deleteForm().findByRole("alert")).toHaveProperty("textContent", OFFLINE);
  expect(askButton()).toHaveProperty("disabled", false);
});

test("it can't be pressed again while asking", async () => {
  openSettings();
  await yourData();
  const fetch = globalThis.fetch;
  const held = vi.fn(() => new Promise<Response>(() => {}));
  vi.stubGlobal("fetch", (url: string, init: RequestInit) =>
    url.endsWith("/account/delete-link") ? held() : fetch(url, init),
  );

  await typeIt("delete my account");
  await userEvent.click(askButton());

  expect(askButton()).toHaveProperty("disabled", true);
  await userEvent.click(askButton());
  expect(held).toHaveBeenCalledTimes(1);
});
