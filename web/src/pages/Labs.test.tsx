import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { LabReport } from "../api/labs";
import { OFFLINE } from "../errors";
import { fakeApi, renderAt } from "../test/helpers";
import {
  AFTER_TODAY,
  NO_DATE,
  NO_RESULTS,
  needsName,
  needsValue,
  rangeBackwards,
  rangeNotNumber,
} from "./LabReportForm";
import { MAX_RESULTS } from "../api/labs";
import { ABOUT, BY_TEST_ABOUT, CANT_SAVE, NONE_YET } from "./Labs";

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
const CATALOG = {
  core: [], meal_tags: [],
  core_markers: [{ key: "ferritin", label: "Ferritin" }],
  packs: [{ key: "thyroid", name: "Thyroid", symptoms: [],
            markers: [{ key: "tsh", label: "TSH" }, { key: "free_t4", label: "Free T4" }] }],
};
const RECENT: LabReport = {
  id: "r1", collected_on: "2026-12-03", lab_name: "Made-up Labs",
  results: [
    { marker: "TSH (Ultrasensitive)", marker_key: "tsh", value: "4.31", unit: "mIU/L", low: "0.40", high: "4.0", position: "above" },
    { marker: "Anti-TPO", marker_key: null, value: "<0.01", unit: null, low: null, high: "34", position: null },
    { marker: "Vitamin D", marker_key: null, value: "31", unit: "ng/mL", low: "30", high: null, position: "within" },
    { marker: "Homocysteine", marker_key: null, value: "12", unit: null, low: null, high: null, position: null },
  ],
};
const OLDER: LabReport = {
  id: "r2", collected_on: "2025-06-10", lab_name: null,
  results: [{ marker: "Ferritin", marker_key: "ferritin", value: "8", unit: "ng/mL", low: "15", high: "150", position: "below" }],
};
const SAVED_TSH = { marker: "TSH", marker_key: "tsh", value: "2.1", unit: "mIU/L", low: "0.4", high: "4.0", position: "within" };

type Answers = Parameters<typeof fakeApi>[0];
// Nothing waiting to be checked, and no test on two reports.
const NO_DRAFTS = {
  "GET /lab-reports/drafts": { status: 200, body: [] },
  "GET /lab-reports/by-test": { status: 200, body: [] },
};
function showLabs(answers: Answers = {}) {
  const calls = fakeApi({
    "GET /auth/me": { status: 200, body: USER },
    "GET /catalog": { status: 200, body: CATALOG },
    "GET /lab-reports": { status: 200, body: [RECENT, OLDER] },
    ...NO_DRAFTS,
    ...answers,
  });
  renderAt("/labs");
  return calls;
}
const report = (name: string) => within(screen.getByRole("article", { name }));
const form = (name: string) => within(screen.getByRole("form", { name }));
const result = (f: ReturnType<typeof form>, n: number) => within(f.getByRole("group", { name: `Result ${n}` }));
const alertText = () => screen.getByRole("alert").textContent;

test("each report is listed, newest first as the API orders them, with the year", async () => {
  showLabs();

  const articles = await screen.findAllByRole("article");
  expect(screen.getByRole("heading", { level: 1, name: "Labs" })).toBeDefined();
  expect(screen.getByText(ABOUT)).toBeDefined();
  expect(articles.map((a) => a.querySelector("h2")!.textContent)).toEqual([
    "Thu 3 Dec 2026, Made-up Labs", "Tue 10 Jun 2025",
  ]);
  const menu = within(screen.getByRole("navigation", { name: "Main" }));
  expect(menu.getAllByRole("link").map((link) => link.textContent)).toEqual([
    "Today", "Trends", "Patterns", "Labs", "Periods", "Medicines", "For my doctor", "Settings",
  ]);
  expect(menu.getByRole("link", { name: "Labs" }).getAttribute("href")).toBe("/labs");
});

test("each result shows its value, its report's range and where it sits, in words", async () => {
  showLabs();
  await screen.findByRole("article", { name: "Thu 3 Dec 2026, Made-up Labs" });

  const rows = report("Thu 3 Dec 2026, Made-up Labs").getAllByRole("row")
    .map((row) => [...row.children].map((cell) => cell.textContent));
  expect(rows).toEqual([
    ["Test", "Result", "Range on this report", "Compared with that range"],
    ["TSH (Ultrasensitive)", "4.31 mIU/L", "0.40 to 4.0 mIU/L", "above"],
    ["Anti-TPO", "<0.01", "up to 34", "not compared"],
    ["Vitamin D", "31 ng/mL", "from 30 ng/mL", "within"],
    ["Homocysteine", "12", "none printed", "not compared"],
  ]);
  expect(report("Tue 10 Jun 2025").getAllByRole("row")[1]!.lastElementChild!.textContent).toBe("below");
});

test("with no reports it says so", async () => {
  showLabs({ "GET /lab-reports": { status: 200, body: [] } });

  expect(await screen.findByText(NONE_YET)).toBeDefined();
  expect(screen.queryByRole("article")).toBeNull();
});

test("a page that can't load says why and can try again", async () => {
  showLabs({ "GET /lab-reports": "offline" });

  expect(await screen.findByText(OFFLINE)).toBeDefined();
  fakeApi({ "GET /lab-reports": { status: 200, body: [] }, "GET /catalog": { status: 200, body: CATALOG }, ...NO_DRAFTS });
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));

  expect(await screen.findByText(NONE_YET)).toBeDefined();
  expect(screen.queryByText(OFFLINE)).toBeNull();
});

test("a report is added, a listed test filling in its name, and the list is loaded again", async () => {
  const calls = showLabs({ "GET /lab-reports": { status: 200, body: [] } });
  await userEvent.click(await screen.findByRole("button", { name: "Add a lab report" }));
  const adding = form("Add a lab report");

  fireEvent.change(adding.getByLabelText("Day the sample was taken"), { target: { value: "2026-12-20" } });
  await userEvent.type(adding.getByLabelText("Lab (optional)"), "Made-up Labs");
  const first = result(adding, 1);
  await userEvent.selectOptions(first.getByLabelText("Test"), "TSH");
  expect(first.getByLabelText("Name on the report")).toHaveProperty("value", "TSH");
  await userEvent.type(first.getByLabelText("Value"), "2.1");
  await userEvent.type(first.getByLabelText("Unit (optional)"), "mIU/L");
  await userEvent.type(first.getByLabelText("Range from"), "0.4");
  await userEvent.type(first.getByLabelText("Range to"), "4.0");
  await userEvent.click(adding.getByRole("button", { name: "Add another result" }));
  const second = result(adding, 2);
  await userEvent.type(second.getByLabelText("Name on the report"), "  Homocysteine ");
  await userEvent.type(second.getByLabelText("Value"), " 12 ");
  // An extra row left empty is skipped.
  await userEvent.click(adding.getByRole("button", { name: "Add another result" }));

  const saved = { id: "r3", collected_on: "2026-12-20", lab_name: "Made-up Labs", results: [SAVED_TSH] };
  const after = fakeApi({
    "POST /lab-reports": { status: 201, body: saved },
    "GET /lab-reports": { status: 200, body: [saved] },
    "GET /catalog": { status: 200, body: CATALOG },
    ...NO_DRAFTS,
  });
  await userEvent.click(adding.getByRole("button", { name: "Save" }));

  expect(await screen.findByRole("article", { name: "Sun 20 Dec 2026, Made-up Labs" })).toBeDefined();
  expect(screen.queryByRole("form")).toBeNull();
  expect(after.map((c) => `${c.method} ${c.path}`)).toEqual([
    "POST /lab-reports", "GET /lab-reports", "GET /lab-reports/drafts", "GET /lab-reports/by-test", "GET /catalog",
  ]);
  expect(after[0]!.body).toEqual({
    collected_on: "2026-12-20", lab_name: "Made-up Labs",
    results: [
      { marker: "TSH", marker_key: "tsh", value: "2.1", unit: "mIU/L", low: "0.4", high: "4.0" },
      { marker: "Homocysteine", marker_key: null, value: "12", unit: null, low: null, high: null },
    ],
  });
  expect(calls.filter((c) => c.method !== "GET")).toEqual([]);
});

// Opens the add form with a date and one result filled in, ready to change.
async function startAdding(answers: Answers = {}) {
  const calls = showLabs({ "GET /lab-reports": { status: 200, body: [] }, ...answers });
  await userEvent.click(await screen.findByRole("button", { name: "Add a lab report" }));
  const adding = form("Add a lab report");
  fireEvent.change(adding.getByLabelText("Day the sample was taken"), { target: { value: "2026-12-20" } });
  await userEvent.type(result(adding, 1).getByLabelText("Name on the report"), "TSH");
  await userEvent.type(result(adding, 1).getByLabelText("Value"), "2.1");
  return { calls, adding };
}

test.each([
  ["no date", async (f: ReturnType<typeof form>) => {
    fireEvent.change(f.getByLabelText("Day the sample was taken"), { target: { value: "" } });
  }, NO_DATE],
  ["a date after the person's today", async (f: ReturnType<typeof form>) => {
    fireEvent.change(f.getByLabelText("Day the sample was taken"), { target: { value: "2026-12-23" } });
  }, AFTER_TODAY],
  ["no results", async (f: ReturnType<typeof form>) => {
    await userEvent.clear(result(f, 1).getByLabelText("Name on the report"));
    await userEvent.clear(result(f, 1).getByLabelText("Value"));
  }, NO_RESULTS],
  ["a result with no name", async (f: ReturnType<typeof form>) => {
    await userEvent.click(f.getByRole("button", { name: "Add another result" }));
    await userEvent.type(result(f, 2).getByLabelText("Value"), "8");
  }, needsName(2)],
  ["a listed test with its name cleared", async (f: ReturnType<typeof form>) => {
    await userEvent.click(f.getByRole("button", { name: "Add another result" }));
    await userEvent.selectOptions(result(f, 2).getByLabelText("Test"), "Free T4");
    await userEvent.clear(result(f, 2).getByLabelText("Name on the report"));
  }, needsName(2)],
  ["a result with no value", async (f: ReturnType<typeof form>) => {
    await userEvent.clear(result(f, 1).getByLabelText("Value"));
  }, needsValue(1)],
  ["a range end that isn't a plain number", async (f: ReturnType<typeof form>) => {
    await userEvent.type(result(f, 1).getByLabelText("Range to"), "<4.0");
  }, rangeNotNumber(1)],
  ["a range the wrong way round", async (f: ReturnType<typeof form>) => {
    await userEvent.type(result(f, 1).getByLabelText("Range from"), "10");
    await userEvent.type(result(f, 1).getByLabelText("Range to"), "9.5");
  }, rangeBackwards(1)],
])("a report with %s says so in words and sends nothing", async (_, spoil, message) => {
  const { calls, adding } = await startAdding();
  await spoil(adding);

  await userEvent.click(adding.getByRole("button", { name: "Save" }));

  expect(alertText()).toBe(message);
  expect(calls.filter((c) => c.method !== "GET")).toEqual([]);
});

test("the day the person is on counts as today, and a range can end at the same number", async () => {
  const { calls, adding } = await startAdding({ "POST /lab-reports": { status: 201, body: RECENT } });
  fireEvent.change(adding.getByLabelText("Day the sample was taken"), { target: { value: "2026-12-22" } });
  await userEvent.type(result(adding, 1).getByLabelText("Range from"), "4");
  await userEvent.type(result(adding, 1).getByLabelText("Range to"), "4.0");

  await userEvent.click(adding.getByRole("button", { name: "Save" }));

  await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
  // No lab name was typed, so none is sent.
  expect(calls.find((c) => c.method === "POST")!.body).toMatchObject({ collected_on: "2026-12-22", lab_name: null });
});

test("a report the API refuses says so and keeps what was typed", async () => {
  const { adding } = await startAdding({ "POST /lab-reports": { status: 422 } });

  await userEvent.click(adding.getByRole("button", { name: "Save" }));

  expect(await screen.findByText(CANT_SAVE)).toBeDefined();
  expect(result(adding, 1).getByLabelText("Value")).toHaveProperty("value", "2.1");
});

test("a save that can't reach Nudge says so", async () => {
  const { adding } = await startAdding({ "POST /lab-reports": "offline" });

  await userEvent.click(adding.getByRole("button", { name: "Save" }));

  expect(await screen.findByText(OFFLINE)).toBeDefined();
  expect(screen.getByRole("form", { name: "Add a lab report" })).toBeDefined();
});

test("going back to a test not in the list clears a name that came from the list, not one typed", async () => {
  showLabs();
  await userEvent.click(await screen.findByRole("button", { name: "Add a lab report" }));
  const first = result(form("Add a lab report"), 1);
  const name = () => first.getByLabelText("Name on the report");

  await userEvent.selectOptions(first.getByLabelText("Test"), "Free T4");
  await userEvent.selectOptions(first.getByLabelText("Test"), "Not in the list");
  expect(name()).toHaveProperty("value", "");

  await userEvent.selectOptions(first.getByLabelText("Test"), "TSH");
  await userEvent.clear(name());
  await userEvent.type(name(), "TSH (3rd generation)");
  await userEvent.selectOptions(first.getByLabelText("Test"), "Not in the list");
  expect(name()).toHaveProperty("value", "TSH (3rd generation)");
});

test("the tests are offered by group, general first", async () => {
  showLabs();
  await userEvent.click(await screen.findByRole("button", { name: "Add a lab report" }));

  const picker = result(form("Add a lab report"), 1).getByLabelText("Test");
  expect([...picker.querySelectorAll("optgroup")].map((g) => [g.label, [...g.children].map((o) => o.textContent)]))
    .toEqual([["General", ["Ferritin"]], ["Thyroid", ["TSH", "Free T4"]]]);
  expect(picker).toHaveProperty("value", "");
});

test("a report is edited in place, starting from what it holds, and a result can be removed", async () => {
  showLabs();
  await userEvent.click(within(await screen.findByRole("article", { name: "Thu 3 Dec 2026, Made-up Labs" }))
    .getByRole("button", { name: "Edit" }));
  const editing = form("Edit this report");

  expect(editing.getByLabelText("Day the sample was taken")).toHaveProperty("value", "2026-12-03");
  expect(editing.getByLabelText("Lab (optional)")).toHaveProperty("value", "Made-up Labs");
  const first = result(editing, 1);
  expect(first.getByLabelText("Test")).toHaveProperty("value", "tsh");
  expect(["Name on the report", "Value", "Unit (optional)", "Range from", "Range to"]
    .map((label) => (first.getByLabelText(label) as HTMLInputElement).value))
    .toEqual(["TSH (Ultrasensitive)", "4.31", "mIU/L", "0.40", "4.0"]);
  // The other report stays as it was.
  expect(screen.getByRole("article", { name: "Tue 10 Jun 2025" })).toBeDefined();

  await userEvent.clear(first.getByLabelText("Value"));
  await userEvent.type(first.getByLabelText("Value"), "3.9");
  for (const n of [4, 3, 2]) {
    await userEvent.click(editing.getByRole("button", { name: `Remove result ${n}` }));
  }
  expect(editing.queryByRole("button", { name: "Remove result 1" })).toBeNull();
  const edited = { ...RECENT, results: [{ ...RECENT.results[0]!, value: "3.9", position: "within" as const }] };
  const after = fakeApi({
    "PUT /lab-reports/r1": { status: 200, body: edited },
    "GET /lab-reports": { status: 200, body: [edited, OLDER] },
    "GET /catalog": { status: 200, body: CATALOG },
    ...NO_DRAFTS,
  });
  await userEvent.click(editing.getByRole("button", { name: "Save" }));

  await waitFor(() => expect(screen.queryByRole("form")).toBeNull());
  expect(after[0]!.body).toEqual({
    collected_on: "2026-12-03", lab_name: "Made-up Labs",
    results: [{ marker: "TSH (Ultrasensitive)", marker_key: "tsh", value: "3.9", unit: "mIU/L", low: "0.40", high: "4.0" }],
  });
  expect(report("Thu 3 Dec 2026, Made-up Labs").getAllByRole("row")).toHaveLength(2);
});

test("cancelling an edit changes nothing", async () => {
  const calls = showLabs();
  await userEvent.click(within(await screen.findByRole("article", { name: "Tue 10 Jun 2025" }))
    .getByRole("button", { name: "Edit" }));

  await userEvent.click(form("Edit this report").getByRole("button", { name: "Cancel" }));

  expect(screen.queryByRole("form")).toBeNull();
  expect(screen.getAllByRole("article")).toHaveLength(2);
  expect(calls.filter((c) => c.method !== "GET")).toEqual([]);
});

test("a report that's gone when it's saved means the page is out of date, so it loads again", async () => {
  showLabs();
  await userEvent.click(within(await screen.findByRole("article", { name: "Tue 10 Jun 2025" }))
    .getByRole("button", { name: "Edit" }));
  const after = fakeApi({
    "PUT /lab-reports/r2": { status: 404 },
    "GET /lab-reports": { status: 200, body: [RECENT] },
    "GET /catalog": { status: 200, body: CATALOG },
    ...NO_DRAFTS,
  });

  await userEvent.click(form("Edit this report").getByRole("button", { name: "Save" }));

  await waitFor(() => expect(screen.queryByRole("article", { name: "Tue 10 Jun 2025" })).toBeNull());
  expect(screen.queryByRole("form")).toBeNull();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(after.map((c) => c.method)).toEqual(["PUT", "GET", "GET", "GET", "GET"]);
});

test("deleting asks first, and Keep keeps the report", async () => {
  const calls = showLabs();
  const older = report.bind(null, "Tue 10 Jun 2025");
  await screen.findByRole("article", { name: "Tue 10 Jun 2025" });

  await userEvent.click(older().getByRole("button", { name: "Delete" }));
  expect(older().getByText("Delete the report from Tue 10 Jun 2025 and its 1 result?")).toBeDefined();
  await userEvent.click(older().getByRole("button", { name: "Keep" }));

  expect(older().queryByText(/Delete the report/)).toBeNull();
  expect(calls.filter((c) => c.method !== "GET")).toEqual([]);
});

test("a report is deleted with its results, then the lists load again", async () => {
  showLabs();
  const recent = () => report("Thu 3 Dec 2026, Made-up Labs");
  await screen.findByRole("article", { name: "Thu 3 Dec 2026, Made-up Labs" });

  await userEvent.click(recent().getByRole("button", { name: "Delete" }));
  expect(recent().getByText("Delete the report from Thu 3 Dec 2026 and its 4 results?")).toBeDefined();
  const after = fakeApi({
    "DELETE /lab-reports/r1": { status: 204 },
    "GET /lab-reports": { status: 200, body: [OLDER] },
    "GET /catalog": { status: 200, body: CATALOG },
    ...NO_DRAFTS,
  });
  await userEvent.click(recent().getByRole("button", { name: "Delete" }));

  await waitFor(() => expect(screen.queryByRole("article", { name: "Thu 3 Dec 2026, Made-up Labs" })).toBeNull());
  expect(screen.getAllByRole("article")).toHaveLength(1);
  // A deleted report can take a test's history with it, so that's asked for again too.
  expect(after.map((c) => `${c.method} ${c.path}`)).toEqual([
    "DELETE /lab-reports/r1", "GET /lab-reports", "GET /lab-reports/drafts", "GET /lab-reports/by-test", "GET /catalog",
  ]);
});

test("a delete that can't reach Nudge says so on that report", async () => {
  showLabs({ "DELETE /lab-reports/r2": "offline" });
  const older = () => report("Tue 10 Jun 2025");
  await screen.findByRole("article", { name: "Tue 10 Jun 2025" });

  await userEvent.click(older().getByRole("button", { name: "Delete" }));
  await userEvent.click(older().getByRole("button", { name: "Delete" }));

  expect(await older().findByText(OFFLINE)).toBeDefined();
  expect(screen.getAllByRole("article")).toHaveLength(2);
});

test("a test that's no longer listed shows as not in the list, its name kept", async () => {
  const old = { ...OLDER, results: [{ ...OLDER.results[0]!, marker: "Made-up old test", marker_key: "made_up_old" }] };
  const calls = showLabs({ "GET /lab-reports": { status: 200, body: [old] }, "PUT /lab-reports/r2": { status: 200, body: old } });
  await userEvent.click(within(await screen.findByRole("article")).getByRole("button", { name: "Edit" }));
  const first = result(form("Edit this report"), 1);

  expect(first.getByLabelText("Test")).toHaveProperty("value", "");
  expect(first.getByLabelText("Name on the report")).toHaveProperty("value", "Made-up old test");
  await userEvent.click(form("Edit this report").getByRole("button", { name: "Save" }));

  await waitFor(() => expect(calls.some((c) => c.method === "PUT")).toBe(true));
  expect(calls.find((c) => c.method === "PUT")!.body).toMatchObject({
    lab_name: null, results: [{ marker: "Made-up old test", marker_key: null }],
  });
});

test("a report can hold as many results as the API takes, and no more", async () => {
  const full = { ...OLDER, results: Array.from({ length: MAX_RESULTS }, () => OLDER.results[0]!) };
  showLabs({ "GET /lab-reports": { status: 200, body: [full] } });
  await userEvent.click(within(await screen.findByRole("article")).getByRole("button", { name: "Edit" }));
  const editing = form("Edit this report");

  expect(editing.getAllByRole("group", { name: /^Result \d+$/ })).toHaveLength(MAX_RESULTS);
  expect(editing.queryByRole("button", { name: "Add another result" })).toBeNull();
  await userEvent.click(editing.getByRole("button", { name: "Remove result 1" }));
  expect(editing.getByRole("button", { name: "Add another result" })).toBeDefined();
});

test("a report that's already gone when it's deleted means the page is out of date, so it loads again", async () => {
  showLabs();
  const older = () => report("Tue 10 Jun 2025");
  await screen.findByRole("article", { name: "Tue 10 Jun 2025" });
  await userEvent.click(older().getByRole("button", { name: "Delete" }));
  const after = fakeApi({
    "DELETE /lab-reports/r2": { status: 404 },
    "GET /lab-reports": { status: 200, body: [OLDER] },
    "GET /catalog": { status: 200, body: CATALOG },
    ...NO_DRAFTS,
  });

  await userEvent.click(older().getByRole("button", { name: "Delete" }));

  await waitFor(() => expect(after.map((c) => c.method)).toEqual(["DELETE", "GET", "GET", "GET", "GET"]));
  expect(screen.queryByRole("alert")).toBeNull();
});

test("one thing at a time: opening a form clears the last problem and any delete question", async () => {
  showLabs({ "PUT /lab-reports/r1": { status: 422 }, "DELETE /lab-reports/r2": "offline" });
  const recent = () => report("Thu 3 Dec 2026, Made-up Labs");
  const older = () => report("Tue 10 Jun 2025");
  await screen.findByRole("article", { name: "Tue 10 Jun 2025" });

  // A delete that failed, then an edit opened on the other report.
  await userEvent.click(older().getByRole("button", { name: "Delete" }));
  await userEvent.click(older().getByRole("button", { name: "Delete" }));
  expect(await older().findByText(OFFLINE)).toBeDefined();
  await userEvent.click(recent().getByRole("button", { name: "Edit" }));
  expect(older().queryByText(OFFLINE)).toBeNull();
  expect(older().queryByText(/Delete the report/)).toBeNull();

  // A save that was refused, then the form closed and opened again.
  await userEvent.click(form("Edit this report").getByRole("button", { name: "Save" }));
  expect(await screen.findByText(CANT_SAVE)).toBeDefined();
  await userEvent.click(form("Edit this report").getByRole("button", { name: "Cancel" }));
  await userEvent.click(recent().getByRole("button", { name: "Edit" }));
  expect(screen.queryByText(CANT_SAVE)).toBeNull();

  // Asking to delete closes the form.
  await userEvent.click(older().getByRole("button", { name: "Delete" }));
  expect(screen.queryByRole("form")).toBeNull();
});

// ---------------------------------------------------------------- each test over time

const TSH_ACROSS = {
  marker_key: "tsh", label: "TSH",
  results: [
    { report_id: "r2", collected_on: "2025-06-10", marker: "TSH", value: "6.2", unit: "mIU/L",
      low: "0.4", high: "4.0", position: "above" },
    { report_id: "r1", collected_on: "2026-12-03", marker: "TSH (Ultrasensitive)", value: "<0.01", unit: null,
      low: "0.5", high: null, position: null },
  ],
};
const FERRITIN_ACROSS = {
  marker_key: "ferritin", label: "Ferritin",
  results: [
    { report_id: "r2", collected_on: "2025-06-10", marker: "Ferritin", value: "8", unit: "ng/mL",
      low: "15", high: "150", position: "below" },
    { report_id: "r1", collected_on: "2026-12-03", marker: "Ferritin", value: "40", unit: "ng/mL",
      low: "15", high: "150", position: "within" },
  ],
};
const across = (body: unknown) => ({ "GET /lab-reports/by-test": { status: 200, body } });
const testOverTime = (name: string) => within(screen.getByRole("region", { name }));

test("each test on two or more reports is shown across them, in the API's order, each against its own range", async () => {
  showLabs(across([TSH_ACROSS, FERRITIN_ACROSS]));

  const section = within(await screen.findByRole("region", { name: "Each test over time" }));
  expect(section.getByText(BY_TEST_ABOUT)).toBeDefined();
  expect(section.getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual(["TSH", "Ferritin"]);
  const rows = testOverTime("TSH").getAllByRole("row").map((row) => [...row.children].map((cell) => cell.textContent));
  expect(rows).toEqual([
    ["Day taken", "Name on the report", "Result", "Range on that report", "Compared with that range"],
    ["Tue 10 Jun 2025", "TSH", "6.2 mIU/L", "0.4 to 4.0 mIU/L", "above"],
    ["Thu 3 Dec 2026", "TSH (Ultrasensitive)", "<0.01", "from 0.5", "not compared"],
  ]);
  expect(testOverTime("Ferritin").getAllByRole("row").map((row) => row.lastElementChild!.textContent))
    .toEqual(["Compared with that range", "below", "within"]);
});

test("with no test on two reports, there's no Each test over time", async () => {
  showLabs();
  await screen.findByRole("article", { name: "Thu 3 Dec 2026, Made-up Labs" });

  expect(screen.queryByRole("region", { name: "Each test over time" })).toBeNull();
});

test("a deleted report takes a test's history with it when the API says so", async () => {
  showLabs(across([TSH_ACROSS]));
  const older = () => report("Tue 10 Jun 2025");
  await screen.findByRole("region", { name: "TSH" });
  await userEvent.click(older().getByRole("button", { name: "Delete" }));
  fakeApi({
    "DELETE /lab-reports/r2": { status: 204 },
    "GET /lab-reports": { status: 200, body: [RECENT] },
    "GET /catalog": { status: 200, body: CATALOG },
    ...NO_DRAFTS,
  });

  await userEvent.click(older().getByRole("button", { name: "Delete" }));

  await waitFor(() => expect(screen.queryByRole("region", { name: "Each test over time" })).toBeNull());
});

test("a page whose tests across reports can't load says why", async () => {
  showLabs({ "GET /lab-reports/by-test": "offline" });

  expect(await screen.findByText(OFFLINE)).toBeDefined();
  expect(screen.queryByRole("article")).toBeNull();
});
