import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { SymptomTrend, Trends } from "../api/trends";
import { addDays } from "../dates";
import { OFFLINE } from "../errors";
import { fakeApi, renderAt } from "../test/helpers";
import { ABOUT, NO_SYMPTOMS } from "./Trends";

beforeEach(() => {
  // Evening of the 21st in UTC is already the 22nd in Kolkata.
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-12-21T20:00:00Z"));
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const USER = { id: "u1", email: "made-up@example.com", name: "Asha", timezone: "Asia/Kolkata", set_up: true };
const ME = { "GET /auth/me": { status: 200, body: USER } };
const LAST_30 = "/trends?from=2026-11-23&to=2026-12-22";
const LAST_90 = "/trends?from=2026-09-24&to=2026-12-22";
// The last five days: check-ins on the 18th, 20th, 21st and 22nd.
const CHECKED_IN = ["2026-12-18", "2026-12-20", "2026-12-21", "2026-12-22"];

type SymptomDays = Record<string, { present: boolean; worst?: number }>;

function trends(from: string, count: number, symptoms: [string, string, SymptomDays][] = []): Trends {
  const dates = Array.from({ length: count }, (_, n) => addDays(from, n));
  return {
    start: dates[0]!,
    end: dates.at(-1)!,
    days: dates.map((log_date) => ({
      log_date, checked_in: CHECKED_IN.includes(log_date), energy: null, mood: null, stress: null,
      sleep_hours: null, no_bowel_movement: false, bowel_types: [],
    })),
    symptoms: symptoms.map(([key, label, known]): SymptomTrend => ({
      key, label,
      days: dates.map((log_date) => ({
        log_date, present: known[log_date]?.present ?? null, worst: known[log_date]?.worst ?? null,
      })),
    })),
  };
}
const BLOATING: [string, string, SymptomDays] = ["bloating", "Bloating", {
  "2026-12-18": { present: true, worst: 3 },
  "2026-12-20": { present: true, worst: 2 },
  "2026-12-21": { present: true },
  "2026-12-22": { present: false },
}];

function showTrends(answers: Parameters<typeof fakeApi>[0] = {}) {
  const calls = fakeApi({
    ...ME,
    [`GET ${LAST_30}`]: { status: 200, body: trends("2026-11-23", 30, [BLOATING]) },
    ...answers,
  });
  renderAt("/trends");
  return calls;
}
// A mark's tooltip is the <title> inside it. getByTitle only finds ones
// directly under <svg>, so look for it among every chart's marks.
const titled = (title: string) =>
  [...document.querySelectorAll("svg.day-chart title")].find((t) => t.textContent === title)?.parentElement ?? null;
const mark = (title: string) => {
  const found = titled(title);
  if (!found) throw new Error(`No mark titled ${title}`);
  return found;
};
const shape = (title: string) => {
  const rect = mark(title);
  return ["x", "y", "width", "height"].map((name) => Number(rect.getAttribute(name)));
};
const section = (name: string) => within(screen.getByRole("region", { name }));

test("it opens on the last 30 days, ending on the person's own today", async () => {
  const calls = showTrends();

  expect(await screen.findByText("Check-ins on 4 of 30 days.")).toBeDefined();
  expect(screen.getByRole("heading", { name: "Trends" })).toBeDefined();
  expect(screen.getByText(ABOUT)).toBeDefined();
  expect(screen.getByLabelText("Last 30 days")).toHaveProperty("checked", true);
  expect(calls.map((c) => c.path)).toContain(LAST_30);
  const menu = within(screen.getByRole("navigation", { name: "Main" }));
  expect(menu.getAllByRole("link").map((link) => link.textContent)).toEqual([
    "Today", "Trends", "Patterns", "For my doctor",
  ]);
  expect(menu.getByRole("link", { name: "Trends" }).getAttribute("href")).toBe("/trends");
});

test("check-ins have a mark, other days have none, and the list says both", async () => {
  showTrends();
  await screen.findByText("Check-ins on 4 of 30 days.");
  const checkIns = section("Check-ins");

  expect(checkIns.getByRole("img", { name: "Check-ins, day by day" })).toBeDefined();
  // 30 columns of 20 units across 600: the 26th column (the 18th) starts at 500.
  expect(shape("Fri 18 Dec: checked in")).toEqual([504, 0, 12, 12]);
  expect(titled("Sat 19 Dec: no check-in")).toBeNull();
  const list = checkIns.getAllByRole("listitem").map((item) => item.textContent);
  expect(list).toHaveLength(30);
  expect(list.slice(-5)).toEqual([
    "Fri 18 Dec: checked in", "Sat 19 Dec: no check-in", "Sun 20 Dec: checked in",
    "Mon 21 Dec: checked in", "Tue 22 Dec: checked in",
  ]);
});

test("a symptom's bar is as tall as it was bad, and blank when not known", async () => {
  showTrends();
  const bloating = within(await screen.findByRole("region", { name: "Bloating" }));

  expect(bloating.getByRole("heading").textContent).toBe(
    "Bloating: on 3 of 4 days you checked in and were tracking it",
  );
  expect(shape("Fri 18 Dec: Bloating, severe")).toEqual([504, 0, 12, 24]);
  expect(shape("Sun 20 Dec: Bloating, moderate")).toEqual([544, 8, 12, 16]);
  // There, how bad not said: a thin full-height line.
  expect(shape("Mon 21 Dec: Bloating, there, how bad not said")).toEqual([569, 0, 2, 24]);
  // Tracked and checked in, not there: a short mark on the baseline.
  expect(shape("Tue 22 Dec: Bloating, not there")).toEqual([584, 21, 12, 3]);
  expect([...document.querySelectorAll("svg.day-chart title")].some((t) => t.textContent!.startsWith("Sat 19 Dec"))).toBe(false);
  expect(bloating.getAllByRole("listitem").map((item) => item.textContent).slice(-5)).toEqual([
    "Fri 18 Dec: severe", "Sat 19 Dec: not known", "Sun 20 Dec: moderate",
    "Mon 21 Dec: there, how bad not said", "Tue 22 Dec: not there",
  ]);
});

test("mild is a third of the height, and one day reads as a day", async () => {
  const mild: [string, string, SymptomDays] = ["gas", "Gas", { "2026-12-22": { present: true, worst: 1 } }];
  showTrends({ [`GET ${LAST_30}`]: { status: 200, body: trends("2026-11-23", 30, [mild]) } });

  const gas = within(await screen.findByRole("region", { name: "Gas" }));

  expect(shape("Tue 22 Dec: Gas, mild")).toEqual([584, 16, 12, 8]);
  expect(gas.getByRole("heading").textContent).toBe("Gas: on 1 of 1 day you checked in and were tracking it");
});

test("each Monday has a faint line, so days can be counted", async () => {
  showTrends();
  await screen.findByText("Check-ins on 4 of 30 days.");

  const chart = section("Check-ins").getByRole("img");
  // Mondays from 23 Nov: the 23rd and 30th, then 7, 14 and 21 Dec.
  expect([...chart.querySelectorAll("line.monday")].map((line) => line.getAttribute("x1"))).toEqual([
    "0", "140", "280", "420", "560",
  ]);
});

test("the last 90 days can be chosen instead", async () => {
  const calls = showTrends({ [`GET ${LAST_90}`]: { status: 200, body: trends("2026-09-24", 90, [BLOATING]) } });
  await screen.findByText("Check-ins on 4 of 30 days.");

  await userEvent.click(screen.getByLabelText("Last 90 days"));

  expect(await screen.findByText("Check-ins on 4 of 90 days.")).toBeDefined();
  expect(screen.getByLabelText("Last 90 days")).toHaveProperty("checked", true);
  expect(calls.at(-1)!.path).toBe(LAST_90);
  // Narrower columns, same height: 90 of them across 600.
  const [, , width, height] = shape("Fri 18 Dec: checked in");
  expect([width, height]).toEqual([4, 12]);
});

// Answers each trends request only when the test says so.
function heldAnswers() {
  const answers: Record<string, (response: Response) => void> = {};
  vi.stubGlobal("fetch", vi.fn((url: string) =>
    url === "/api/auth/me"
      ? Promise.resolve(new Response(JSON.stringify(USER)))
      : new Promise<Response>((resolve) => { answers[url] = resolve; }),
  ));
  return (path: string, body: Trends) => answers[`/api${path}`]!(new Response(JSON.stringify(body)));
}

test("choosing another range clears the charts until its answer comes", async () => {
  const answer = heldAnswers();
  renderAt("/trends");
  await screen.findByLabelText("Last 90 days");
  answer(LAST_30, trends("2026-11-23", 30));
  await screen.findByText("Check-ins on 4 of 30 days.");

  await userEvent.click(screen.getByLabelText("Last 90 days"));

  expect(screen.getByRole("status")).toHaveProperty("textContent", "Loading…");
  expect(screen.queryByText("Check-ins on 4 of 30 days.")).toBeNull();
  answer(LAST_90, trends("2026-09-24", 90));
  expect(await screen.findByText("Check-ins on 4 of 90 days.")).toBeDefined();
});

test("a slower answer for the range chosen before doesn't replace the new one", async () => {
  const answer = heldAnswers();
  renderAt("/trends");
  await screen.findByLabelText("Last 90 days");

  await userEvent.click(screen.getByLabelText("Last 90 days"));
  answer(LAST_90, trends("2026-09-24", 90));
  await screen.findByText("Check-ins on 4 of 90 days.");
  answer(LAST_30, trends("2026-11-23", 30));

  await waitFor(() => expect(screen.queryByText("Check-ins on 4 of 30 days.")).toBeNull());
  expect(screen.getByText("Check-ins on 4 of 90 days.")).toBeDefined();
});

test("with no tracked symptoms it says so, and free text points to the summary", async () => {
  showTrends({ [`GET ${LAST_30}`]: { status: 200, body: trends("2026-11-23", 30) } });

  expect(await screen.findByText(NO_SYMPTOMS)).toBeDefined();
  expect(screen.getByRole("link", { name: "summary" }).getAttribute("href")).toBe("/doctor");
});

test("while it loads it says so, and if it fails it can be asked again", async () => {
  showTrends({ [`GET ${LAST_30}`]: "offline" });

  expect(screen.getByRole("status")).toHaveProperty("textContent", "Loading…");
  expect(await screen.findByRole("alert")).toHaveProperty("textContent", OFFLINE);
  fakeApi({ ...ME, [`GET ${LAST_30}`]: { status: 200, body: trends("2026-11-23", 30) } });
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));

  expect(await screen.findByText("Check-ins on 4 of 30 days.")).toBeDefined();
  expect(screen.queryByRole("alert")).toBeNull();
});
