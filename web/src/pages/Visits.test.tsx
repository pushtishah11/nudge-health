import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { Visit, Visits } from "../api/visits";
import { OFFLINE } from "../errors";
import { emptySummary, fakeApi, renderAt } from "../test/helpers";
import { ABOUT, CANT_SAVE, NO_DAY, NONE_YET, TOO_FAR_AHEAD } from "./Visits";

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
const BASE = {
  "GET /auth/me": { status: 200, body: USER },
  "GET /doctor-questions": { status: 200, body: [] },
  ...emptySummary(USER.timezone),
};

const today: Visit = { id: "v1", visit_date: "2026-12-22", notes: null };
const booked: Visit = { id: "v2", visit_date: "2027-01-08", notes: "Bring the lab report.\nAsk about TSH." };
const had: Visit = { id: "v3", visit_date: "2026-10-14", notes: "Retest in 3 months" };
const LISTED: Visits = { upcoming: [today, booked], past: [had] };

function showVisits(visits: Visits = LISTED, answers: Parameters<typeof fakeApi>[0] = {}) {
  const calls = fakeApi({ ...BASE, "GET /doctor-visits": { status: 200, body: visits }, ...answers });
  renderAt("/doctor");
  return calls;
}
const section = () => within(screen.getByRole("region", { name: "Visits" }));
const list = (name: string) =>
  within(section().getByRole("list", { name })).getAllByRole("listitem").map((li) => li.querySelector("p")?.textContent);
const item = (day: string) => within(section().getByText(day).closest("li")!);
const form = (name: string) => within(section().getByRole("form", { name }));
const sent = (calls: ReturnType<typeof fakeApi>, method: string) => calls.filter((c) => c.method === method);

test("visits to come and visits had are listed apart, with notes as typed", async () => {
  showVisits();

  await screen.findByText("Fri 8 Jan 2027");
  expect(section().getByText(ABOUT)).toBeDefined();
  expect(list("Coming up")).toEqual(["Today, Tue 22 Dec 2026", "Fri 8 Jan 2027"]);
  expect(list("Had")).toEqual(["Wed 14 Oct 2026"]);
  expect(item("Fri 8 Jan 2027").getByText(/Bring the lab report/).textContent).toBe(
    "Bring the lab report.\nAsk about TSH.",
  );
  // No notes, so nothing under the day.
  expect(item("Today, Tue 22 Dec 2026").queryByText(/./, { selector: "p.notes" })).toBeNull();
  expect(section().queryByText(NONE_YET)).toBeNull();
  // Visits come first on the page, before the questions.
  const headings = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
  expect(headings.slice(0, 2)).toEqual(["Visits", "Questions for my doctor"]);
});

test("with only visits had, there's no 'Coming up', and with none, it says so", async () => {
  showVisits({ upcoming: [], past: [had] });
  await screen.findByText("Wed 14 Oct 2026");

  expect(section().queryByRole("list", { name: "Coming up" })).toBeNull();
  expect(section().queryByText(NONE_YET)).toBeNull();
});

test("with no visits recorded, it says so", async () => {
  showVisits({ upcoming: [], past: [] });

  expect(await screen.findByText(NONE_YET)).toBeDefined();
  expect(section().queryByRole("list")).toBeNull();
});

test("a visit is recorded with its notes trimmed, and the list loads again", async () => {
  showVisits({ upcoming: [], past: [] });
  await screen.findByText(NONE_YET);

  await userEvent.click(section().getByRole("button", { name: "Record a visit" }));
  expect(form("Record a visit").getByLabelText("Day").getAttribute("max")).toBe("2027-12-23");
  fireEvent.change(form("Record a visit").getByLabelText("Day"), { target: { value: "2027-01-08" } });
  await userEvent.type(form("Record a visit").getByLabelText("Notes (optional, only for you)"), "  Bring the report ");
  const later = fakeApi({
    ...BASE,
    "GET /doctor-visits": { status: 200, body: { upcoming: [booked], past: [] } },
    "POST /doctor-visits": { status: 201, body: booked },
  });
  await userEvent.click(form("Record a visit").getByRole("button", { name: "Save" }));

  expect(await screen.findByText("Fri 8 Jan 2027")).toBeDefined();
  expect(sent(later, "POST")).toEqual([
    { method: "POST", path: "/doctor-visits", body: { visit_date: "2027-01-08", notes: "Bring the report" } },
  ]);
  expect(later.some((c) => c.method === "GET" && c.path === "/doctor-visits")).toBe(true);
  expect(section().queryByRole("form")).toBeNull();
});

test("blank notes are sent as none", async () => {
  const calls = showVisits({ upcoming: [], past: [] }, { "POST /doctor-visits": { status: 201, body: today } });
  await screen.findByText(NONE_YET);

  await userEvent.click(section().getByRole("button", { name: "Record a visit" }));
  fireEvent.change(form("Record a visit").getByLabelText("Day"), { target: { value: "2026-12-22" } });
  await userEvent.type(form("Record a visit").getByLabelText("Notes (optional, only for you)"), "   ");
  await userEvent.click(form("Record a visit").getByRole("button", { name: "Save" }));

  await waitFor(() => expect(sent(calls, "POST")).toHaveLength(1));
  expect(sent(calls, "POST")[0]!.body).toEqual({ visit_date: "2026-12-22", notes: null });
});

test("a visit with no day, or more than a year ahead, is refused in the page's own words", async () => {
  const calls = showVisits({ upcoming: [], past: [] });
  await screen.findByText(NONE_YET);
  await userEvent.click(section().getByRole("button", { name: "Record a visit" }));
  const save = () => userEvent.click(form("Record a visit").getByRole("button", { name: "Save" }));

  await save();
  expect(form("Record a visit").getByRole("alert").textContent).toBe(NO_DAY);
  fireEvent.change(form("Record a visit").getByLabelText("Day"), { target: { value: "2027-12-24" } });
  await save();
  expect(form("Record a visit").getByRole("alert").textContent).toBe(TOO_FAR_AHEAD);

  expect(sent(calls, "POST")).toEqual([]);
});

test("a visit exactly a year ahead can be saved", async () => {
  const calls = showVisits({ upcoming: [], past: [] }, { "POST /doctor-visits": { status: 201, body: booked } });
  await screen.findByText(NONE_YET);

  await userEvent.click(section().getByRole("button", { name: "Record a visit" }));
  fireEvent.change(form("Record a visit").getByLabelText("Day"), { target: { value: "2027-12-23" } });
  await userEvent.click(form("Record a visit").getByRole("button", { name: "Save" }));

  await waitFor(() => expect(sent(calls, "POST")).toHaveLength(1));
});

test("editing a visit starts from it and replaces it", async () => {
  const calls = showVisits(LISTED, { "PUT /doctor-visits/v2": { status: 200, body: booked } });
  await screen.findByText("Fri 8 Jan 2027");

  await userEvent.click(item("Fri 8 Jan 2027").getByRole("button", { name: "Edit" }));
  const edit = form("Edit this visit");
  expect(edit.getByLabelText("Day")).toHaveProperty("value", "2027-01-08");
  expect(edit.getByLabelText("Notes (optional, only for you)")).toHaveProperty("value", booked.notes);
  fireEvent.change(edit.getByLabelText("Day"), { target: { value: "2027-01-09" } });
  await userEvent.clear(edit.getByLabelText("Notes (optional, only for you)"));
  await userEvent.click(edit.getByRole("button", { name: "Save" }));

  await waitFor(() => expect(section().queryByRole("form")).toBeNull());
  expect(sent(calls, "PUT")).toEqual([
    { method: "PUT", path: "/doctor-visits/v2", body: { visit_date: "2027-01-09", notes: null } },
  ]);
});

test("cancelling an edit changes nothing", async () => {
  const calls = showVisits();
  await screen.findByText("Fri 8 Jan 2027");

  await userEvent.click(item("Fri 8 Jan 2027").getByRole("button", { name: "Edit" }));
  await userEvent.click(form("Edit this visit").getByRole("button", { name: "Cancel" }));

  expect(section().queryByRole("form")).toBeNull();
  expect(list("Coming up")).toEqual(["Today, Tue 22 Dec 2026", "Fri 8 Jan 2027"]);
  expect(calls.some((c) => c.method !== "GET")).toBe(false);
});

test.each([
  [{ status: 422, body: { detail: "A visit can be booked at most a year ahead." } }, CANT_SAVE],
  ["offline" as const, OFFLINE],
])("a visit that can't be saved says so, and the form stays", async (answer, text) => {
  showVisits(LISTED, { "PUT /doctor-visits/v3": answer });
  await screen.findByText("Wed 14 Oct 2026");

  await userEvent.click(item("Wed 14 Oct 2026").getByRole("button", { name: "Edit" }));
  await userEvent.click(form("Edit this visit").getByRole("button", { name: "Save" }));

  expect(await form("Edit this visit").findByRole("alert")).toHaveProperty("textContent", text);
  expect(form("Edit this visit").getByRole("button", { name: "Save" })).toHaveProperty("disabled", false);
});

test("a visit deleted elsewhere reloads the list instead of showing an error", async () => {
  showVisits();
  await screen.findByText("Wed 14 Oct 2026");
  await userEvent.click(item("Wed 14 Oct 2026").getByRole("button", { name: "Edit" }));
  // Deleted in another tab meanwhile.
  fakeApi({
    ...BASE,
    "GET /doctor-visits": { status: 200, body: { upcoming: [today, booked], past: [] } },
    "PUT /doctor-visits/v3": { status: 404, body: { detail: "No such visit" } },
  });

  await userEvent.click(form("Edit this visit").getByRole("button", { name: "Save" }));

  await waitFor(() => expect(section().queryByText("Wed 14 Oct 2026")).toBeNull());
  expect(section().queryByRole("form")).toBeNull();
  expect(section().queryByRole("alert")).toBeNull();
});

test("deleting asks first, and Keep keeps it", async () => {
  const calls = showVisits();
  await screen.findByText("Wed 14 Oct 2026");

  await userEvent.click(item("Wed 14 Oct 2026").getByRole("button", { name: "Delete" }));
  expect(item("Wed 14 Oct 2026").getByText("Delete the visit on Wed 14 Oct 2026?")).toBeDefined();
  await userEvent.click(item("Wed 14 Oct 2026").getByRole("button", { name: "Keep" }));

  expect(item("Wed 14 Oct 2026").queryByText(/Delete the visit/)).toBeNull();
  expect(calls.some((c) => c.method === "DELETE")).toBe(false);
});

test("a visit's own actions are plain, while starting something and the confirm step keep their outline", async () => {
  showVisits();
  await screen.findByText("Wed 14 Oct 2026");
  const visit = item("Wed 14 Oct 2026");
  const plain = (button: HTMLElement) => button.classList.contains("plain");

  expect(plain(visit.getByRole("button", { name: "Edit" }))).toBe(true);
  expect(plain(visit.getByRole("button", { name: "Delete" }))).toBe(true);
  expect(plain(section().getByRole("button", { name: "Record a visit" }))).toBe(false);

  await userEvent.click(visit.getByRole("button", { name: "Delete" }));
  expect(plain(visit.getByRole("button", { name: "Delete" }))).toBe(false);
  expect(plain(visit.getByRole("button", { name: "Keep" }))).toBe(false);
});

test("a deleted visit is gone once the list loads again", async () => {
  showVisits();
  await screen.findByText("Wed 14 Oct 2026");
  await userEvent.click(item("Wed 14 Oct 2026").getByRole("button", { name: "Delete" }));
  const calls = fakeApi({
    ...BASE,
    "GET /doctor-visits": { status: 200, body: { upcoming: [today, booked], past: [] } },
    "DELETE /doctor-visits/v3": { status: 204 },
  });

  await userEvent.click(item("Wed 14 Oct 2026").getByRole("button", { name: "Delete" }));

  await waitFor(() => expect(section().queryByText("Wed 14 Oct 2026")).toBeNull());
  expect(sent(calls, "DELETE")).toEqual([{ method: "DELETE", path: "/doctor-visits/v3", body: undefined }]);
});

test("a delete that fails says so beside the visit", async () => {
  showVisits(LISTED, { "DELETE /doctor-visits/v3": "offline" });
  await screen.findByText("Wed 14 Oct 2026");

  await userEvent.click(item("Wed 14 Oct 2026").getByRole("button", { name: "Delete" }));
  await userEvent.click(item("Wed 14 Oct 2026").getByRole("button", { name: "Delete" }));

  expect(await item("Wed 14 Oct 2026").findByRole("alert")).toHaveProperty("textContent", OFFLINE);
});

test("if the visits can't be loaded, they can be asked for again", async () => {
  showVisits(LISTED, { "GET /doctor-visits": "offline" });
  await screen.findByRole("region", { name: "Visits" });

  expect(await section().findByRole("alert")).toHaveProperty("textContent", OFFLINE);
  fakeApi({ ...BASE, "GET /doctor-visits": { status: 200, body: LISTED } });
  await userEvent.click(section().getByRole("button", { name: "Try again" }));

  expect(await screen.findByText("Fri 8 Jan 2027")).toBeDefined();
});
