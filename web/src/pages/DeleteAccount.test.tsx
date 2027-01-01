import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import { OFFLINE } from "../errors";
import { fakeApi, renderAt } from "../test/helpers";
import { LINK_USED, NO_LINK } from "./DeleteAccount";
import { DELETE_ABOUT, DELETED } from "./YourData";

afterEach(() => {
  vi.unstubAllGlobals();
});

const LINK = "/delete-account#token=made-up-token";
const deleteForm = () => within(screen.getByRole("form", { name: "Delete my account" }));
const deleteButton = () => deleteForm().getByRole("button", { name: "Delete my account" });

test("opening the link deletes nothing until the button is pressed, signed in or not", async () => {
  // No GET /auth/me answer: the page doesn't ask who is signed in.
  const calls = fakeApi({});
  renderAt(LINK);

  expect(await screen.findByRole("heading", { name: "Delete your Nudge account" })).toBeDefined();
  for (const line of DELETE_ABOUT) expect(deleteForm().getByText(line)).toBeDefined();
  expect(screen.getByRole("link", { name: "Keep my account" }).getAttribute("href")).toBe("/");
  expect(calls).toEqual([]);
});

test("pressing it deletes with the link's token and goes to sign-in, which says so", async () => {
  const calls = fakeApi({ "POST /account/delete": { status: 204 } });
  renderAt(LINK);

  await userEvent.click(deleteButton());

  expect(await screen.findByRole("heading", { name: "Sign in to Nudge" })).toBeDefined();
  expect(screen.getByRole("status")).toHaveProperty("textContent", DELETED);
  expect(calls).toEqual([{ method: "POST", path: "/account/delete", body: { token: "made-up-token" } }]);
  // Replaced, so the link's address and its token leave the history.
  expect(screen.getByTestId("address").textContent).toBe("REPLACE /sign-in");
});

test("a used or expired link says so and points to Settings for a new one", async () => {
  fakeApi({ "POST /account/delete": { status: 400, body: { detail: "This link is invalid or has expired" } } });
  renderAt(LINK);

  await userEvent.click(deleteButton());

  expect(await screen.findByRole("alert")).toHaveProperty("textContent", LINK_USED);
  expect(screen.queryByRole("form", { name: "Delete my account" })).toBeNull();
  expect(screen.getByRole("link", { name: "Settings" }).getAttribute("href")).toBe("/settings");
});

test("without a token there's nothing to press", async () => {
  const calls = fakeApi({});
  renderAt("/delete-account");

  expect(await screen.findByText(NO_LINK)).toBeDefined();
  expect(screen.queryByRole("button")).toBeNull();
  expect(calls).toEqual([]);
});

test("if it can't be deleted, it says so and can be tried again", async () => {
  fakeApi({ "POST /account/delete": "offline" });
  renderAt(LINK);

  await userEvent.click(deleteButton());

  expect(await deleteForm().findByRole("alert")).toHaveProperty("textContent", OFFLINE);
  expect(deleteButton()).toHaveProperty("disabled", false);
});

test("it can't be pressed again while deleting", async () => {
  const held = vi.fn(() => new Promise<Response>(() => {}));
  vi.stubGlobal("fetch", held);
  renderAt(LINK);

  await userEvent.click(deleteButton());

  expect(deleteButton()).toHaveProperty("disabled", true);
  await userEvent.click(deleteButton());
  expect(held).toHaveBeenCalledTimes(1);
});

test("sign-in opened any other way doesn't say an account was deleted", async () => {
  fakeApi({});
  renderAt("/sign-in");

  await screen.findByRole("heading", { name: "Sign in to Nudge" });
  expect(screen.queryByText(DELETED)).toBeNull();
});
