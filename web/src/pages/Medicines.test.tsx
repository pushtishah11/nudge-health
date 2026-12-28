import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { Medication } from "../api/medications";
import { OFFLINE } from "../errors";
import { fakeApi, renderAt } from "../test/helpers";
import {
  ABOUT,
  AFTER_TODAY,
  CANT_SAVE,
  datesText,
  DELETE_ABOUT,
  NO_NAME,
  NONE_YET,
  STOPS_BEFORE,
} from "./Medicines";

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
const THYRONORM: Medication = { id: "m1", name: "Thyronorm", dose: "50 mcg", started_on: "2026-06-03", stopped_on: null };
const VITAMIN_D: Medication = { id: "m2", name: "Vitamin D", dose: null, started_on: null, stopped_on: null };
const METFORMIN: Medication = {
  id: "m3", name: "Metformin", dose: "500 mg", started_on: "2026-08-03", stopped_on: "2026-11-20",
};
const IRON: Medication = { id: "m4", name: "Iron", dose: null, started_on: null, stopped_on: "2026-10-02" };

type Answers = Parameters<typeof fakeApi>[0];
async function showMedicines(answers: Answers = {}) {
  const calls = fakeApi({
    "GET /auth/me": { status: 200, body: USER },
    "GET /medications": { status: 200, body: [THYRONORM, VITAMIN_D, METFORMIN, IRON] },
    ...answers,
  });
  renderAt("/medicines");
  // The list has arrived once its button shows.
  await screen.findByRole("button", { name: "Add a medicine or supplement" });
  return calls;
}
const medicine = (name: string) => within(screen.getByRole("article", { name }));
const form = (name: string) => within(screen.getByRole("form", { name }));
const section = (name: string) => within(screen.getByRole("region", { name }));
const sent = (calls: ReturnType<typeof fakeApi>) => calls.filter((c) => c.method !== "GET");
const reloaded = (medications: Medication[]) => ({
  "GET /auth/me": { status: 200, body: USER },
  "GET /medications": { status: 200, body: medications },
});
const said = (region: string) =>
  section(region).getAllByRole("article").map((a) => [...a.querySelectorAll("h3, p")].map((e) => e.textContent));

test("those taken now and those stopped are listed apart, as the API orders them, as typed", async () => {
  await showMedicines();

  expect(screen.getByRole("heading", { level: 1, name: "Medicines" })).toBeDefined();
  expect(screen.getByText(ABOUT)).toBeDefined();
  expect(said("Taking now")).toEqual([
    ["Thyronorm", "50 mcg", "Since Wed 3 Jun 2026"],
    // No dose given: none is shown, and nothing is guessed.
    ["Vitamin D", "Start day not recorded"],
  ]);
  expect(said("Stopped")).toEqual([
    ["Metformin", "500 mg", "Mon 3 Aug 2026 to Fri 20 Nov 2026"],
    ["Iron", "Stopped Fri 2 Oct 2026 (start day not recorded)"],
  ]);
  const menu = within(screen.getByRole("navigation", { name: "Main" }));
  expect(menu.getByRole("link", { name: "Medicines" }).getAttribute("href")).toBe("/medicines");
});

test("with none recorded, it says so, and has no empty sections", async () => {
  await showMedicines({ "GET /medications": { status: 200, body: [] } });

  expect(screen.getByText(NONE_YET)).toBeDefined();
  expect(screen.queryByRole("region")).toBeNull();
});

test("with none stopped, there's no Stopped section", async () => {
  await showMedicines({ "GET /medications": { status: 200, body: [THYRONORM] } });

  expect(screen.queryByRole("region", { name: "Stopped" })).toBeNull();
  expect(screen.queryByText(NONE_YET)).toBeNull();
});

test("a page that can't load says why and can try again", async () => {
  fakeApi({ "GET /auth/me": { status: 200, body: USER }, "GET /medications": "offline" });
  renderAt("/medicines");

  expect(await screen.findByText(OFFLINE)).toBeDefined();
  fakeApi(reloaded([]));
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));

  expect(await screen.findByText(NONE_YET)).toBeDefined();
  expect(screen.queryByText(OFFLINE)).toBeNull();
});

test("a medicine is added as typed, then the list loads again", async () => {
  await showMedicines({ "GET /medications": { status: 200, body: [] } });
  await userEvent.click(screen.getByRole("button", { name: "Add a medicine or supplement" }));
  const adding = form("Add a medicine or supplement");
  // Today is the person's own: the 22nd in Kolkata.
  expect(adding.getByLabelText("Day you started (leave empty if you don't remember)").getAttribute("max"))
    .toBe("2026-12-22");
  await userEvent.type(adding.getByLabelText("Name"), "  Thyronorm ");
  await userEvent.type(adding.getByLabelText("Dose, as on the pack (optional)"), "50 mcg ");
  fireEvent.change(adding.getByLabelText("Day you started (leave empty if you don't remember)"), {
    target: { value: "2026-06-03" },
  });
  const after = fakeApi({ ...reloaded([THYRONORM]), "POST /medications": { status: 201, body: THYRONORM } });

  await userEvent.click(adding.getByRole("button", { name: "Save" }));

  expect(await screen.findByRole("article", { name: "Thyronorm" })).toBeDefined();
  expect(screen.queryByRole("form")).toBeNull();
  expect(after.map((c) => `${c.method} ${c.path}`)).toEqual(["POST /medications", "GET /medications"]);
  expect(after[0]!.body).toEqual({ name: "Thyronorm", dose: "50 mcg", started_on: "2026-06-03", stopped_on: null });
});

test("only a name is needed: the rest is sent as not given", async () => {
  const calls = await showMedicines({ "POST /medications": { status: 201, body: VITAMIN_D } });
  await userEvent.click(screen.getByRole("button", { name: "Add a medicine or supplement" }));
  const adding = form("Add a medicine or supplement");
  await userEvent.type(adding.getByLabelText("Name"), "Vitamin D");
  await userEvent.type(adding.getByLabelText("Dose, as on the pack (optional)"), "   ");

  await userEvent.click(adding.getByRole("button", { name: "Save" }));

  await waitFor(() => expect(sent(calls)).toEqual([
    { method: "POST", path: "/medications", body: { name: "Vitamin D", dose: null, started_on: null, stopped_on: null } },
  ]));
});

test.each([
  ["  ", "", "", NO_NAME],
  ["Iron", "2026-12-23", "", AFTER_TODAY],
  ["Iron", "", "2026-12-23", AFTER_TODAY],
  ["Iron", "2026-12-20", "2026-12-19", STOPS_BEFORE],
])("a medicine named %j from %j to %j is refused in the page's own words", async (name, from, to, text) => {
  const calls = await showMedicines();
  await userEvent.click(screen.getByRole("button", { name: "Add a medicine or supplement" }));
  const adding = form("Add a medicine or supplement");
  if (name) await userEvent.type(adding.getByLabelText("Name"), name);
  fireEvent.change(adding.getByLabelText("Day you started (leave empty if you don't remember)"), {
    target: { value: from },
  });
  fireEvent.change(adding.getByLabelText("Day you stopped (leave empty if you still take it)"), {
    target: { value: to },
  });

  await userEvent.click(adding.getByRole("button", { name: "Save" }));

  expect(adding.getByRole("alert").textContent).toBe(text);
  expect(sent(calls)).toEqual([]);
});

test("today itself is allowed, and so is starting and stopping on one day", async () => {
  const calls = await showMedicines({ "POST /medications": { status: 201, body: IRON } });
  await userEvent.click(screen.getByRole("button", { name: "Add a medicine or supplement" }));
  const adding = form("Add a medicine or supplement");
  await userEvent.type(adding.getByLabelText("Name"), "Antacid");
  for (const label of ["Day you started (leave empty if you don't remember)",
    "Day you stopped (leave empty if you still take it)"]) {
    fireEvent.change(adding.getByLabelText(label), { target: { value: "2026-12-22" } });
  }

  await userEvent.click(adding.getByRole("button", { name: "Save" }));

  await waitFor(() => expect(sent(calls)).toHaveLength(1));
});

test.each([
  [{ status: 422 }, CANT_SAVE],
  ["offline" as const, OFFLINE],
])("a medicine the API won't save says why and keeps the form", async (answer, text) => {
  await showMedicines({ "POST /medications": answer });
  await userEvent.click(screen.getByRole("button", { name: "Add a medicine or supplement" }));
  const adding = form("Add a medicine or supplement");
  await userEvent.type(adding.getByLabelText("Name"), "Iron");

  await userEvent.click(adding.getByRole("button", { name: "Save" }));

  expect((await adding.findByRole("alert")).textContent).toBe(text);
  expect(adding.getByLabelText("Name")).toHaveProperty("value", "Iron");
});

test("one still taken can be stopped today in one step, keeping everything else", async () => {
  await showMedicines();
  expect(medicine("Metformin").queryByRole("button", { name: "I stopped it today" })).toBeNull();
  const stopped = { ...THYRONORM, stopped_on: "2026-12-22" };
  const after = fakeApi({ ...reloaded([VITAMIN_D, stopped]), "PUT /medications/m1": { status: 200, body: stopped } });

  await userEvent.click(medicine("Thyronorm").getByRole("button", { name: "I stopped it today" }));

  expect(await section("Stopped").findByText("Wed 3 Jun 2026 to Tue 22 Dec 2026")).toBeDefined();
  expect(after[0]).toEqual({
    method: "PUT", path: "/medications/m1",
    body: { name: "Thyronorm", dose: "50 mcg", started_on: "2026-06-03", stopped_on: "2026-12-22" },
  });
});

test("stopping one that doesn't go through says so beside it", async () => {
  await showMedicines({ "PUT /medications/m1": "offline" });

  await userEvent.click(medicine("Thyronorm").getByRole("button", { name: "I stopped it today" }));

  expect(await medicine("Thyronorm").findByText(OFFLINE)).toBeDefined();
});

test("a medicine is edited in place, starting from what it says, or the edit cancelled", async () => {
  const calls = await showMedicines({ "PUT /medications/m3": { status: 200, body: METFORMIN } });
  await userEvent.click(medicine("Metformin").getByRole("button", { name: "Edit" }));
  const editing = form("Edit Metformin");
  expect(editing.getByLabelText("Name")).toHaveProperty("value", "Metformin");
  expect(editing.getByLabelText("Dose, as on the pack (optional)")).toHaveProperty("value", "500 mg");
  expect(editing.getByLabelText("Day you started (leave empty if you don't remember)"))
    .toHaveProperty("value", "2026-08-03");
  expect(editing.getByLabelText("Day you stopped (leave empty if you still take it)"))
    .toHaveProperty("value", "2026-11-20");
  expect(screen.queryByRole("article", { name: "Metformin" })).toBeNull();

  await userEvent.click(editing.getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("form")).toBeNull();
  expect(sent(calls)).toEqual([]);

  await userEvent.click(medicine("Metformin").getByRole("button", { name: "Edit" }));
  // Taking it again: the stop day is emptied.
  fireEvent.change(form("Edit Metformin").getByLabelText("Day you stopped (leave empty if you still take it)"), {
    target: { value: "" },
  });
  await userEvent.click(form("Edit Metformin").getByRole("button", { name: "Save" }));

  await waitFor(() => expect(sent(calls)).toEqual([
    { method: "PUT", path: "/medications/m3",
      body: { name: "Metformin", dose: "500 mg", started_on: "2026-08-03", stopped_on: null } },
  ]));
});

test("a medicine that's gone when it's saved means the page is out of date, so it loads again", async () => {
  await showMedicines();
  await userEvent.click(medicine("Metformin").getByRole("button", { name: "Edit" }));
  const after = fakeApi({ ...reloaded([THYRONORM]), "PUT /medications/m3": { status: 404 } });

  await userEvent.click(form("Edit Metformin").getByRole("button", { name: "Save" }));

  await waitFor(() => expect(after.map((c) => c.method)).toEqual(["PUT", "GET"]));
  await waitFor(() => expect(screen.queryByRole("form")).toBeNull());
  expect(screen.queryByRole("alert")).toBeNull();
});

test("deleting asks first, says it's for mistakes, and Keep keeps it", async () => {
  const calls = await showMedicines({ "DELETE /medications/m3": { status: 204 } });

  await userEvent.click(medicine("Metformin").getByRole("button", { name: "Delete" }));
  expect(medicine("Metformin").getByText(`Delete Metformin? ${DELETE_ABOUT}`)).toBeDefined();
  await userEvent.click(medicine("Metformin").getByRole("button", { name: "Keep" }));
  expect(medicine("Metformin").queryByText(/Delete Metformin\?/)).toBeNull();
  expect(sent(calls)).toEqual([]);

  await userEvent.click(medicine("Metformin").getByRole("button", { name: "Delete" }));
  await userEvent.click(medicine("Metformin").getByRole("button", { name: "Delete" }));

  await waitFor(() => expect(screen.queryByRole("article", { name: "Metformin" })).toBeNull());
  expect(sent(calls)).toEqual([{ method: "DELETE", path: "/medications/m3", body: undefined }]);
});

test("a medicine already gone when it's deleted means the page is out of date, so it loads again", async () => {
  await showMedicines();
  await userEvent.click(medicine("Metformin").getByRole("button", { name: "Delete" }));
  const after = fakeApi({ ...reloaded([THYRONORM]), "DELETE /medications/m3": { status: 404 } });

  await userEvent.click(medicine("Metformin").getByRole("button", { name: "Delete" }));

  await waitFor(() => expect(screen.queryByRole("article", { name: "Metformin" })).toBeNull());
  expect(after.map((c) => c.method)).toEqual(["DELETE", "GET"]);
});

test("a delete that doesn't go through says so beside the medicine", async () => {
  await showMedicines({ "DELETE /medications/m3": "offline" });
  await userEvent.click(medicine("Metformin").getByRole("button", { name: "Delete" }));

  await userEvent.click(medicine("Metformin").getByRole("button", { name: "Delete" }));

  expect(await medicine("Metformin").findByText(OFFLINE)).toBeDefined();
});

test("the days read as far as they're known", () => {
  expect(datesText(THYRONORM)).toBe("Since Wed 3 Jun 2026");
  expect(datesText(VITAMIN_D)).toBe("Start day not recorded");
  expect(datesText(METFORMIN)).toBe("Mon 3 Aug 2026 to Fri 20 Nov 2026");
  expect(datesText(IRON)).toBe("Stopped Fri 2 Oct 2026 (start day not recorded)");
});

test("nothing on the page advises or reminds", async () => {
  await showMedicines();
  const page = screen.getByRole("main").textContent ?? "";
  expect(page).not.toMatch(/\b(should|remind|missed|forgot|recommend|too (high|low)|normal)\b/i);
});
