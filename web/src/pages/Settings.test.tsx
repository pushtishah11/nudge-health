import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { OFFLINE } from "../errors";
import { fakeApi, renderAt } from "../test/helpers";
import { CANT_SAVE, SAVED, WHEN_IT_COUNTS } from "./Settings";
import { NO_NUDGE_TIME } from "./TrackingChoices";

beforeEach(() => {
  // Evening of the 21st in UTC: already the 22nd in Kolkata, still the
  // morning of the 21st in Pago Pago.
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-12-21T20:00:00Z"));
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const USER = { id: "u1", email: "made-up@example.com", name: "Asha", timezone: "Asia/Kolkata", set_up: true };
const CATALOG = {
  core: [
    { key: "bloating", label: "Bloating" },
    { key: "gas", label: "Gas" },
  ],
  packs: [
    { key: "pcos", name: "PCOS", symptoms: [{ key: "acne", label: "Acne" }] },
    { key: "thyroid", name: "Thyroid", symptoms: [{ key: "dry_skin", label: "Dry skin" }] },
  ],
  meal_tags: [],
};
const SETTINGS = {
  name: "Asha",
  timezone: "Asia/Kolkata",
  nudge_on: true,
  nudge_at: "20:30",
  packs: [{ key: "pcos", status: "suspected" }],
  symptoms: ["acne", "bloating", "gas"],
};

function openSettings(answers: Parameters<typeof fakeApi>[0] = {}) {
  const calls = fakeApi({
    "GET /auth/me": { status: 200, body: USER },
    "GET /catalog": { status: 200, body: CATALOG },
    "GET /settings": { status: 200, body: SETTINGS },
    ...answers,
  });
  renderAt("/settings");
  return calls;
}
const form = () => within(screen.getByRole("form", { name: "What you track" }));
const pack = (name: string) => within(form().getByRole("group", { name }));
const ticked = (label: string) => (form().getByLabelText(label) as HTMLInputElement).checked;
const save = () => userEvent.click(form().getByRole("button", { name: "Save changes" }));
const sent = (calls: ReturnType<typeof fakeApi>) => calls.find((c) => c.method === "PUT")?.body;

test("it opens with what the person tracks now, and says when a change counts", async () => {
  openSettings();

  expect(await screen.findByRole("form", { name: "What you track" })).toBeDefined();
  expect(screen.getByRole("heading", { name: "Settings" })).toBeDefined();
  expect(form().getByText(WHEN_IT_COUNTS)).toBeDefined();
  expect(form().getByLabelText("What should Nudge call you? (optional)")).toHaveProperty("value", "Asha");
  expect(form().getByLabelText(/^Time zone/)).toHaveProperty("value", "Asia/Kolkata");
  expect(pack("PCOS").getByLabelText("Not diagnosed, but I'd like to track it")).toHaveProperty("checked", true);
  expect(pack("Thyroid").getByLabelText("Not for me")).toHaveProperty("checked", true);
  expect([ticked("Bloating"), ticked("Gas"), ticked("Acne"), ticked("Dry skin")]).toEqual([true, true, true, false]);
  const menu = within(screen.getByRole("navigation", { name: "Main" }));
  expect(menu.getByRole("link", { name: "Settings" }).getAttribute("href")).toBe("/settings");
});

test("the whole set is sent, and the page shows what was saved", async () => {
  const now = {
    name: null,
    timezone: "Asia/Kolkata",
    nudge_on: false,
    nudge_at: "19:15",
    packs: [{ key: "pcos", status: "diagnosed" }, { key: "thyroid", status: "suspected" }],
    symptoms: ["acne", "bloating", "dry_skin"],
  };
  const calls = openSettings({ "PUT /settings": { status: 200, body: now } });
  await screen.findByRole("form", { name: "What you track" });

  await userEvent.clear(form().getByLabelText("What should Nudge call you? (optional)"));
  await userEvent.click(pack("PCOS").getByLabelText("Yes, diagnosed"));
  // Turning a pack on ticks its symptoms, as at setup.
  await userEvent.click(pack("Thyroid").getByLabelText("Not diagnosed, but I'd like to track it"));
  expect(ticked("Dry skin")).toBe(true);
  await userEvent.click(form().getByLabelText("Gas"));
  // The nudge off, at a new time: the time is kept for when it's back on.
  await userEvent.click(form().getByLabelText("Ask me how my day was each evening"));
  fireEvent.change(form().getByLabelText("At (your time)"), { target: { value: "19:15" } });
  await save();

  expect(await form().findByRole("status")).toHaveProperty("textContent", SAVED);
  expect(sent(calls)).toEqual(now);
  expect(form().getByLabelText("What should Nudge call you? (optional)")).toHaveProperty("value", "");
  // A change after saving isn't saved yet, so "Saved." goes.
  await userEvent.click(form().getByLabelText("Gas"));
  expect(form().queryByText(SAVED)).toBeNull();
});

test("the page shows what the API saved, even where it differs from what was sent", async () => {
  openSettings({
    "PUT /settings": { status: 200, body: { ...SETTINGS, name: "Asha S", timezone: "Europe/London", symptoms: ["bloating"] } },
  });
  await screen.findByRole("form", { name: "What you track" });

  await save();

  await form().findByText(SAVED);
  expect(form().getByLabelText("What should Nudge call you? (optional)")).toHaveProperty("value", "Asha S");
  expect(form().getByLabelText(/^Time zone/)).toHaveProperty("value", "Europe/London");
  expect([ticked("Bloating"), ticked("Gas"), ticked("Acne")]).toEqual([true, false, false]);
});

test("after a new time zone is saved, the rest of the dashboard uses it for today", async () => {
  const calls = openSettings({
    "PUT /settings": { status: 200, body: { ...SETTINGS, timezone: "Pacific/Pago_Pago" } },
    "GET /trends?from=2026-11-22&to=2026-12-21": { status: 200, body: { start: "2026-11-22", end: "2026-12-21", days: [], symptoms: [], medicines: [] } },
  });
  await screen.findByRole("form", { name: "What you track" });

  await userEvent.selectOptions(form().getByLabelText(/^Time zone/), "Pacific/Pago_Pago");
  await save();
  await form().findByText(SAVED);
  await userEvent.click(screen.getByRole("link", { name: "Trends" }));

  // Still the 21st in Pago Pago, so the last 30 days end then.
  await screen.findByText("Check-ins on 0 of 0 days.");
  expect(calls.map((c) => c.path)).toContain("/trends?from=2026-11-22&to=2026-12-21");
  expect(sent(calls)).toMatchObject({ timezone: "Pacific/Pago_Pago" });
});

test.each([
  [{ status: 422, body: { detail: "Unknown symptoms: ['acne']" } }, CANT_SAVE],
  ["offline" as const, OFFLINE],
])("if a change can't be saved, it says so in its own words and keeps the choices", async (answer, text) => {
  openSettings({ "PUT /settings": answer });
  await screen.findByRole("form", { name: "What you track" });

  await userEvent.click(form().getByLabelText("Gas"));
  await save();

  expect(await form().findByRole("alert")).toHaveProperty("textContent", text);
  expect(ticked("Gas")).toBe(false);
  expect(form().queryByText(SAVED)).toBeNull();
  expect(form().getByRole("button", { name: "Save changes" })).toHaveProperty("disabled", false);
});

test("Save can't be pressed again while saving", async () => {
  let finish: (response: Response) => void = () => {};
  openSettings();
  await screen.findByRole("form", { name: "What you track" });
  const answered = vi.fn(() => new Promise<Response>((resolve) => { finish = resolve; }));
  const fetch = globalThis.fetch;
  vi.stubGlobal("fetch", (url: string, init: RequestInit) => (init.method === "PUT" ? answered() : fetch(url, init)));

  await save();

  expect(form().getByRole("button", { name: "Save changes" })).toHaveProperty("disabled", true);
  finish(new Response(JSON.stringify(SETTINGS)));
  await form().findByText(SAVED);
  expect(form().getByRole("button", { name: "Save changes" })).toHaveProperty("disabled", false);
  expect(answered).toHaveBeenCalledTimes(1);
});

test("while it loads it says so", async () => {
  fakeApi({ "GET /auth/me": { status: 200, body: USER }, "GET /catalog": { status: 200, body: CATALOG } });
  const fetch = globalThis.fetch;
  // The settings never answer.
  vi.stubGlobal("fetch", (url: string, init: RequestInit) =>
    url === "/api/settings" ? new Promise(() => {}) : fetch(url, init),
  );
  renderAt("/settings");

  await screen.findByRole("heading", { name: "Settings" });
  expect(screen.getByRole("status")).toHaveProperty("textContent", "Loading…");
  expect(screen.queryByRole("form", { name: "What you track" })).toBeNull();
  // Your data needs nothing loaded, so it's there already.
  expect(screen.getByRole("form", { name: "Delete my account" })).toBeDefined();
});

test("if it can't load, it says so and can be asked again", async () => {
  openSettings({ "GET /settings": "offline" });

  expect(await screen.findByRole("alert")).toHaveProperty("textContent", OFFLINE);
  fakeApi({
    "GET /auth/me": { status: 200, body: USER },
    "GET /catalog": { status: 200, body: CATALOG },
    "GET /settings": { status: 200, body: SETTINGS },
  });
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));

  expect(await screen.findByRole("form", { name: "What you track" })).toBeDefined();
  expect(screen.queryByRole("alert")).toBeNull();
});

test("the evening check-in shows as saved, with where it's asked", async () => {
  openSettings();
  await screen.findByRole("form", { name: "What you track" });

  const nudge = within(form().getByRole("group", { name: "Evening check-in" }));
  expect(nudge.getByLabelText("Ask me how my day was each evening")).toHaveProperty("checked", true);
  expect(nudge.getByLabelText("At (your time)")).toHaveProperty("value", "20:30");
  expect(nudge.getByText("Nudge asks on the Today page. It doesn't send it to your phone yet.")).toBeDefined();
});

test("with no time for the check-in, it says so in its own words and sends nothing", async () => {
  const calls = openSettings();
  await screen.findByRole("form", { name: "What you track" });

  fireEvent.change(form().getByLabelText("At (your time)"), { target: { value: "" } });
  await save();

  expect(form().getByRole("alert").textContent).toBe(NO_NUDGE_TIME);
  expect(sent(calls)).toBeUndefined();
});
