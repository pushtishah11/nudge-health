import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import type { Message } from "../api/messages";
import { fakeApi, renderAt } from "../test/helpers";
import { CANT_SAVE, CANT_SAVE_PERIOD, CHOOSE_FIRST, NOT_MATCHED } from "./DraftCard";

afterEach(() => {
  vi.unstubAllGlobals();
});

const USER = { id: "u1", email: "made-up@example.com", name: "Asha", timezone: "Asia/Kolkata", set_up: true };
const CATALOG = {
  core: [
    { key: "bloating", label: "Bloating" },
    { key: "gas", label: "Gas" },
    { key: "nausea", label: "Nausea" },
  ],
  packs: [],
  meal_tags: [{ value: "legumes", name: "legumes (like rajma, chana or dal)" }],
};
const MEDICINES = [
  { id: "med-1", name: "Thyronorm", dose: "50 mcg", started_on: null, stopped_on: null },
  { id: "med-2", name: "Vitamin D", dose: null, started_on: null, stopped_on: "2026-12-01" },
];
const BASE = {
  "GET /auth/me": { status: 200, body: USER },
  "GET /catalog": { status: 200, body: CATALOG },
  "GET /medications": { status: 200, body: MEDICINES },
};

const pending: Message = {
  id: "m1",
  direction: "inbound",
  body: "Rajma chawal for lunch, bloated after. Energy 3. Also the thing from yesterday",
  log_date: "2026-12-21",
  created_at: "2026-12-21T10:00:00+00:00",
  draft: {
    day: { energy: 3, no_bowel_movement: false },
    symptoms: [{ symptom_key: "bloating", severity: 2, part_of_day: "afternoon" }],
    meals: [{ description: "rajma chawal", part_of_day: "afternoon", tags: ["legumes"] }],
    bowel: [],
    unclear: ["the thing from yesterday"],
  },
  status: "pending",
  edited: false,
  red_flag: null,
  not_mentioned: ["gas", "nausea"],
};
const saved: Message = { ...pending, status: "confirmed", not_mentioned: null };
const reply = (body: string): Message => ({
  ...pending, id: "r1", direction: "outbound", body, draft: null, status: null, not_mentioned: null,
});

function showDraft(message: Message = pending, answers: Parameters<typeof fakeApi>[0] = {}) {
  const calls = fakeApi({ ...BASE, "GET /messages": { status: 200, body: [message] }, ...answers });
  renderAt("/");
  return calls;
}
const card = () => within(screen.getByRole("region", { name: "Draft for Mon 21 Dec" }));
// Waits for the page to load and the card to appear.
const shownCard = async () => within(await screen.findByRole("region", { name: "Draft for Mon 21 Dec" }));
const lines = (heading: string) =>
  within(card().getByRole("heading", { name: heading }).parentElement!).getAllByRole("listitem").map((li) => li.textContent);

test("the card shows what will be saved, in words", async () => {
  showDraft();

  expect(await screen.findByRole("heading", { name: "Here's what I'll save for Mon 21 Dec" })).toBeDefined();
  expect(lines("The day")).toEqual(["Energy: 3 of 5"]);
  expect(lines("Symptoms")).toEqual(["Bloating, moderate, in the afternoon"]);
  expect(lines("Meals")).toEqual(["rajma chawal, in the afternoon, tagged legumes (like rajma, chana or dal)"]);
  // Nothing in it: no heading for it.
  expect(card().queryByRole("heading", { name: "Bowel movements" })).toBeNull();
});

test.each([
  ["started", "Started that day"],
  ["ended", "Ended that day"],
] as const)("a period that %s is shown, and is something to log", async (period, line) => {
  showDraft({ ...pending, draft: { day: { no_bowel_movement: false }, period }, not_mentioned: [] });
  await shownCard();

  expect(lines("Period")).toEqual([line]);
  expect(card().queryByText("Nothing to log, just a check-in for that day.")).toBeNull();
});

test("activities are shown in the person's words, and are something to log", async () => {
  const activities = [{ what: "evening walk", minutes: 30, part_of_day: "evening" as const }, { what: "yoga" }];
  showDraft({ ...pending, draft: { day: { no_bowel_movement: false }, activities }, not_mentioned: [] });
  await shownCard();

  expect(lines("Activity")).toEqual(["evening walk, 30 minutes, in the evening", "yoga"]);
  expect(card().queryByText("Nothing to log, just a check-in for that day.")).toBeNull();
});

test("a draft without activities has no activity heading", async () => {
  showDraft();
  await (await shownCard()).findByText("Energy: 3 of 5");

  expect(card().queryByRole("heading", { name: "Activity" })).toBeNull();
});

test("a draft without a period has no period heading", async () => {
  showDraft();
  await (await shownCard()).findByText("Energy: 3 of 5");

  expect(card().queryByRole("heading", { name: "Period" })).toBeNull();
});

test("a draft with a period that can't be saved points to the Periods page", async () => {
  showDraft({ ...pending, draft: { ...pending.draft!, period: "ended" } }, {
    "POST /messages/m1/confirm": { status: 422, body: { detail: "There's no period still going to end on that day." } },
  });
  await (await shownCard()).findByText("Energy: 3 of 5");

  await userEvent.click(card().getByRole("button", { name: "Save" }));

  expect(await card().findByRole("alert")).toHaveProperty("textContent", CANT_SAVE_PERIOD);
});

const thyroid = { said: "my thyroid tablet", medication_id: "med-1", taken: true, part_of_day: "morning" as const };
const vitaminD = { said: "vitamin d", medication_id: "med-2", taken: false };

test("doses are shown by the medicine's own name, taken or not taken, and are something to log", async () => {
  const calls = showDraft({ ...pending, draft: { day: { no_bowel_movement: false }, doses: [thyroid, vitaminD] } }, {
    "POST /messages/m1/confirm": { status: 200, body: { message: saved, reply: reply("Saved. Thank you!") } },
  });
  await shownCard();

  expect(lines("Medicines")).toEqual(["Thyronorm (50 mcg), taken, in the morning", "Vitamin D, not taken"]);
  expect(card().queryByText("Nothing to log, just a check-in for that day.")).toBeNull();
  expect(card().queryByText(NOT_MATCHED)).toBeNull();
  await userEvent.click(card().getByRole("button", { name: "Save" }));

  expect(await screen.findByText("Saved. Thank you!")).toBeDefined();
  expect(calls.at(-1)).toMatchObject({ method: "POST", path: "/messages/m1/confirm" });
});

test("a draft without doses has no medicines heading", async () => {
  showDraft();
  await (await shownCard()).findByText("Energy: 3 of 5");

  expect(card().queryByRole("heading", { name: "Medicines" })).toBeNull();
});

test.each([
  ["not matched", null],
  ["matched to a medicine since deleted", "gone"],
])("a dose %s is shown in the person's words, and the card asks for Edit before saving", async (_, id) => {
  const calls = showDraft({ ...pending, draft: { ...pending.draft!, doses: [thyroid, { ...vitaminD, medication_id: id }] } });
  await (await shownCard()).findByText("Energy: 3 of 5");

  expect(lines("Medicines")).toEqual(["Thyronorm (50 mcg), taken, in the morning", "vitamin d (your words), not taken"]);
  expect(card().getByText(NOT_MATCHED)).toBeDefined();
  await userEvent.click(card().getByRole("button", { name: "Save" }));

  expect(card().getByRole("alert")).toHaveProperty("textContent", CHOOSE_FIRST);
  expect(calls.some((c) => c.method === "POST")).toBe(false);
});

test("before saving, it says what will count as not there, and what won't be saved", async () => {
  showDraft();

  expect(await (await shownCard()).findByText("Not mentioned, so they'll count as not there that day: Gas, Nausea.")).toBeDefined();
  expect(card().getByText("I couldn't place these, so they won't be saved:")).toBeDefined();
  expect(card().getByText("the thing from yesterday")).toBeDefined();
});

test("with nothing to log, it's just a check-in, and no extra lines", async () => {
  showDraft({ ...pending, draft: { day: { no_bowel_movement: false } }, not_mentioned: [] });

  expect(await (await shownCard()).findByText("Nothing to log, just a check-in for that day.")).toBeDefined();
  expect(card().queryByText(/Not mentioned/)).toBeNull();
  expect(card().queryByText(/couldn't place/)).toBeNull();
});

test("saving sends the draft as shown, then shows it saved and Nudge's reply", async () => {
  const calls = showDraft(pending, {
    "POST /messages/m1/confirm": { status: 200, body: { message: saved, reply: reply("Saved. Thank you!") } },
  });
  await (await shownCard()).findByText("Energy: 3 of 5");

  await userEvent.click(card().getByRole("button", { name: "Save" }));

  expect(await screen.findByText("Saved. Thank you!")).toBeDefined();
  expect(screen.queryByRole("region")).toBeNull();
  expect(screen.getByText("Saved.")).toBeDefined();
  expect(calls.at(-1)).toEqual({ method: "POST", path: "/messages/m1/confirm", body: {} });
});

const DOCTOR = "This sounds worth getting checked by a doctor soon.";

test("a red-flagged draft comes after the doctor reply and can be saved like any other", async () => {
  const flagged: Message = { ...pending, body: "Bahut tez dard since morning", red_flag: "severe_pain" };
  const doctor = reply(`${DOCTOR} I've still drafted what you said, so you can save it to your log. Anything to fix first?`);
  const calls = fakeApi({
    ...BASE,
    "GET /messages": { status: 200, body: [flagged, doctor] },
    "POST /messages/m1/confirm": {
      status: 200,
      body: { message: { ...flagged, status: "confirmed", not_mentioned: null }, reply: reply("Saved. Thank you!") },
    },
  });
  renderAt("/");
  await (await shownCard()).findByText("Energy: 3 of 5");
  expect(screen.getByText(/I've still drafted what you said/)).toBeDefined();

  await userEvent.click(card().getByRole("button", { name: "Save" }));

  expect(await screen.findByText("Saved. Thank you!")).toBeDefined();
  expect(screen.getByText("Saved.")).toBeDefined();
  expect(calls.at(-1)).toEqual({ method: "POST", path: "/messages/m1/confirm", body: {} });
});

test("a draft that turns out to be a red flag is still saved, with the doctor reply", async () => {
  const flagged: Message = { ...saved, red_flag: "severe_pain" };
  const doctor = `${DOCTOR} I've saved it to your log.`;
  showDraft(pending, { "POST /messages/m1/confirm": { status: 200, body: { message: flagged, reply: reply(doctor) } } });
  await (await shownCard()).findByText("Energy: 3 of 5");

  await userEvent.click(card().getByRole("button", { name: "Save" }));

  expect(await screen.findByText(doctor)).toBeDefined();
  expect(screen.queryByRole("region")).toBeNull();
  expect(screen.getByText("Saved.")).toBeDefined();
});

test("discarding saves nothing and says so", async () => {
  const calls = showDraft(pending, { "POST /messages/m1/discard": { status: 204 } });
  await (await shownCard()).findByText("Energy: 3 of 5");

  await userEvent.click(card().getByRole("button", { name: "Discard" }));

  expect(await screen.findByText("Not saved.")).toBeDefined();
  expect(screen.queryByRole("region")).toBeNull();
  expect(calls.at(-1)).toEqual({ method: "POST", path: "/messages/m1/discard", body: undefined });
});

test("the buttons can't be pressed again while one is working", async () => {
  showDraft();
  await (await shownCard()).findByText("Energy: 3 of 5");
  let answer: (response: Response) => void = () => {};
  vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((resolve) => { answer = resolve; })));

  await userEvent.click(card().getByRole("button", { name: "Save" }));

  expect(card().getByRole("button", { name: "Save" })).toHaveProperty("disabled", true);
  expect(card().getByRole("button", { name: "Discard" })).toHaveProperty("disabled", true);
  answer(new Response(JSON.stringify({ message: saved, reply: reply("Saved. Thank you!") })));
  expect(await screen.findByText("Saved. Thank you!")).toBeDefined();
});

test("a draft already dealt with elsewhere reloads the conversation", async () => {
  showDraft();
  await (await shownCard()).findByText("Energy: 3 of 5");
  // Saved in another tab meanwhile.
  fakeApi({ ...BASE, "GET /messages": { status: 200, body: [saved] }, "POST /messages/m1/confirm": { status: 409 } });

  await userEvent.click(card().getByRole("button", { name: "Save" }));

  expect(await screen.findByText("Saved.")).toBeDefined();
  expect(screen.queryByRole("region")).toBeNull();
});

test.each([
  [{ status: 422, body: { detail: "Unknown symptoms: made_up" } }, CANT_SAVE],
  ["offline" as const, "Couldn't reach Nudge. Check your connection and try again."],
])("a draft that can't be saved says so, and the card stays", async (answer, text) => {
  showDraft(pending, { "POST /messages/m1/confirm": answer });
  await (await shownCard()).findByText("Energy: 3 of 5");

  await userEvent.click(card().getByRole("button", { name: "Save" }));

  expect(await card().findByRole("alert")).toHaveProperty("textContent", text);
  expect(card().getByRole("button", { name: "Save" })).toHaveProperty("disabled", false);
});
