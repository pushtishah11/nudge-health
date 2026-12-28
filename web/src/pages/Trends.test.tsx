import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { MedicineTrend, SymptomTrend, TrendDay, Trends } from "../api/trends";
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
type DoseDays = Record<string, { taken?: number; not_taken?: number }>;

function trends(
  from: string,
  count: number,
  symptoms: [string, string, SymptomDays][] = [],
  values: Record<string, Partial<TrendDay>> = {},
  medicines: [string, string | null, DoseDays][] = [],
): Trends {
  const dates = Array.from({ length: count }, (_, n) => addDays(from, n));
  return {
    start: dates[0]!,
    end: dates.at(-1)!,
    days: dates.map((log_date) => ({
      log_date, checked_in: CHECKED_IN.includes(log_date), energy: null, mood: null, stress: null,
      sleep_hours: null, no_bowel_movement: false, bowel_types: [], activities: [], period: false,
      ...values[log_date],
    })),
    symptoms: symptoms.map(([key, label, known]): SymptomTrend => ({
      key, label,
      days: dates.map((log_date) => ({
        log_date, present: known[log_date]?.present ?? null, worst: known[log_date]?.worst ?? null,
      })),
    })),
    medicines: medicines.map(([name, dose, said], n): MedicineTrend => ({
      id: `med-${n}`, name, dose,
      days: dates.map((log_date) => ({ log_date, taken: said[log_date]?.taken ?? 0, not_taken: said[log_date]?.not_taken ?? 0 })),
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
// What a mark means is in its data-says, among every chart's marks.
const titled = (title: string) =>
  [...document.querySelectorAll("svg.day-chart [data-says]")].find((m) => m.getAttribute("data-says") === title) ?? null;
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
    "Today", "Trends", "Patterns", "Labs", "Periods", "Medicines", "For my doctor", "Settings",
  ]);
  expect(menu.getByRole("link", { name: "Trends" }).getAttribute("href")).toBe("/trends");
});

test("check-ins have a mark, other days have none, and the list says both", async () => {
  showTrends();
  await screen.findByText("Check-ins on 4 of 30 days.");
  const checkIns = section("Check-ins");

  expect(checkIns.getByRole("img", { name: "Check-ins, day by day" })).toBeDefined();
  // After the 96-unit gutter, 30 columns of 20 units: the 26th (the 18th)
  // starts at 596, and its mark is the middle 60% of it.
  expect(shape("Fri 18 Dec: checked in")).toEqual([600, 0, 12, 24]);
  expect(titled("Sat 19 Dec: no check-in")).toBeNull();
  const list = checkIns.getAllByRole("listitem").map((item) => item.textContent);
  expect(list).toHaveLength(30);
  expect(list.slice(-5)).toEqual([
    "Fri 18 Dec: checked in", "Sat 19 Dec: no check-in", "Sun 20 Dec: checked in",
    "Mon 21 Dec: checked in", "Tue 22 Dec: checked in",
  ]);
});

test("days inside a recorded period have a mark, and the list says every day", async () => {
  const days = { "2026-12-19": { period: true }, "2026-12-20": { period: true }, "2026-12-22": { period: true } };
  showTrends({ [`GET ${LAST_30}`]: { status: 200, body: trends("2026-11-23", 30, [], days) } });
  const periods = within(await screen.findByRole("region", { name: "Periods" }));

  expect(periods.getByRole("img", { name: "Periods, day by day" })).toBeDefined();
  // A period day is marked whether or not there was a check-in (the 19th).
  expect(shape("Sat 19 Dec: period")).toEqual([620, 0, 12, 24]);
  expect(titled("Mon 21 Dec: no period recorded")).toBeNull();
  expect(periods.getByRole("link", { name: "Periods" }).getAttribute("href")).toBe("/periods");
  const dayList = within(periods.getByText("Show the days as a list").closest("details")!);
  const list = dayList.getAllByRole("listitem").map((item) => item.textContent);
  expect(list).toHaveLength(30);
  expect(list.slice(-5)).toEqual([
    "Fri 18 Dec: no period recorded", "Sat 19 Dec: period", "Sun 20 Dec: period",
    "Mon 21 Dec: no period recorded", "Tue 22 Dec: period",
  ]);
});

test("with no period recorded in the range there is no periods chart", async () => {
  showTrends();
  await screen.findByText("Check-ins on 4 of 30 days.");

  expect(screen.queryByRole("region", { name: "Periods" })).toBeNull();
  expect(screen.queryByRole("img", { name: "Periods, day by day" })).toBeNull();
});

test("a symptom's bar is as tall as it was bad, and blank when not known", async () => {
  showTrends();
  const bloating = within(await screen.findByRole("region", { name: "Bloating" }));

  expect(bloating.getByRole("heading").textContent).toBe(
    "Bloating: on 3 of 4 days you checked in and were tracking it",
  );
  expect(shape("Fri 18 Dec: Bloating, severe")).toEqual([600, 0, 12, 60]);
  expect(shape("Sun 20 Dec: Bloating, moderate")).toEqual([640, 20, 12, 40]);
  // There, how bad not said: a thin full-height line.
  expect(shape("Mon 21 Dec: Bloating, there, how bad not said")).toEqual([665, 0, 2, 60]);
  // Tracked and checked in, not there: a short mark on the baseline.
  expect(shape("Tue 22 Dec: Bloating, not there")).toEqual([680, 54, 12, 6]);
  expect([...document.querySelectorAll("svg.day-chart [data-says]")].some((m) => m.getAttribute("data-says")!.startsWith("Sat 19 Dec"))).toBe(false);
  expect(bloating.getAllByRole("listitem").map((item) => item.textContent).slice(-5)).toEqual([
    "Fri 18 Dec: severe", "Sat 19 Dec: not known", "Sun 20 Dec: moderate",
    "Mon 21 Dec: there, how bad not said", "Tue 22 Dec: not there",
  ]);
});

test("mild is a third of the height, and one day reads as a day", async () => {
  const mild: [string, string, SymptomDays] = ["gas", "Gas", { "2026-12-22": { present: true, worst: 1 } }];
  showTrends({ [`GET ${LAST_30}`]: { status: 200, body: trends("2026-11-23", 30, [mild]) } });

  const gas = within(await screen.findByRole("region", { name: "Gas" }));

  expect(shape("Tue 22 Dec: Gas, mild")).toEqual([680, 40, 12, 20]);
  expect(gas.getByRole("heading").textContent).toBe("Gas: on 1 of 1 day you checked in and were tracking it");
});

const dates = (chart: HTMLElement) =>
  [...chart.querySelectorAll("text.date-label")].map((label) => [label.textContent, Number(label.getAttribute("x"))]);

test("each Monday has a faint line and its date under the chart, so days can be counted", async () => {
  showTrends();
  await screen.findByText("Check-ins on 4 of 30 days.");

  const chart = section("Check-ins").getByRole("img");
  // Mondays from 23 Nov: the 23rd and 30th, then 7, 14 and 21 Dec.
  expect([...chart.querySelectorAll("line.monday")].map((line) => line.getAttribute("x1"))).toEqual([
    "96", "236", "376", "516", "656",
  ]);
  // The first day is a Monday too, so it's named once. The 21st still fits
  // before the edge, at 656 of 696.
  expect(dates(chart)).toEqual([["23 Nov", 96], ["30 Nov", 236], ["7 Dec", 376], ["14 Dec", 516], ["21 Dec", 656]]);
  // Every chart has its dates, under its baseline.
  for (const svg of document.querySelectorAll<HTMLElement>("svg.day-chart")) {
    expect(dates(svg).map(([date]) => date)).toEqual(["23 Nov", "30 Nov", "7 Dec", "14 Dec", "21 Dec"]);
    const baseline = Number(svg.querySelector("line.baseline")!.getAttribute("y1"));
    for (const label of svg.querySelectorAll("text.date-label")) {
      expect(Number(label.getAttribute("y"))).toBeGreaterThan(baseline);
    }
  }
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
  expect([width, height]).toEqual([4, 24]);
  // Its corners are rounded by a quarter of its width at most.
  expect(Number(mark("Fri 18 Dec: checked in").getAttribute("rx"))).toBe(1);
  // The first day, a Thursday, is named. Monday the 28th is too close to it
  // to be written, and Monday the 21st too close to the edge, but every
  // Monday keeps its line.
  const chart = section("Check-ins").getByRole("img");
  const written = dates(chart).map(([date]) => date);
  expect(written[0]).toBe("24 Sept");
  expect(written[1]).toBe("5 Oct");
  expect(written.at(-1)).toBe("14 Dec");
  expect(written).not.toContain("28 Sept");
  expect(written).not.toContain("21 Dec");
  expect(chart.querySelectorAll("line.monday")).toHaveLength(13);
});

// Answers each trends request only when the test says so.
function heldAnswers() {
  const answers: Record<string, (response: Response) => void> = {};
  vi.stubGlobal("fetch", vi.fn((url: string) =>
    url === "/api/auth/me"
      ? Promise.resolve(new Response(JSON.stringify(USER)))
      : new Promise<Response>((resolve) => { answers[url] = resolve; }),
  ));
  // The page may not have asked yet, so wait for the request before answering it.
  return async (path: string, body: Trends) => {
    const url = `/api${path}`;
    await waitFor(() => expect(answers[url]).toBeDefined());
    answers[url]!(new Response(JSON.stringify(body)));
  };
}

test("choosing another range clears the charts until its answer comes", async () => {
  const answer = heldAnswers();
  renderAt("/trends");
  await screen.findByLabelText("Last 90 days");
  await answer(LAST_30, trends("2026-11-23", 30));
  await screen.findByText("Check-ins on 4 of 30 days.");

  await userEvent.click(screen.getByLabelText("Last 90 days"));

  expect(screen.getByRole("status")).toHaveProperty("textContent", "Loading…");
  expect(screen.queryByText("Check-ins on 4 of 30 days.")).toBeNull();
  await answer(LAST_90, trends("2026-09-24", 90));
  expect(await screen.findByText("Check-ins on 4 of 90 days.")).toBeDefined();
});

test("a slower answer for the range chosen before doesn't replace the new one", async () => {
  const answer = heldAnswers();
  renderAt("/trends");
  await screen.findByLabelText("Last 90 days");

  await userEvent.click(screen.getByLabelText("Last 90 days"));
  await answer(LAST_90, trends("2026-09-24", 90));
  await screen.findByText("Check-ins on 4 of 90 days.");
  await answer(LAST_30, trends("2026-11-23", 30));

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

// Fri 18: ratings, 6.5 hours, two type 4s and one not said. Sat 19: no
// check-in. Sun 20: energy 5 and 14 hours. Mon 21: no bowel movement, said
// so. Tue 22: a check-in with nothing else.
const VALUES: Record<string, Partial<TrendDay>> = {
  "2026-12-18": { energy: 2, mood: 4, stress: 5, sleep_hours: 6.5, bowel_types: [4, 4, null] },
  "2026-12-20": { energy: 5, sleep_hours: 14 },
  "2026-12-21": { no_bowel_movement: true },
};
function showDays(values = VALUES) {
  showTrends({ [`GET ${LAST_30}`]: { status: 200, body: trends("2026-11-23", 30, [], values) } });
}
const centre = (title: string) => ["cx", "cy"].map((name) => Number(mark(title).getAttribute(name)));
const levels = (region: string) =>
  [...section(region).getByRole("img").querySelectorAll("text.level-label")].map((label) => label.textContent);
// The line's path, one stroke a day: "M" starts a line at a day's value,
// "L" joins it to the day before's.
const strokes = (region: string) =>
  section(region).getByRole("img").querySelector("path.join")!.getAttribute("d")!.match(/[ML][^ML]+/g)!.map((stroke) => stroke.trim());
const listed = (region: string) => section(region).getAllByRole("listitem").map((item) => item.textContent);

test("ratings are dots at their score, with their counts", async () => {
  showDays();
  await screen.findByRole("region", { name: "Energy" });

  expect(section("Energy").getByRole("heading").textContent).toBe(
    "Energy (1 exhausted, 5 full of energy): reported on 2 of 4 check-in days",
  );
  expect(section("Mood").getByRole("heading").textContent).toBe("Mood (1 very low, 5 great): reported on 1 of 4 check-in days");
  expect(section("Stress").getByRole("heading").textContent).toBe("Stress (1 none, 5 very high): reported on 1 of 4 check-in days");
  // The middle of the 26th column, with 1 at the bottom and 5 at the top.
  expect(centre("Fri 18 Dec: energy 2")).toEqual([606, 84]);
  expect(centre("Fri 18 Dec: mood 4")).toEqual([606, 36]);
  expect(centre("Sun 20 Dec: energy 5")).toEqual([646, 12]);
  expect(Number(mark("Fri 18 Dec: energy 2").getAttribute("r"))).toBe(5);
  // The ends say what they mean, in the scale's own words.
  expect(levels("Energy")).toEqual(["1 exhausted", "2", "3", "4", "5 full of energy"]);
  expect(levels("Mood")).toEqual(["1 very low", "2", "3", "4", "5 great"]);
  expect(levels("Stress")).toEqual(["1 none", "2", "3", "4", "5 very high"]);
  // Each label sits on its own line.
  const chart = section("Energy").getByRole("img");
  expect([...chart.querySelectorAll("text.level-label")].map((label) => label.getAttribute("y"))).toEqual(
    [...chart.querySelectorAll("line.level")].map((line) => line.getAttribute("y1")),
  );
  expect([...chart.querySelectorAll("line.level")].map((line) => line.getAttribute("y1"))).toEqual([
    "108", "84", "60", "36", "12",
  ]);
  // The 18th and the 20th have the 19th between them, with no score, so
  // nothing joins them: each only starts a line that goes nowhere.
  expect(strokes("Energy")).toEqual(["M606 84", "M646 12"]);
  expect(listed("Energy").slice(-5)).toEqual([
    "Fri 18 Dec: 2", "Sat 19 Dec: no check-in", "Sun 20 Dec: 5", "Mon 21 Dec: not reported", "Tue 22 Dec: not reported",
  ]);
});

test("a dot is as big as its column allows, so it never reaches the next day's", async () => {
  showTrends({ [`GET ${LAST_90}`]: { status: 200, body: trends("2026-09-24", 90, [], VALUES) } });
  await screen.findByText("Check-ins on 4 of 30 days.");
  await userEvent.click(screen.getByLabelText("Last 90 days"));
  await screen.findByText("Check-ins on 4 of 90 days.");

  // 90 columns of 600/90 units: a dot is 45% of one across, either side of
  // its middle, so two days' dots keep a gap between them.
  const r = Number(mark("Fri 18 Dec: energy 2").getAttribute("r"));
  expect(r).toBeCloseTo((600 / 90) * 0.45);
  expect(2 * r).toBeLessThan(600 / 90);
});

test("symptom bars have rounded corners, and height still says how bad", async () => {
  showTrends();
  await screen.findByRole("region", { name: "Bloating" });

  expect(Number(mark("Fri 18 Dec: Bloating, severe").getAttribute("rx"))).toBe(3);
  // The thin line is rounded only a little, so it stays a line.
  expect(Number(mark("Mon 21 Dec: Bloating, there, how bad not said").getAttribute("rx"))).toBe(0.5);
});

test("a line joins only days next to each other that both have a value", async () => {
  showDays({
    "2026-12-18": { energy: 2, sleep_hours: 6 },
    "2026-12-20": { energy: 5, sleep_hours: 7 },
    "2026-12-21": { energy: 3, sleep_hours: 8 },
    "2026-12-22": { energy: 4 },
  });
  await screen.findByRole("region", { name: "Energy" });

  // The 18th stands alone, the 19th breaks the line, then the 20th, 21st
  // and 22nd are joined.
  expect(strokes("Energy")).toEqual(["M606 84", "M646 12", "L666 60", "L686 36"]);
  // Sleep's line stops at the 21st: the 22nd has no hours.
  expect(strokes("Sleep").map((stroke) => stroke[0])).toEqual(["M", "M", "L"]);
  // Mood was given on no day, so its line draws nothing.
  expect(section("Mood").getByRole("img").querySelector("path.join")!.getAttribute("d")).toBe("");
  // The marks and the list say every value, so the line is hidden from
  // screen readers.
  expect(section("Energy").getByRole("img").querySelector("path.join")!.getAttribute("aria-hidden")).toBe("true");
  // Charts that aren't values on a scale have no line.
  for (const region of ["Check-ins", "Bowel movements"]) {
    expect(section(region).queryAllByRole("img").flatMap((img) => [...img.querySelectorAll("path")])).toHaveLength(0);
  }
});

// jsdom lays nothing out, so a chart is given the size it would have on
// screen, one pixel per unit from the page's left edge, before the pointer
// moves to x on it.
function pointAt(chart: HTMLElement, x: number) {
  chart.getBoundingClientRect = () => DOMRect.fromRect({ x: 0, y: 0, width: 696, height: 150 });
  fireEvent.pointerMove(chart, { clientX: x });
}
const card = (region: string) => section(region).queryByText((_, element) => element?.className === "day-card");
const guide = (region: string) => section(region).getByRole("img").querySelector("line.guide");

test("pointing at a day draws a line down it and a card with what it was, from the list's own words", async () => {
  showDays();
  await screen.findByRole("region", { name: "Energy" });
  const energy = section("Energy").getByRole("img");

  expect(card("Energy")).toBeNull();
  expect(guide("Energy")).toBeNull();
  // Anywhere in the 18th's column, from 596 to 616, not only on its dot.
  pointAt(energy, 612);
  expect(card("Energy")!.textContent).toBe("Fri 18 Dec: 2");
  expect(listed("Energy")).toContain("Fri 18 Dec: 2");
  expect(guide("Energy")!.getAttribute("x1")).toBe("606");
  // Two thirds across or so, the card hangs that far to the left of its
  // day, so it stays on the chart.
  const across = `${(606 / 696) * 100}%`;
  expect(card("Energy")!.style.left).toBe(across);
  expect(card("Energy")!.style.transform).toBe(`translateX(-${across})`);
  // The list says every day already, so screen readers skip the card.
  expect(card("Energy")!.getAttribute("aria-hidden")).toBe("true");
  // Only the chart pointed at has one.
  expect(card("Mood")).toBeNull();

  // A day with nothing logged says so, rather than showing nothing.
  pointAt(energy, 620);
  expect(card("Energy")!.textContent).toBe("Sat 19 Dec: no check-in");

  // Nothing for the gutter, or once the pointer leaves.
  pointAt(energy, 90);
  expect(card("Energy")).toBeNull();
  pointAt(energy, 690);
  expect(card("Energy")!.textContent).toBe("Tue 22 Dec: not reported");
  fireEvent.pointerLeave(energy);
  expect(card("Energy")).toBeNull();
  expect(guide("Energy")).toBeNull();
});

test("no mark has a tooltip of its own, which the browser would show over the card", async () => {
  showTrends({
    [`GET ${LAST_30}`]: {
      status: 200,
      body: trends("2026-11-23", 30, [BLOATING], { ...VALUES, "2026-12-22": { period: true, activities: [{ what: "walk", minutes: null }] } }, [THYRONORM]),
    },
  });
  await screen.findByRole("region", { name: "Bowel movements" });

  expect(document.querySelectorAll("svg.day-chart [data-says]").length).toBeGreaterThan(0);
  expect(document.querySelectorAll("svg.day-chart title, svg.day-chart [title]")).toHaveLength(0);
});

test("every chart's card says what its own list says", async () => {
  showTrends();
  await screen.findByRole("region", { name: "Bloating" });

  pointAt(section("Check-ins").getByRole("img"), 606);
  expect(card("Check-ins")!.textContent).toBe("Fri 18 Dec: checked in");
  pointAt(section("Bloating").getByRole("img"), 646);
  expect(card("Bloating")!.textContent).toBe("Sun 20 Dec: moderate");
  // Near the left edge the card hangs right of its day.
  pointAt(section("Bloating").getByRole("img"), 100);
  expect(card("Bloating")!.textContent).toBe("Mon 23 Nov: not known");
  expect(card("Bloating")!.style.left).toBe(`${(106 / 696) * 100}%`);
});

test("sleep is a dot at its hours, on a scale tall enough for the longest night", async () => {
  showDays();
  await screen.findByRole("region", { name: "Sleep" });

  expect(section("Sleep").getByRole("heading").textContent).toBe("Sleep, in hours: reported on 2 of 4 check-in days");
  // 14 hours is the longest, so it's at the top (6 units down, for room).
  expect(centre("Sun 20 Dec: slept 14 hours")).toEqual([646, 6]);
  const [, y] = centre("Fri 18 Dec: slept 6.5 hours");
  expect(y).toBeCloseTo(120 - (6.5 / 14) * 114);
  expect(levels("Sleep")).toEqual(["0h", "4h", "8h", "12h"]);
  expect(listed("Sleep").slice(-5)).toEqual([
    "Fri 18 Dec: 6.5 hours", "Sat 19 Dec: no check-in", "Sun 20 Dec: 14 hours",
    "Mon 21 Dec: not reported", "Tue 22 Dec: not reported",
  ]);
});

test("short nights keep a 12-hour scale, and one hour reads as an hour", async () => {
  showDays({ "2026-12-22": { sleep_hours: 1 } });
  await screen.findByRole("region", { name: "Sleep" });

  expect(centre("Tue 22 Dec: slept 1 hour")).toEqual([686, 120 - 114 / 12]);
  expect(levels("Sleep")).toEqual(["0h", "4h", "8h", "12h"]);
});

test("bowel movements are dots by type, and a ring only where none was said", async () => {
  showDays();
  await screen.findByRole("region", { name: "Bowel movements" });
  const bowel = section("Bowel movements");

  expect(bowel.getByText("3 bowel movements logged on your 4 check-in days, and none at all on 1 day.")).toBeDefined();
  // Bottom to top: none, not said, then types 1 to 7, 14 units a row.
  expect(levels("Bowel movements")).toEqual([
    "none", "not said", "Type 1", "Type 2", "Type 3", "Type 4", "Type 5", "Type 6", "Type 7",
  ]);
  expect(centre("Fri 18 Dec: 2 at type 4")).toEqual([606, 49]);
  expect(centre("Fri 18 Dec: type not said")).toEqual([606, 105]);
  expect(centre("Mon 21 Dec: no bowel movement")).toEqual([666, 119]);
  expect(mark("Mon 21 Dec: no bowel movement").getAttribute("class")).toBe("ring");
  expect(mark("Fri 18 Dec: 2 at type 4").getAttribute("class")).toBe("mark");
  // Nothing logged on a check-in day is an empty column, not a ring.
  expect(titled("Tue 22 Dec: no bowel movement")).toBeNull();
  expect(listed("Bowel movements").slice(-5)).toEqual([
    "Fri 18 Dec: type 4, type 4, type not said", "Sat 19 Dec: no check-in", "Sun 20 Dec: none logged",
    "Mon 21 Dec: no bowel movement", "Tue 22 Dec: none logged",
  ]);
});

test("with no day said to have none, the sentence doesn't count zero of them", async () => {
  showDays({ ...VALUES, "2026-12-21": {} });
  await screen.findByRole("region", { name: "Bowel movements" });

  expect(section("Bowel movements").getByText("3 bowel movements logged on your 4 check-in days.")).toBeDefined();
  expect(section("Bowel movements").queryByText(/none at all/)).toBeNull();
});

test("an activity day has a dot saying what, in the person's words, and blank otherwise", async () => {
  showDays({
    "2026-12-18": { activities: [{ what: "evening walk", minutes: 30 }, { what: "yoga", minutes: null }] },
    "2026-12-21": { activities: [{ what: "gym gayi", minutes: 1 }] },
  });
  const activity = within(await screen.findByRole("region", { name: "Activity" }));

  expect(activity.getByRole("img", { name: "Activity, day by day" })).toBeDefined();
  // The 18th is the 26th column, so its middle is at 606, on the one row.
  expect(centre("Fri 18 Dec: evening walk, 30 minutes; yoga")).toEqual([606, 12]);
  expect(mark("Mon 21 Dec: gym gayi, 1 minute").getAttribute("class")).toBe("mark");
  expect(document.querySelectorAll("svg[aria-label='Activity, day by day'] circle")).toHaveLength(2);
  const dayList = within(activity.getByText("Show the days as a list").closest("details")!);
  const list = dayList.getAllByRole("listitem").map((item) => item.textContent);
  expect(list).toHaveLength(30);
  expect(list.slice(-5)).toEqual([
    "Fri 18 Dec: evening walk, 30 minutes; yoga", "Sat 19 Dec: no check-in", "Sun 20 Dec: none logged",
    "Mon 21 Dec: gym gayi, 1 minute", "Tue 22 Dec: none logged",
  ]);
  // No totals or counts of active days: only what was said.
  expect(activity.queryByText(/total|days active|\d+ of \d+/i)).toBeNull();
});

test("with no activity logged in the range there is no activity section", async () => {
  showTrends();
  await screen.findByText("Check-ins on 4 of 30 days.");

  expect(screen.queryByRole("region", { name: "Activity" })).toBeNull();
  expect(screen.queryByRole("img", { name: "Activity, day by day" })).toBeNull();
});

const THYRONORM: [string, string | null, DoseDays] = ["Thyronorm", "50 mcg", {
  "2026-12-18": { taken: 1 },
  "2026-12-20": { taken: 2, not_taken: 1 },
  "2026-12-21": { not_taken: 1 },
}];
const showMedicines = (...medicines: [string, string | null, DoseDays][]) =>
  showTrends({ [`GET ${LAST_30}`]: { status: 200, body: trends("2026-11-23", 30, [], {}, medicines) } });

test("a medicine has a dot where it was said taken, a ring where said not taken, and blank otherwise", async () => {
  showMedicines(THYRONORM);
  const medicines = within(await screen.findByRole("region", { name: "Medicines" }));
  const thyronorm = within(medicines.getByRole("region", { name: "Thyronorm (50 mcg)" }));

  expect(thyronorm.getByRole("heading").textContent).toBe("Thyronorm (50 mcg)");
  expect(thyronorm.getByRole("img", { name: "Thyronorm (50 mcg), day by day" })).toBeDefined();
  expect(levels("Thyronorm (50 mcg)")).toEqual(["taken", "not taken"]);
  // The 18th is the 26th column, so its middle is at 606.
  expect(centre("Fri 18 Dec: Thyronorm (50 mcg), taken")).toEqual([606, 9]);
  expect(mark("Fri 18 Dec: Thyronorm (50 mcg), taken").getAttribute("class")).toBe("mark");
  // Both on one day, each on its own row.
  expect(centre("Sun 20 Dec: Thyronorm (50 mcg), 2 taken")).toEqual([646, 9]);
  expect(centre("Sun 20 Dec: Thyronorm (50 mcg), not taken")).toEqual([646, 27]);
  expect(mark("Mon 21 Dec: Thyronorm (50 mcg), not taken").getAttribute("class")).toBe("ring");
  expect(document.querySelectorAll("svg[aria-label='Thyronorm (50 mcg), day by day'] circle")).toHaveLength(4);
  expect(listed("Thyronorm (50 mcg)").slice(-5)).toEqual([
    "Fri 18 Dec: taken", "Sat 19 Dec: no check-in", "Sun 20 Dec: 2 taken, not taken",
    "Mon 21 Dec: not taken", "Tue 22 Dec: not mentioned",
  ]);
  expect(medicines.getByRole("link", { name: "Medicines" }).getAttribute("href")).toBe("/medicines");
});

test("each medicine has its own chart, in the order they come", async () => {
  showMedicines(["Vitamin D", null, { "2026-12-22": { taken: 1 } }], THYRONORM);
  const medicines = within(await screen.findByRole("region", { name: "Medicines" }));

  expect(medicines.getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual([
    "Vitamin D", "Thyronorm (50 mcg)",
  ]);
});

test("with no dose said in the range there is no medicines section", async () => {
  showTrends();
  await screen.findByText("Check-ins on 4 of 30 days.");

  expect(screen.queryByRole("region", { name: "Medicines" })).toBeNull();
  expect(screen.queryByRole("heading", { name: "Medicines" })).toBeNull();
});

test("every chart keeps the same columns, so a day lines up down the page", async () => {
  showTrends({
    [`GET ${LAST_30}`]: {
      status: 200,
      body: trends(
        "2026-11-23", 30, [],
        { ...VALUES, "2026-12-22": { period: true, activities: [{ what: "walk", minutes: null }] } },
        [THYRONORM],
      ),
    },
  });
  await screen.findByRole("region", { name: "Bowel movements" });

  const charts = [...document.querySelectorAll("svg.day-chart")];
  // Check-ins, periods, energy, mood, stress, sleep, bowel, activity and one
  // medicine (no symptoms tracked).
  expect(charts.length).toBe(9);
  for (const chart of charts) {
    expect(chart.getAttribute("viewBox")!.split(" ").slice(0, 3)).toEqual(["0", "0", "696"]);
    expect(chart.querySelector("line.baseline")!.getAttribute("x1")).toBe("96");
  }
});

// Stands in for the browser measuring each chart's frame, as wide as `width`.
function framesAre(width: number) {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(private readonly seen: (entries: { contentRect: { width: number } }[]) => void) {}
      observe() {
        this.seen([{ contentRect: { width } }]);
      }
      disconnect() {}
    },
  );
}

test("on a narrow screen a chart is drawn as wide as it is, so its words keep their size", async () => {
  // A phone: the chart's frame is 336 pixels, less than the 696 it's drawn at.
  framesAre(336);
  showDays();
  await screen.findByRole("region", { name: "Energy" });

  const energy = section("Energy").getByRole("img");
  // One unit to a pixel, the same height as on a wide screen: nothing shrinks.
  expect(energy.getAttribute("viewBox")).toBe("0 0 336 134");
  expect(energy.querySelector("line.baseline")!.getAttribute("x2")).toBe("336");
  // The days get narrower instead, 8 each, so fewer dates fit: 21 Dec would
  // run off the edge.
  expect(dates(energy)).toEqual([["23 Nov", 96], ["30 Nov", 152], ["7 Dec", 208], ["14 Dec", 264]]);
  // Every chart is drawn the same, so a day still lines up down the page.
  for (const chart of document.querySelectorAll("svg.day-chart")) {
    expect(chart.getAttribute("viewBox")!.split(" ").slice(0, 3)).toEqual(["0", "0", "336"]);
  }
  // Pointing finds the day under the pointer at this width too: the 18th is 296 to 304.
  energy.getBoundingClientRect = () => DOMRect.fromRect({ x: 0, y: 0, width: 336, height: 134 });
  fireEvent.pointerMove(energy, { clientX: 301 });
  expect(card("Energy")!.textContent).toBe("Fri 18 Dec: 2");
  expect(guide("Energy")!.getAttribute("x1")).toBe("300");
});

test("on a wide screen a chart is scaled up from 696, not drawn wider", async () => {
  framesAre(1000);
  showDays();
  await screen.findByRole("region", { name: "Energy" });

  for (const chart of document.querySelectorAll("svg.day-chart")) {
    expect(chart.getAttribute("viewBox")!.split(" ").slice(0, 3)).toEqual(["0", "0", "696"]);
  }
});
