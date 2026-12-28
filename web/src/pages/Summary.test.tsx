import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { OFFLINE } from "../errors";
import { emptySummary, fakeApi, NO_VISITS, renderAt } from "../test/helpers";
import { AT_MOST_A_YEAR, BOTH_DATES, NOT_AFTER_TODAY, REFUSED, SINCE_A_YEAR_AGO, START_FIRST } from "./Summary";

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
const DEFAULT = "from=2026-09-24&to=2026-12-22";
const base = () => ({
  "GET /auth/me": { status: 200, body: USER },
  "GET /doctor-questions": { status: 200, body: [] },
  ...emptySummary(USER.timezone),
  ...NO_VISITS,
});
// The empty summary, with some check-ins.
const withCheckIns = (days: number, inRange: number) => {
  const [answer] = Object.values(emptySummary(USER.timezone)) as [{ status: number; body: object }];
  return { status: 200, body: { ...answer.body, check_in_days: days, days_in_range: inRange } };
};

function showDoctor(answers: Parameters<typeof fakeApi>[0] = {}) {
  const calls = fakeApi({ ...base(), [`GET /summary?${DEFAULT}`]: withCheckIns(52, 90), ...answers });
  renderAt("/doctor");
  return calls;
}
const from = () => screen.getByLabelText("From");
const to = () => screen.getByLabelText("To");
const frame = () => screen.queryByTitle("The summary as it will print");
const printLink = () => screen.queryByRole("link", { name: "Print or save as PDF" });
const summaryCalls = (calls: ReturnType<typeof fakeApi>) => calls.filter((c) => c.path.startsWith("/summary"));
const choose = async (start: string, end: string) => {
  fireEvent.change(from(), { target: { value: start } });
  fireEvent.change(to(), { target: { value: end } });
  await userEvent.click(screen.getByRole("button", { name: "Update" }));
};

test("it opens on the last 90 days, in the person's own today", async () => {
  const calls = showDoctor();

  expect(await screen.findByText("Check-ins on 52 of 90 days.")).toBeDefined();
  expect(from()).toHaveProperty("value", "2026-09-24");
  expect(to()).toHaveProperty("value", "2026-12-22");
  expect(to().getAttribute("max")).toBe("2026-12-22");
  expect(from().getAttribute("max")).toBe("2026-12-22");
  expect(summaryCalls(calls).map((c) => c.path)).toContain(`/summary?${DEFAULT}`);
});

test("the frame and the print link show the printable page for the range", async () => {
  showDoctor();
  await screen.findByText("Check-ins on 52 of 90 days.");

  expect(frame()!.getAttribute("src")).toBe(`/api/summary/print?${DEFAULT}`);
  expect(printLink()!.getAttribute("href")).toBe(`/api/summary/print?${DEFAULT}`);
  expect(printLink()!.getAttribute("target")).toBe("_blank");
  expect(printLink()!.getAttribute("rel")).toBe("noopener");
});

test("another range is asked for and shown", async () => {
  const calls = showDoctor({ "GET /summary?from=2026-12-01&to=2026-12-15": withCheckIns(9, 15) });
  await screen.findByText("Check-ins on 52 of 90 days.");
  // Choosing dates changes nothing until Update.
  fireEvent.change(from(), { target: { value: "2026-12-01" } });
  expect(frame()!.getAttribute("src")).toBe(`/api/summary/print?${DEFAULT}`);
  expect(printLink()!.getAttribute("href")).toBe(`/api/summary/print?${DEFAULT}`);

  await choose("2026-12-01", "2026-12-15");

  expect(await screen.findByText("Check-ins on 9 of 15 days.")).toBeDefined();
  expect(frame()!.getAttribute("src")).toBe("/api/summary/print?from=2026-12-01&to=2026-12-15");
  expect(printLink()!.getAttribute("href")).toBe("/api/summary/print?from=2026-12-01&to=2026-12-15");
  expect(summaryCalls(calls).at(-1)!.path).toBe("/summary?from=2026-12-01&to=2026-12-15");
});

test.each([
  ["ends after today", "2026-12-01", "2026-12-23", NOT_AFTER_TODAY],
  ["starts after it ends", "2026-12-10", "2026-12-09", START_FIRST],
  ["is longer than 366 days", "2025-12-21", "2026-12-22", AT_MOST_A_YEAR],
  ["has no start", "", "2026-12-22", BOTH_DATES],
  ["has no end", "2026-12-01", "", BOTH_DATES],
])("a range that %s isn't asked for, and hides the last one", async (_, start, end, message) => {
  const calls = showDoctor();
  await screen.findByText("Check-ins on 52 of 90 days.");
  const asked = summaryCalls(calls).length;

  await choose(start, end);

  expect(screen.getByRole("alert")).toHaveProperty("textContent", message);
  expect(summaryCalls(calls).length).toBe(asked);
  expect(frame()).toBeNull();
  expect(printLink()).toBeNull();
  expect(screen.queryByText(/Check-ins on/)).toBeNull();
  expect(screen.queryByText("Loading…")).toBeNull();
});

test("a single day is a range", async () => {
  showDoctor({ "GET /summary?from=2026-12-22&to=2026-12-22": withCheckIns(1, 1) });
  await screen.findByText("Check-ins on 52 of 90 days.");

  await choose("2026-12-22", "2026-12-22");

  expect(await screen.findByText("Check-ins on 1 of 1 day.")).toBeDefined();
});

test("366 days, a leap year's worth, is allowed, and the problem clears", async () => {
  showDoctor({ "GET /summary?from=2025-12-22&to=2026-12-22": withCheckIns(200, 366) });
  await screen.findByText("Check-ins on 52 of 90 days.");
  await choose("2026-12-10", "2026-12-09");

  await choose("2025-12-22", "2026-12-22");

  expect(await screen.findByText("Check-ins on 200 of 366 days.")).toBeDefined();
  expect(screen.queryByRole("alert")).toBeNull();
});

test.each([
  [{ status: 422, body: { detail: "'to' is after today" } }, REFUSED],
  ["offline" as const, OFFLINE],
])("if the API can't make it, it says so in fixed words", async (answer, message) => {
  showDoctor({ "GET /summary?from=2026-12-01&to=2026-12-15": answer });
  await screen.findByText("Check-ins on 52 of 90 days.");

  await choose("2026-12-01", "2026-12-15");

  expect(await screen.findByRole("alert")).toHaveProperty("textContent", message);
  expect(frame()).toBeNull();
  expect(printLink()).toBeNull();
});

test("Update can't be pressed again while it's working", async () => {
  showDoctor();
  await screen.findByText("Check-ins on 52 of 90 days.");
  let answer: (response: Response) => void = () => {};
  vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((resolve) => { answer = resolve; })));

  await choose("2026-12-01", "2026-12-15");

  expect(screen.getByRole("button", { name: "Update" })).toHaveProperty("disabled", true);
  answer(new Response(JSON.stringify(withCheckIns(9, 15).body)));
  expect(await screen.findByText("Check-ins on 9 of 15 days.")).toBeDefined();
  expect(screen.getByRole("button", { name: "Update" })).toHaveProperty("disabled", false);
});

test("while the first one loads, it says so", async () => {
  vi.stubGlobal("fetch", vi.fn((url: string) =>
    url.startsWith("/api/summary")
      ? new Promise<Response>(() => {})
      : Promise.resolve(new Response(JSON.stringify(
        url === "/api/auth/me" ? USER : url === "/api/doctor-visits" ? { upcoming: [], past: [] } : [],
      ))),
  ));
  renderAt("/doctor");

  expect(await screen.findByText("Loading…", { selector: "#summary ~ p" })).toBeDefined();
});

// Stands in for the page in the frame having been laid out `height` tall.
// The test page loads nothing into frames, so it's given one with only that.
function pageIs(shown: HTMLIFrameElement, height: number) {
  const page = { documentElement: { getBoundingClientRect: () => DOMRect.fromRect({ width: 700, height }) } };
  Object.defineProperty(shown, "contentDocument", { value: page, configurable: true });
}

test("once the page loads, the frame is as tall as it, and follows it when the window changes", async () => {
  showDoctor();
  await screen.findByText("Check-ins on 52 of 90 days.");
  const shown = frame() as HTMLIFrameElement;

  pageIs(shown, 1834.4);
  fireEvent.load(shown);
  // All of it, so it has no scrollbar of its own.
  expect(shown.style.height).toBe("1835px");

  // A wider window wraps fewer lines: the page is shorter, and so is the frame.
  pageIs(shown, 1500);
  fireEvent(window, new Event("resize"));
  expect(shown.style.height).toBe("1500px");
});

test("a page that can't be measured leaves the frame as the stylesheet has it", async () => {
  showDoctor();
  await screen.findByText("Check-ins on 52 of 90 days.");
  const shown = frame() as HTMLIFrameElement;

  pageIs(shown, 0);
  fireEvent.load(shown);
  expect(shown.style.height).toBe("");
});

test("changing a question loads the page in the frame again, without asking for the numbers", async () => {
  const added = { id: "q1", text: "Is this worth testing?", insight_id: null, created_at: "2026-12-21T20:00:00Z", done_at: null };
  const calls = showDoctor({ "POST /doctor-questions": { status: 201, body: added } });
  await screen.findByText("Check-ins on 52 of 90 days.");
  const before = frame();
  const asked = summaryCalls(calls).length;

  await userEvent.type(screen.getByLabelText("Add a question"), added.text);
  await userEvent.click(screen.getByRole("button", { name: "Add" }));

  await screen.findByText(added.text);
  await waitFor(() => expect(frame()).not.toBe(before));
  expect(frame()!.getAttribute("src")).toBe(`/api/summary/print?${DEFAULT}`);
  expect(summaryCalls(calls).length).toBe(asked);
});

const visits = (past: string[], upcoming: string[] = []) => ({
  "GET /doctor-visits": {
    status: 200,
    body: {
      upcoming: upcoming.map((visit_date, n) => ({ id: `u${n}`, visit_date, notes: null })),
      past: past.map((visit_date, n) => ({ id: `p${n}`, visit_date, notes: "Private jottings" })),
    },
  },
});
const sinceButton = () => screen.queryByRole("button", { name: /^Since my last visit/ });

test.each([
  ["no visits", visits([])],
  ["only visits to come, today's included", visits([], ["2026-12-22", "2027-01-08"])],
])("with %s, there's no 'since my last visit'", async (_, answers) => {
  showDoctor(answers);
  await screen.findByText("Check-ins on 52 of 90 days.");
  await screen.findByRole("region", { name: "Visits" });

  expect(sinceButton()).toBeNull();
});

test("'since my last visit' runs from the last visit had, its own day included, up to today", async () => {
  const calls = showDoctor({
    ...visits(["2026-10-14", "2026-07-01"], ["2026-12-22"]),
    "GET /summary?from=2026-10-14&to=2026-12-22": withCheckIns(40, 70),
  });
  await screen.findByText("Check-ins on 52 of 90 days.");
  // An end chosen but not used yet: the button still ends today.
  fireEvent.change(to(), { target: { value: "2026-12-01" } });

  await userEvent.click(await screen.findByRole("button", { name: "Since my last visit (Wed 14 Oct 2026)" }));

  expect(await screen.findByText("Check-ins on 40 of 70 days.")).toBeDefined();
  expect(from()).toHaveProperty("value", "2026-10-14");
  expect(to()).toHaveProperty("value", "2026-12-22");
  expect(frame()!.getAttribute("src")).toBe("/api/summary/print?from=2026-10-14&to=2026-12-22");
  expect(summaryCalls(calls).at(-1)!.path).toBe("/summary?from=2026-10-14&to=2026-12-22");
  expect(screen.queryByText(SINCE_A_YEAR_AGO)).toBeNull();
});

test.each([
  ["exactly a year ago, it starts on the visit", "2025-12-22", "2025-12-22", false],
  ["more than a year ago, it starts a year back and says so", "2025-12-21", "2025-12-22", true],
  ["long before, it starts a year back too", "2024-03-05", "2025-12-22", true],
])("with the last visit %s", async (_, visit, start, capped) => {
  const calls = showDoctor({
    ...visits([visit]),
    [`GET /summary?from=${start}&to=2026-12-22`]: withCheckIns(100, 366),
  });
  await screen.findByText("Check-ins on 52 of 90 days.");

  await userEvent.click(await screen.findByRole("button", { name: /^Since my last visit/ }));

  expect(await screen.findByText("Check-ins on 100 of 366 days.")).toBeDefined();
  expect(from()).toHaveProperty("value", start);
  expect(summaryCalls(calls).at(-1)!.path).toBe(`/summary?from=${start}&to=2026-12-22`);
  expect(screen.queryByText(SINCE_A_YEAR_AGO) !== null).toBe(capped);
});

test("choosing other dates afterwards takes away the 'a year back' note", async () => {
  showDoctor({ ...visits(["2024-03-05"]), "GET /summary?from=2025-12-22&to=2026-12-22": withCheckIns(100, 366) });
  await userEvent.click(await screen.findByRole("button", { name: /^Since my last visit/ }));
  await screen.findByText(SINCE_A_YEAR_AGO);

  await choose("2026-09-24", "2026-12-22");

  expect(await screen.findByText("Check-ins on 52 of 90 days.")).toBeDefined();
  expect(screen.queryByText(SINCE_A_YEAR_AGO)).toBeNull();
});

test("the button follows the visits: deleting the last one had takes it away", async () => {
  showDoctor(visits(["2026-10-14"]));
  const button = await screen.findByRole("button", { name: "Since my last visit (Wed 14 Oct 2026)" });
  expect(button).toBeDefined();
  fakeApi({ ...base(), "DELETE /doctor-visits/p0": { status: 204 } });

  const visit = screen.getByText("Wed 14 Oct 2026").closest("li")!;
  await userEvent.click(within(visit).getByRole("button", { name: "Delete" }));
  await userEvent.click(within(visit).getByRole("button", { name: "Delete" }));

  await waitFor(() => expect(sinceButton()).toBeNull());
});
