import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import { fakeApi, renderAt } from "../test/helpers";

afterEach(() => {
  vi.unstubAllGlobals();
});

async function signUpAs(email: string) {
  renderAt("/sign-up");
  await userEvent.type(screen.getByLabelText("Email"), email);
  await userEvent.click(screen.getByRole("button", { name: "Email me a link" }));
}

test("signing up sends the email and the browser's time zone", async () => {
  const calls = fakeApi({ "POST /auth/sign-up": { status: 202, body: { detail: "Check your email for a sign-in link." } } });

  await signUpAs("made-up@example.com");

  expect(await screen.findByRole("status")).toHaveProperty(
    "textContent",
    "Check your email for a link to finish signing up. It works once, for 15 minutes.",
  );
  expect(calls).toEqual([{
    method: "POST",
    path: "/auth/sign-up",
    body: { email: "made-up@example.com", timezone: Intl.DateTimeFormat().resolvedOptions().timeZone },
  }]);
});

test("an address the API refuses gets a plain message, and the form stays", async () => {
  fakeApi({ "POST /auth/sign-up": { status: 422, body: { detail: [{ msg: "string does not match" }] } } });

  await signUpAs("made-up@example");

  expect(await screen.findByRole("alert")).toHaveProperty("textContent", "That doesn't look like an email address.");
  expect(screen.getByRole("button", { name: "Email me a link" })).toHaveProperty("disabled", false);
});

test("a network that asked for too many links is told to wait, and the email stays", async () => {
  fakeApi({ "POST /auth/sign-up": { status: 429, body: { detail: "made-up detail the page never shows" } } });

  await signUpAs("made-up@example.com");

  expect(await screen.findByRole("alert")).toHaveProperty(
    "textContent",
    "Too many sign-in requests from this network. Please try again in an hour.",
  );
  expect(screen.getByLabelText("Email")).toHaveProperty("value", "made-up@example.com");
  expect(screen.getByRole("button", { name: "Email me a link" })).toHaveProperty("disabled", false);
});

test("any other failure gets the general message", async () => {
  fakeApi({ "POST /auth/sign-up": { status: 500 } });

  await signUpAs("made-up@example.com");

  expect(await screen.findByRole("alert")).toHaveProperty("textContent", "Something went wrong. Please try again.");
});

test("the button can't be pressed twice while sending", async () => {
  let finish: (response: Response) => void = () => {};
  vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((resolve) => { finish = resolve; })));

  await signUpAs("made-up@example.com");

  expect(screen.getByRole("button", { name: "Email me a link" })).toHaveProperty("disabled", true);
  finish(new Response('{"detail": "Check your email for a sign-in link."}', { status: 202 }));
  expect(await screen.findByRole("status")).toBeDefined();
});

test("sign-up links to sign-in", () => {
  fakeApi({});
  renderAt("/sign-up");

  expect(screen.getByRole("link", { name: "Sign in" }).getAttribute("href")).toBe("/sign-in");
});
