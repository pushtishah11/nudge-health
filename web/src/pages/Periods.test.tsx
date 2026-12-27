import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { Period } from "../api/periods";
import { OFFLINE } from "../errors";
import { fakeApi, renderAt } from "../test/helpers";
import {
  ABOUT,
  AFTER_TODAY,
  afterPreviousText,
  ENDS_BEFORE,
  lengthText,
  NO_START,
  NONE_YET,
  OVERLAPS,
} from "./Periods";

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
const GOING: Period = { id: "p3", start_date: "2026-12-20", end_date: null, days: 3, days_after_previous: 34 };
const ENDED: Period = { id: "p2", start_date: "2026-11-16", end_date: "2026-11-20", days: 5, days_after_previous: 31 };
const ONE_DAY: Period = { id: "p1", start_date: "2026-10-16", end_date: "2026-10-16", days: 1, days_after_previous: null };

type Answers = Parameters<typeof fakeApi>[0];
async function showPeriods(answers: Answers = {}) {
  const calls = fakeApi({
    "GET /auth/me": { status: 200, body: USER },
    "GET /periods": { status: 200, body: [GOING, ENDED, ONE_DAY] },
    ...answers,
  });
  renderAt("/periods");
  // The list has arrived once its button shows.
  await screen.findByRole("button", { name: "Record a period" });
  return calls;
}
const period = (name: string) => within(screen.getByRole("article", { name }));
const form = (name: string) => within(screen.getByRole("form", { name }));
const sent = (calls: ReturnType<typeof fakeApi>) => calls.filter((c) => c.method !== "GET");
const reloaded = (periods: Period[]) => ({
  "GET /auth/me": { status: 200, body: USER },
  "GET /periods": { status: 200, body: periods },
});

test("periods are listed as the API orders them, each with its days, as facts", async () => {
  await showPeriods();

  const articles = await screen.findAllByRole("article");
  expect(screen.getByRole("heading", { level: 1, name: "Periods" })).toBeDefined();
  expect(screen.getByText(ABOUT)).toBeDefined();
  expect(articles.map((a) => [...a.querySelectorAll("h2, p")].map((e) => e.textContent))).toEqual([
    ["Started Sun 20 Dec 2026", "Still going: 3 days so far", "Started 34 days after the one recorded before it."],
    ["Started Mon 16 Nov 2026", "5 days, to Fri 20 Nov 2026", "Started 31 days after the one recorded before it."],
    // The first one recorded has nothing before it to count from.
    ["Started Fri 16 Oct 2026", "1 day"],
  ]);
  expect(lengthText(ONE_DAY)).toBe("1 day");
  expect(afterPreviousText(1)).toBe("Started 1 day after the one recorded before it.");
  const menu = within(screen.getByRole("navigation", { name: "Main" }));
  expect(menu.getByRole("link", { name: "Periods" }).getAttribute("href")).toBe("/periods");
});

test("with none recorded, it says so", async () => {
  await showPeriods({ "GET /periods": { status: 200, body: [] } });

  expect(screen.getByText(NONE_YET)).toBeDefined();
  expect(screen.queryByRole("article")).toBeNull();
});

test("a page that can't load says why and can try again", async () => {
  fakeApi({ "GET /auth/me": { status: 200, body: USER }, "GET /periods": "offline" });
  renderAt("/periods");

  expect(await screen.findByText(OFFLINE)).toBeDefined();
  fakeApi(reloaded([]));
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));

  expect(await screen.findByText(NONE_YET)).toBeDefined();
  expect(screen.queryByText(OFFLINE)).toBeNull();
});

test("a period still going is recorded with no last day, then the list loads again", async () => {
  await showPeriods({ "GET /periods": { status: 200, body: [ENDED] } });
  await userEvent.click(screen.getByRole("button", { name: "Record a period" }));
  const adding = form("Record a period");
  // Today is the person's own: the 22nd in Kolkata.
  expect(adding.getByLabelText("First day").getAttribute("max")).toBe("2026-12-22");
  fireEvent.change(adding.getByLabelText("First day"), { target: { value: "2026-12-20" } });
  const after = fakeApi({ ...reloaded([GOING, ENDED]), "POST /periods": { status: 201, body: GOING } });

  await userEvent.click(adding.getByRole("button", { name: "Save" }));

  expect(await screen.findByRole("article", { name: "Started Sun 20 Dec 2026" })).toBeDefined();
  expect(screen.queryByRole("form")).toBeNull();
  expect(after.map((c) => `${c.method} ${c.path}`)).toEqual(["POST /periods", "GET /periods"]);
  expect(after[0]!.body).toEqual({ start_date: "2026-12-20", end_date: null });
});

test("a period that has ended is recorded with its last day", async () => {
  const calls = await showPeriods({ "POST /periods": { status: 201, body: ENDED } });
  await userEvent.click(screen.getByRole("button", { name: "Record a period" }));
  const adding = form("Record a period");
  fireEvent.change(adding.getByLabelText("First day"), { target: { value: "2026-11-16" } });
  fireEvent.change(adding.getByLabelText("Last day (leave empty if it's still going)"), {
    target: { value: "2026-11-20" },
  });

  await userEvent.click(adding.getByRole("button", { name: "Save" }));

  await waitFor(() => expect(sent(calls)).toEqual([
    { method: "POST", path: "/periods", body: { start_date: "2026-11-16", end_date: "2026-11-20" } },
  ]));
});

test.each([
  ["", "", NO_START],
  ["2026-12-23", "", AFTER_TODAY],
  ["2026-12-20", "2026-12-23", AFTER_TODAY],
  ["2026-12-20", "2026-12-19", ENDS_BEFORE],
])("a period from %j to %j is refused in the page's own words before sending", async (first, last, text) => {
  const calls = await showPeriods();
  await userEvent.click(screen.getByRole("button", { name: "Record a period" }));
  const adding = form("Record a period");
  fireEvent.change(adding.getByLabelText("First day"), { target: { value: first } });
  fireEvent.change(adding.getByLabelText("Last day (leave empty if it's still going)"), { target: { value: last } });

  await userEvent.click(adding.getByRole("button", { name: "Save" }));

  expect(adding.getByRole("alert").textContent).toBe(text);
  expect(sent(calls)).toEqual([]);
});

test("today itself is allowed, as both the first and the last day", async () => {
  const calls = await showPeriods({ "POST /periods": { status: 201, body: GOING } });
  await userEvent.click(screen.getByRole("button", { name: "Record a period" }));
  const adding = form("Record a period");
  fireEvent.change(adding.getByLabelText("First day"), { target: { value: "2026-12-22" } });
  fireEvent.change(adding.getByLabelText("Last day (leave empty if it's still going)"), { target: { value: "2026-12-22" } });

  await userEvent.click(adding.getByRole("button", { name: "Save" }));

  await waitFor(() => expect(sent(calls)).toHaveLength(1));
});

test.each([
  [{ status: 422 }, OVERLAPS],
  ["offline" as const, OFFLINE],
])("a period the API won't save says why and keeps the form", async (answer, text) => {
  await showPeriods({ "POST /periods": answer });
  await userEvent.click(screen.getByRole("button", { name: "Record a period" }));
  const adding = form("Record a period");
  fireEvent.change(adding.getByLabelText("First day"), { target: { value: "2026-11-18" } });

  await userEvent.click(adding.getByRole("button", { name: "Save" }));

  expect((await adding.findByRole("alert")).textContent).toBe(text);
  expect(adding.getByLabelText("First day")).toHaveProperty("value", "2026-11-18");
});

test("a period still going can be ended today in one step", async () => {
  await showPeriods();
  expect(period("Started Mon 16 Nov 2026").queryByRole("button", { name: "It ended today" })).toBeNull();
  const ended = { ...GOING, end_date: "2026-12-22" };
  const after = fakeApi({ ...reloaded([ended, ENDED, ONE_DAY]), "PUT /periods/p3": { status: 200, body: ended } });

  await userEvent.click(period("Started Sun 20 Dec 2026").getByRole("button", { name: "It ended today" }));

  expect(await period("Started Sun 20 Dec 2026").findByText("3 days, to Tue 22 Dec 2026")).toBeDefined();
  expect(after[0]).toEqual({ method: "PUT", path: "/periods/p3", body: { start_date: "2026-12-20", end_date: "2026-12-22" } });
});

test("ending one that doesn't go through says so beside it", async () => {
  await showPeriods({ "PUT /periods/p3": "offline" });

  await userEvent.click(period("Started Sun 20 Dec 2026").getByRole("button", { name: "It ended today" }));

  expect(await period("Started Sun 20 Dec 2026").findByText(OFFLINE)).toBeDefined();
});

test("a period is edited in place, starting from its dates, or the edit cancelled", async () => {
  const calls = await showPeriods({ "PUT /periods/p2": { status: 200, body: ENDED } });
  await userEvent.click(period("Started Mon 16 Nov 2026").getByRole("button", { name: "Edit" }));
  const editing = form("Edit this period");
  expect(editing.getByLabelText("First day")).toHaveProperty("value", "2026-11-16");
  expect(editing.getByLabelText("Last day (leave empty if it's still going)")).toHaveProperty("value", "2026-11-20");
  expect(screen.queryByRole("article", { name: "Started Mon 16 Nov 2026" })).toBeNull();

  await userEvent.click(editing.getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("form")).toBeNull();
  expect(sent(calls)).toEqual([]);

  await userEvent.click(period("Started Mon 16 Nov 2026").getByRole("button", { name: "Edit" }));
  fireEvent.change(form("Edit this period").getByLabelText("Last day (leave empty if it's still going)"), {
    target: { value: "2026-11-21" },
  });
  await userEvent.click(form("Edit this period").getByRole("button", { name: "Save" }));

  await waitFor(() => expect(sent(calls)).toEqual([
    { method: "PUT", path: "/periods/p2", body: { start_date: "2026-11-16", end_date: "2026-11-21" } },
  ]));
});

test("a period that's gone when it's saved means the page is out of date, so it loads again", async () => {
  await showPeriods();
  await userEvent.click(period("Started Mon 16 Nov 2026").getByRole("button", { name: "Edit" }));
  const after = fakeApi({ ...reloaded([GOING, ONE_DAY]), "PUT /periods/p2": { status: 404 } });

  await userEvent.click(form("Edit this period").getByRole("button", { name: "Save" }));

  await waitFor(() => expect(after.map((c) => c.method)).toEqual(["PUT", "GET"]));
  await waitFor(() => expect(screen.queryByRole("form")).toBeNull());
  expect(screen.queryByRole("alert")).toBeNull();
});

test("deleting asks first, and Keep keeps it", async () => {
  const calls = await showPeriods({ "DELETE /periods/p2": { status: 204 } });
  const ended = () => period("Started Mon 16 Nov 2026");

  await userEvent.click(ended().getByRole("button", { name: "Delete" }));
  expect(ended().getByText("Delete the period that started Mon 16 Nov 2026?")).toBeDefined();
  await userEvent.click(ended().getByRole("button", { name: "Keep" }));
  expect(ended().queryByText(/Delete the period/)).toBeNull();
  expect(sent(calls)).toEqual([]);

  await userEvent.click(ended().getByRole("button", { name: "Delete" }));
  await userEvent.click(ended().getByRole("button", { name: "Delete" }));

  await waitFor(() => expect(screen.queryByRole("article", { name: "Started Mon 16 Nov 2026" })).toBeNull());
  expect(sent(calls)).toEqual([{ method: "DELETE", path: "/periods/p2", body: undefined }]);
});

test("a period already gone when it's deleted means the page is out of date, so it loads again", async () => {
  await showPeriods();
  await userEvent.click(period("Started Mon 16 Nov 2026").getByRole("button", { name: "Delete" }));
  const after = fakeApi({ ...reloaded([GOING, ONE_DAY]), "DELETE /periods/p2": { status: 404 } });

  await userEvent.click(period("Started Mon 16 Nov 2026").getByRole("button", { name: "Delete" }));

  await waitFor(() => expect(screen.queryByRole("article", { name: "Started Mon 16 Nov 2026" })).toBeNull());
  expect(after.map((c) => c.method)).toEqual(["DELETE", "GET"]);
});

test("a delete that doesn't go through says so beside the period", async () => {
  await showPeriods({ "DELETE /periods/p2": "offline" });
  await userEvent.click(period("Started Mon 16 Nov 2026").getByRole("button", { name: "Delete" }));

  await userEvent.click(period("Started Mon 16 Nov 2026").getByRole("button", { name: "Delete" }));

  expect(await period("Started Mon 16 Nov 2026").findByText(OFFLINE)).toBeDefined();
});

test("nothing said about a period judges or predicts", async () => {
  await showPeriods();
  const said = screen.getAllByRole("article").map((a) => a.textContent).join(" ");
  expect(said).not.toMatch(/\b(late|early|regular|irregular|average|normal|expected|next|due)\b/i);
});
