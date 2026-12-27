import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import type { Schemas } from "../api/client";
import type { Message } from "../api/messages";
import { fakeApi, renderAt } from "../test/helpers";
import { CANT_SAVE_EDITED, CANT_SAVE_EDITED_PERIOD } from "./DraftCard";
import { DOSE_INCOMPLETE, NO_MEDICINES } from "./DraftEditor";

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
  packs: [{ key: "pcos", name: "PCOS", symptoms: [{ key: "acne", label: "Acne" }] }],
  meal_tags: [
    { value: "dairy", name: "dairy" },
    { value: "legumes", name: "legumes (like rajma, chana or dal)" },
  ],
};
const pending: Message = {
  id: "m1",
  direction: "inbound",
  body: "Rajma chawal for lunch, bloated after. Energy 3.",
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
  not_mentioned: ["gas"],
};
const saved = { ...pending, status: "confirmed", edited: true, not_mentioned: null };
const reply = { ...pending, id: "r1", direction: "outbound", body: "Saved. Thank you!", draft: null, status: null };

const MEDICINES = [
  { id: "med-1", name: "Thyronorm", dose: "50 mcg", started_on: null, stopped_on: null },
  { id: "med-2", name: "Vitamin D", dose: null, started_on: null, stopped_on: "2026-12-01" },
];

async function editDraft(
  confirm: Parameters<typeof fakeApi>[0][string] = { status: 200, body: { message: saved, reply } },
  message: Message = pending,
  medicines: object[] = MEDICINES,
) {
  const calls = fakeApi({
    "GET /auth/me": { status: 200, body: USER },
    "GET /catalog": { status: 200, body: CATALOG },
    "GET /medications": { status: 200, body: medicines },
    "GET /messages": { status: 200, body: [message] },
    "POST /messages/m1/confirm": confirm,
  });
  renderAt("/");
  await userEvent.click(await screen.findByRole("button", { name: "Edit" }));
  return calls;
}
const editor = () => within(screen.getByRole("form", { name: "Edit draft" }));
const entry = (name: string) => within(editor().getByRole("group", { name }));
const save = () => userEvent.click(editor().getByRole("button", { name: "Save changes" }));
const sentEdits = (calls: ReturnType<typeof fakeApi>) => calls.find((c) => c.path === "/messages/m1/confirm")?.body;

test("the editor starts with the draft as it was", async () => {
  await editDraft();

  expect(editor().getByLabelText("Which day is this for?")).toHaveProperty("value", "2026-12-21");
  expect(editor().getByLabelText("Energy (1 exhausted, 5 full of energy)")).toHaveProperty("value", "3");
  expect(editor().getByLabelText("Mood (1 very low, 5 great)")).toHaveProperty("value", "");
  expect(entry("Symptom 1").getByText("Bloating")).toBeDefined();
  expect(entry("Symptom 1").getByLabelText("How bad")).toHaveProperty("value", "2");
  expect(entry("Symptom 1").getByLabelText("When")).toHaveProperty("value", "afternoon");
  expect(entry("Meal 1").getByLabelText("What it was")).toHaveProperty("value", "rajma chawal");
  expect(entry("Meal 1").getByLabelText("legumes (like rajma, chana or dal)")).toHaveProperty("checked", true);
  expect(entry("Meal 1").getByLabelText("dairy")).toHaveProperty("checked", false);
  expect(editor().getByText("the thing from yesterday")).toBeDefined();
  expect(editor().queryByText(/worked out for/)).toBeNull();
  expect(editor().getByRole("option", { name: "Acne" })).toBeDefined();
});

test("choosing 'Not said', or emptying a box, sends nothing for it", async () => {
  const calls = await editDraft();

  await userEvent.selectOptions(editor().getByLabelText("Energy (1 exhausted, 5 full of energy)"), "");
  await userEvent.type(editor().getByLabelText("Sleep, in hours"), "7");
  await userEvent.clear(editor().getByLabelText("Sleep, in hours"));
  await userEvent.type(editor().getByLabelText("Notes"), "x");
  await userEvent.clear(editor().getByLabelText("Notes"));
  await userEvent.selectOptions(entry("Symptom 1").getByLabelText("How bad"), "");
  await userEvent.selectOptions(entry("Symptom 1").getByLabelText("When"), "");
  await userEvent.click(entry("Meal 1").getByLabelText("legumes (like rajma, chana or dal)"));
  await save();

  await screen.findByText("Saved. Thank you!");
  expect(sentEdits(calls)).toMatchObject({
    draft: {
      day: { energy: null, sleep_hours: null, notes: null },
      symptoms: [{ symptom_key: "bloating", severity: null, part_of_day: null, clock_time: null }],
      meals: [{ description: "rajma chawal", tags: [] }],
    },
  });
});

test("cancel goes back to the card and sends nothing", async () => {
  const calls = await editDraft();
  await userEvent.selectOptions(editor().getByLabelText("Energy (1 exhausted, 5 full of energy)"), "5");

  await userEvent.click(editor().getByRole("button", { name: "Cancel" }));

  expect(screen.getByText("Energy: 3 of 5")).toBeDefined();
  expect(sentEdits(calls)).toBeUndefined();
});

test("every kind of change is sent, exactly", async () => {
  const calls = await editDraft();

  await userEvent.selectOptions(editor().getByLabelText("Energy (1 exhausted, 5 full of energy)"), "4");
  await userEvent.selectOptions(editor().getByLabelText("Stress (1 none, 5 very high)"), "2");
  await userEvent.type(editor().getByLabelText("Sleep, in hours"), "6.5");
  await userEvent.type(editor().getByLabelText("Notes"), "Long day");
  // Bloating was wrong: remove it. Gas at 8:30 pm instead, and something in my words.
  await userEvent.click(entry("Symptom 1").getByRole("button", { name: "Remove" }));
  await userEvent.selectOptions(editor().getByLabelText("Add a symptom"), "gas");
  expect(editor().getByLabelText("Add a symptom")).toHaveProperty("value", "");
  await userEvent.selectOptions(entry("Symptom 1").getByLabelText("How bad"), "1");
  await userEvent.selectOptions(entry("Symptom 1").getByLabelText("When"), "clock");
  fireEvent.change(entry("Symptom 1").getByLabelText("Time"), { target: { value: "20:30" } });
  await userEvent.selectOptions(editor().getByLabelText("Add a symptom"), "__own_words__");
  await userEvent.type(entry("Symptom 2").getByLabelText("In your words"), "itchy eyes");
  // The meal: better words, and dairy too.
  await userEvent.clear(entry("Meal 1").getByLabelText("What it was"));
  await userEvent.type(entry("Meal 1").getByLabelText("What it was"), "rajma chawal with raita");
  await userEvent.click(entry("Meal 1").getByLabelText("dairy"));
  // A meal and a bowel movement it missed.
  await userEvent.click(editor().getByRole("button", { name: "Add a meal" }));
  await userEvent.type(entry("Meal 2").getByLabelText("What it was"), "chai");
  await userEvent.click(editor().getByRole("button", { name: "Add a bowel movement" }));
  await userEvent.selectOptions(entry("Bowel movement 1").getByLabelText("Type"), "4");
  await userEvent.selectOptions(entry("Bowel movement 1").getByLabelText("When"), "morning");
  // A walk it missed.
  await userEvent.click(editor().getByRole("button", { name: "Add an activity" }));
  await userEvent.type(entry("Activity 1").getByLabelText("What it was"), "walk");
  await userEvent.type(entry("Activity 1").getByLabelText("How long, in minutes"), "20");
  await userEvent.selectOptions(entry("Activity 1").getByLabelText("When"), "evening");
  // And the period it missed.
  await userEvent.click(editor().getByLabelText("A period started that day"));
  await save();

  expect(await screen.findByText("Saved. Thank you!")).toBeDefined();
  expect(sentEdits(calls)).toEqual({
    draft: {
      day: { energy: 4, stress: 2, sleep_hours: 6.5, notes: "Long day", no_bowel_movement: false },
      symptoms: [
        { symptom_key: "gas", severity: 1, part_of_day: null, clock_time: "20:30" },
        { other_text: "itchy eyes" },
      ],
      meals: [
        { description: "rajma chawal with raita", part_of_day: "afternoon", tags: ["legumes", "dairy"] },
        { description: "chai" },
      ],
      bowel: [{ stool_type: 4, part_of_day: "morning", clock_time: null }],
      doses: [],
      activities: [{ what: "walk", minutes: 20, part_of_day: "evening", clock_time: null }],
      period: "started",
      unclear: ["the thing from yesterday"],
    },
    log_date: "2026-12-21",
  });
});

test("a period starts as the draft had it, and can be changed or taken out", async () => {
  const calls = await editDraft(undefined, { ...pending, draft: { ...pending.draft!, period: "started" } });
  const period = within(editor().getByRole("group", { name: "Period" }));

  expect(period.getByLabelText("A period started that day")).toHaveProperty("checked", true);
  expect(period.getByText("Saving records it on your Periods page.")).toBeDefined();
  await userEvent.click(period.getByLabelText("A period ended that day"));
  expect(period.getByLabelText("A period started that day")).toHaveProperty("checked", false);
  await userEvent.click(period.getByLabelText("Not mentioned"));
  expect(period.queryByText("Saving records it on your Periods page.")).toBeNull();
  await save();

  await screen.findByText("Saved. Thank you!");
  expect(sentEdits(calls)).toMatchObject({ draft: { period: null } });
});

test("a draft without a period starts at 'Not mentioned', and ended is sent as said", async () => {
  const calls = await editDraft();

  expect(editor().getByLabelText("Not mentioned")).toHaveProperty("checked", true);
  await userEvent.click(editor().getByLabelText("A period ended that day"));
  await save();

  await screen.findByText("Saved. Thank you!");
  expect(sentEdits(calls)).toMatchObject({ draft: { period: "ended" } });
});

test("doses in the draft are sent as they were", async () => {
  const dose = { said: "my thyroid tablet", medication_id: "med-1", taken: true, part_of_day: "morning" as const };
  const calls = await editDraft(undefined, { ...pending, draft: { ...pending.draft!, doses: [dose] } });

  await save();

  await screen.findByText("Saved. Thank you!");
  expect(sentEdits(calls)).toMatchObject({ draft: { doses: [dose] } });
});

const withDoses = (...doses: object[]): Message => ({ ...pending, draft: { ...pending.draft!, doses } as Message["draft"] });
const thyroid = { said: "my thyroid tablet", medication_id: "med-1", taken: true, part_of_day: "morning" };
const sentDoses = (calls: ReturnType<typeof fakeApi>) => (sentEdits(calls) as { draft: { doses: object[] } }).draft.doses;

test("a dose starts as drafted, and its medicine, taken or not, and time can be changed", async () => {
  const calls = await editDraft(undefined, withDoses(thyroid));

  expect(entry("Dose 1").getByText("In your words: my thyroid tablet")).toBeDefined();
  expect(entry("Dose 1").getByLabelText("Which medicine was it?")).toHaveProperty("value", "med-1");
  expect(entry("Dose 1").getByLabelText("Taken")).toHaveProperty("checked", true);
  expect(entry("Dose 1").getByLabelText("When")).toHaveProperty("value", "morning");
  await userEvent.selectOptions(entry("Dose 1").getByLabelText("Which medicine was it?"), "Vitamin D");
  await userEvent.click(entry("Dose 1").getByLabelText("Not taken"));
  await userEvent.selectOptions(entry("Dose 1").getByLabelText("When"), "evening");
  expect(entry("Dose 1").getByLabelText("Taken")).toHaveProperty("checked", false);
  await save();

  await screen.findByText("Saved. Thank you!");
  expect(sentDoses(calls)).toEqual([
    { said: "my thyroid tablet", medication_id: "med-2", taken: false, part_of_day: "evening", clock_time: null },
  ]);
});

test("the medicines to choose from are the person's own, those still taken apart from those stopped", async () => {
  await editDraft(undefined, withDoses(thyroid));
  const choose = entry("Dose 1").getByLabelText("Which medicine was it?");

  const groups = within(choose).getAllByRole("group").map((g) => [
    g.getAttribute("label"),
    within(g).getAllByRole("option").map((o) => o.textContent),
  ]);
  expect(groups).toEqual([["Taking now", ["Thyronorm (50 mcg)"]], ["Stopped", ["Vitamin D"]]]);
});

test("with every medicine still taken, there's no empty 'Stopped' group", async () => {
  await editDraft(undefined, withDoses(thyroid), MEDICINES.slice(0, 1));
  const choose = entry("Dose 1").getByLabelText("Which medicine was it?");

  expect(within(choose).getAllByRole("group").map((g) => g.getAttribute("label"))).toEqual(["Taking now"]);
});

test.each([
  ["not matched", null],
  ["matched to a medicine since deleted", "gone"],
])("a dose %s has to be given a medicine before saving", async (_, id) => {
  const calls = await editDraft(undefined, withDoses({ ...thyroid, medication_id: id }));

  expect(entry("Dose 1").getByLabelText("Which medicine was it?")).toHaveProperty("value", "");
  await save();
  expect(editor().getByRole("alert")).toHaveProperty("textContent", DOSE_INCOMPLETE);
  expect(sentEdits(calls)).toBeUndefined();

  await userEvent.selectOptions(entry("Dose 1").getByLabelText("Which medicine was it?"), "Thyronorm (50 mcg)");
  await save();

  await screen.findByText("Saved. Thank you!");
  expect(sentDoses(calls)).toMatchObject([{ said: "my thyroid tablet", medication_id: "med-1" }]);
});

test("once a dose is put right, its problem goes, so only the API's answer is shown", async () => {
  await editDraft({ status: 422, body: { detail: "One of the doses is for a medicine that isn't in your list." } });
  await userEvent.click(editor().getByRole("button", { name: "Add a dose" }));
  await save();
  expect(editor().getByRole("alert")).toHaveProperty("textContent", DOSE_INCOMPLETE);

  await userEvent.selectOptions(entry("Dose 1").getByLabelText("Which medicine was it?"), "Vitamin D");
  await userEvent.click(entry("Dose 1").getByLabelText("Not taken"));
  await save();

  expect(await screen.findByText(CANT_SAVE_EDITED)).toBeDefined();
  expect(screen.getAllByRole("alert").map((a) => a.textContent)).toEqual([CANT_SAVE_EDITED]);
});

test("a dose added here needs a medicine and taken or not, and is saved under the medicine's name", async () => {
  const calls = await editDraft();

  await userEvent.click(editor().getByRole("button", { name: "Add a dose" }));
  expect(entry("Dose 1").queryByText(/In your words/)).toBeNull();
  expect(entry("Dose 1").getByLabelText("Taken")).toHaveProperty("checked", false);
  expect(entry("Dose 1").getByLabelText("Not taken")).toHaveProperty("checked", false);
  await userEvent.selectOptions(entry("Dose 1").getByLabelText("Which medicine was it?"), "Thyronorm (50 mcg)");
  await save();
  expect(editor().getByRole("alert")).toHaveProperty("textContent", DOSE_INCOMPLETE);
  expect(sentEdits(calls)).toBeUndefined();

  await userEvent.click(entry("Dose 1").getByLabelText("Taken"));
  await save();

  await screen.findByText("Saved. Thank you!");
  expect(sentDoses(calls)).toEqual([
    { said: "Thyronorm", medication_id: "med-1", taken: true },
  ]);
});

test("a dose can be removed", async () => {
  const calls = await editDraft(undefined, withDoses(thyroid, { ...thyroid, medication_id: null }));

  await userEvent.click(entry("Dose 2").getByRole("button", { name: "Remove" }));
  await userEvent.click(entry("Dose 1").getByRole("button", { name: "Remove" }));
  await save();

  await screen.findByText("Saved. Thank you!");
  expect(sentDoses(calls)).toEqual([]);
});

test("with no medicines recorded, a dose can't be added, and it says where to add them", async () => {
  await editDraft(undefined, pending, []);
  const medicines = within(editor().getByRole("group", { name: "Medicines" }));

  expect(medicines.getByText(NO_MEDICINES)).toBeDefined();
  expect(medicines.queryByRole("button", { name: "Add a dose" })).toBeNull();
});

const withActivities = (...activities: Schemas["DraftActivity"][]): Message => ({ ...pending, draft: { ...pending.draft!, activities } });
const sentActivities = (calls: ReturnType<typeof fakeApi>) =>
  (sentEdits(calls) as { draft: { activities: unknown } } | undefined)?.draft.activities;

test("activities in the draft are sent as they were", async () => {
  const activities = [{ what: "evening walk", minutes: 30, part_of_day: "evening" as const }, { what: "yoga" }];
  const calls = await editDraft(undefined, withActivities(...activities));

  await save();

  await screen.findByText("Saved. Thank you!");
  expect(sentActivities(calls)).toEqual(activities);
});

test("an activity starts as drafted, and its words, minutes and time can be changed", async () => {
  const calls = await editDraft(undefined, withActivities({ what: "walk", minutes: 30, part_of_day: "evening" }, { what: "yoga" }));

  expect(entry("Activity 1").getByLabelText("What it was")).toHaveProperty("value", "walk");
  expect(entry("Activity 1").getByLabelText("How long, in minutes")).toHaveProperty("value", "30");
  expect(entry("Activity 1").getByLabelText("When")).toHaveProperty("value", "evening");
  expect(entry("Activity 2").getByLabelText("How long, in minutes")).toHaveProperty("value", "");
  await userEvent.clear(entry("Activity 1").getByLabelText("What it was"));
  await userEvent.type(entry("Activity 1").getByLabelText("What it was"), "evening walk");
  // No number said after all: emptied, so none is sent.
  await userEvent.clear(entry("Activity 1").getByLabelText("How long, in minutes"));
  await userEvent.selectOptions(entry("Activity 1").getByLabelText("When"), "");
  await userEvent.type(entry("Activity 2").getByLabelText("How long, in minutes"), "45");
  await userEvent.selectOptions(entry("Activity 2").getByLabelText("When"), "clock");
  fireEvent.change(entry("Activity 2").getByLabelText("Time"), { target: { value: "07:15" } });
  await save();

  await screen.findByText("Saved. Thank you!");
  expect(sentActivities(calls)).toEqual([
    { what: "evening walk", minutes: null, part_of_day: null, clock_time: null },
    { what: "yoga", minutes: 45, part_of_day: null, clock_time: "07:15" },
  ]);
});

test("an activity can be removed, and one added after those drafted", async () => {
  const calls = await editDraft(undefined, withActivities({ what: "walk" }, { what: "yoga" }));

  await userEvent.click(entry("Activity 2").getByRole("button", { name: "Remove" }));
  expect(entry("Activity 1").getByLabelText("What it was")).toHaveProperty("value", "walk");
  await userEvent.click(editor().getByRole("button", { name: "Add an activity" }));
  await userEvent.type(entry("Activity 2").getByLabelText("What it was"), "dance class");
  await save();

  await screen.findByText("Saved. Thank you!");
  expect(sentActivities(calls)).toEqual([{ what: "walk" }, { what: "dance class" }]);
});

test("every activity can be removed", async () => {
  const calls = await editDraft(undefined, withActivities({ what: "walk" }));

  await userEvent.click(entry("Activity 1").getByRole("button", { name: "Remove" }));
  await save();

  await screen.findByText("Saved. Thank you!");
  expect(sentActivities(calls)).toEqual([]);
});

test.each([
  ["0", "less than a minute"],
  ["1441", "more than a day"],
  ["2.5", "not whole minutes"],
])("an activity with no words, or %s minutes (%s), isn't sent", async (minutes) => {
  const calls = await editDraft();

  await userEvent.click(editor().getByRole("button", { name: "Add an activity" }));
  await save();
  expect(sentEdits(calls)).toBeUndefined();

  await userEvent.type(entry("Activity 1").getByLabelText("What it was"), "yoga");
  await userEvent.type(entry("Activity 1").getByLabelText("How long, in minutes"), minutes);
  await save();
  expect(sentEdits(calls)).toBeUndefined();

  await userEvent.clear(entry("Activity 1").getByLabelText("How long, in minutes"));
  await save();
  await screen.findByText("Saved. Thank you!");
  expect(sentActivities(calls)).toEqual([{ what: "yoga", minutes: null }]);
});

test("a time is a part of the day or a clock time, never both", async () => {
  const calls = await editDraft();
  const when = () => entry("Symptom 1").getByLabelText("When");

  await userEvent.selectOptions(when(), "clock");
  expect(entry("Symptom 1").getByLabelText("Time")).toHaveProperty("value", "12:00");
  await userEvent.selectOptions(when(), "evening");
  expect(entry("Symptom 1").queryByLabelText("Time")).toBeNull();
  await userEvent.selectOptions(entry("Meal 1").getByLabelText("When"), "clock");
  await save();

  await screen.findByText("Saved. Thank you!");
  const draft = (sentEdits(calls) as { draft: { symptoms: object[]; meals: object[] } }).draft;
  expect(draft.symptoms[0]).toMatchObject({ part_of_day: "evening", clock_time: null });
  expect(draft.meals[0]).toMatchObject({ part_of_day: null, clock_time: "12:00" });
});

test("a time the draft already has shows as hours and minutes", async () => {
  const withTime = { ...pending, draft: { ...pending.draft!, bowel: [{ stool_type: 6, clock_time: "08:15:00" }] } };
  await editDraft(undefined, withTime);

  expect(entry("Bowel movement 1").getByLabelText("When")).toHaveProperty("value", "clock");
  expect(entry("Bowel movement 1").getByLabelText("Time")).toHaveProperty("value", "08:15");
  expect(entry("Bowel movement 1").getByLabelText("Type")).toHaveProperty("value", "6");
  expect(editor().getByLabelText("No bowel movement that day")).toHaveProperty("disabled", true);
});

test("'no bowel movement' and bowel movements can't both be said", async () => {
  await editDraft();
  const none = () => editor().getByLabelText("No bowel movement that day");

  await userEvent.click(none());
  expect(none()).toHaveProperty("checked", true);
  await userEvent.click(editor().getByRole("button", { name: "Add a bowel movement" }));

  expect(none()).toHaveProperty("checked", false);
  expect(none()).toHaveProperty("disabled", true);
  expect(editor().getByText("That can't be ticked while bowel movements are listed below.")).toBeDefined();
  await userEvent.selectOptions(entry("Bowel movement 1").getByLabelText("Type"), "3");
  await userEvent.click(editor().getByRole("button", { name: "Add a bowel movement" }));
  await userEvent.click(entry("Bowel movement 2").getByRole("button", { name: "Remove" }));
  expect(entry("Bowel movement 1").getByLabelText("Type")).toHaveProperty("value", "3");
  expect(editor().queryByRole("group", { name: "Bowel movement 2" })).toBeNull();
  await userEvent.click(editor().getByRole("button", { name: "Add a bowel movement" }));
  await userEvent.selectOptions(entry("Bowel movement 2").getByLabelText("Type"), "5");
  await userEvent.click(entry("Bowel movement 1").getByRole("button", { name: "Remove" }));
  expect(entry("Bowel movement 1").getByLabelText("Type")).toHaveProperty("value", "5");
  await userEvent.click(entry("Bowel movement 1").getByRole("button", { name: "Remove" }));
  expect(none()).toHaveProperty("disabled", false);
});

test("it can move to another day, but not one that hasn't happened", async () => {
  // Evening of the 21st in UTC is already the 22nd in Kolkata.
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-12-21T20:00:00Z"));
  const calls = await editDraft();
  const day = editor().getByLabelText("Which day is this for?");

  expect(day.getAttribute("max")).toBe("2026-12-22");
  fireEvent.change(day, { target: { value: "2026-12-20" } });
  expect(
    editor().getByText(
      "The symptoms that will count as not there were worked out for Mon 21 Dec. If you tracked different symptoms on Sun 20 Dec, that may be a little different.",
    ),
  ).toBeDefined();
  await save();

  await screen.findByText("Saved. Thank you!");
  expect(sentEdits(calls)).toMatchObject({ log_date: "2026-12-20" });
});

test("a meal, symptom or time left blank isn't sent", async () => {
  const calls = await editDraft();

  await userEvent.click(editor().getByRole("button", { name: "Add a meal" }));
  await save();
  expect(sentEdits(calls)).toBeUndefined();

  await userEvent.type(entry("Meal 2").getByLabelText("What it was"), "chai");
  await userEvent.selectOptions(editor().getByLabelText("Add a symptom"), "__own_words__");
  await save();
  expect(sentEdits(calls)).toBeUndefined();

  await userEvent.type(entry("Symptom 2").getByLabelText("In your words"), "itchy eyes");
  await userEvent.selectOptions(entry("Symptom 1").getByLabelText("When"), "clock");
  fireEvent.change(entry("Symptom 1").getByLabelText("Time"), { target: { value: "" } });
  await save();
  expect(sentEdits(calls)).toBeUndefined();
  expect(entry("Symptom 1").getByLabelText("Time")).toBeDefined();
});

test("the buttons can't be pressed again while saving", async () => {
  await editDraft();
  let answer: (response: Response) => void = () => {};
  vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((resolve) => { answer = resolve; })));

  await save();

  expect(editor().getByRole("button", { name: "Save changes" })).toHaveProperty("disabled", true);
  expect(editor().getByRole("button", { name: "Cancel" })).toHaveProperty("disabled", true);
  answer(new Response(JSON.stringify({ message: saved, reply })));
  expect(await screen.findByText("Saved. Thank you!")).toBeDefined();
});

test("if the edits can't be saved, it says so and the editor stays", async () => {
  await editDraft({ status: 422, body: { detail: "Unknown symptoms: made_up" } });

  await save();

  expect(await screen.findByRole("alert")).toHaveProperty("textContent", CANT_SAVE_EDITED);
  expect(editor().getByRole("button", { name: "Save changes" })).toHaveProperty("disabled", false);

  await userEvent.click(editor().getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("alert")).toBeNull();
});

test("if edits with a period can't be saved, it points to the Periods page", async () => {
  await editDraft({ status: 422, body: { detail: "That overlaps a period you've already recorded." } });
  await userEvent.click(editor().getByLabelText("A period started that day"));

  await save();

  expect(await screen.findByRole("alert")).toHaveProperty("textContent", CANT_SAVE_EDITED_PERIOD);
});
