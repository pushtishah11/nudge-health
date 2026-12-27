import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import type { Question } from "../api/questions";
import { OFFLINE } from "../errors";
import { emptySummary, fakeApi, NO_VISITS, renderAt } from "../test/helpers";
import { CANT_SAVE } from "./Questions";

afterEach(() => {
  vi.unstubAllGlobals();
});

const USER = { id: "u1", email: "made-up@example.com", name: "Asha", timezone: "Asia/Kolkata", set_up: true };
const SUMMARY = emptySummary(USER.timezone);

function question(id: string, text: string, changes: Partial<Question> = {}): Question {
  return { id, text, insight_id: null, created_at: `2026-12-0${id.slice(1)}T10:00:00Z`, done_at: null, ...changes };
}
const first = question("q1", "Could the bloating be related to dairy?");
const second = question("q2", "Is it worth testing my thyroid again?");
// 19:00 UTC on the 21st is the 22nd in India.
const asked = question("q3", "Should I keep a food diary?", { done_at: "2026-12-21T19:00:00Z" });

function showQuestions(list: Question[] = [first, second, asked], answers: Parameters<typeof fakeApi>[0] = {}) {
  const calls = fakeApi({
    ...SUMMARY,
    ...NO_VISITS,
    "GET /auth/me": { status: 200, body: USER },
    "GET /doctor-questions": { status: 200, body: list },
    ...answers,
  });
  renderAt("/doctor");
  return calls;
}
const openList = () => within(screen.getByRole("list", { name: "Open questions" }));
const openTexts = () => openList().getAllByRole("listitem").map((item) => item.querySelector("p")?.textContent);
const askedList = () => within(screen.getByRole("list", { name: "Already asked" }));
const item = (text: string) => within(screen.getByText(text).closest("li")!);
const box = () => screen.getByLabelText("Add a question");
const lastCall = (calls: ReturnType<typeof fakeApi>) => calls.at(-1);

test("open questions are numbered in order, and asked ones say when", async () => {
  showQuestions();

  expect(await screen.findByRole("heading", { name: "For my doctor" })).toBeDefined();
  await screen.findByText(first.text);
  expect(openTexts()).toEqual([first.text, second.text]);
  expect(askedList().getByText(asked.text)).toBeDefined();
  expect(askedList().getByText("Asked on Tue 22 Dec")).toBeDefined();
  expect(item(asked.text).queryByRole("button", { name: "Edit" })).toBeNull();
  expect(item(asked.text).queryByRole("button", { name: "Mark as asked" })).toBeNull();
  const menu = within(screen.getByRole("navigation", { name: "Main" }));
  expect(menu.getByRole("link", { name: "For my doctor" }).getAttribute("href")).toBe("/doctor");
});

test("with none yet, it says so", async () => {
  showQuestions([]);

  expect(await screen.findByText("No questions yet.")).toBeDefined();
  expect(screen.queryByRole("list")).toBeNull();
  expect(screen.queryByRole("heading", { name: "Already asked" })).toBeNull();
});

test("a question is added at the end of the open ones", async () => {
  const added = question("q4", "What does a high TSH mean for me?");
  const calls = showQuestions([first, second, asked], { "POST /doctor-questions": { status: 201, body: added } });
  await screen.findByText(first.text);

  expect(screen.getByRole("button", { name: "Add" })).toHaveProperty("disabled", true);
  await userEvent.type(box(), "   ");
  expect(screen.getByRole("button", { name: "Add" })).toHaveProperty("disabled", true);
  await userEvent.clear(box());
  await userEvent.type(box(), added.text);
  await userEvent.click(screen.getByRole("button", { name: "Add" }));

  expect(await openList().findByText(added.text)).toBeDefined();
  expect(openTexts()).toEqual([first.text, second.text, added.text]);
  expect(box()).toHaveProperty("value", "");
  expect(lastCall(calls)).toEqual({ method: "POST", path: "/doctor-questions", body: { text: added.text } });
});

test.each([
  [{ status: 422, body: { detail: [] } }, CANT_SAVE],
  ["offline" as const, OFFLINE],
])("if adding fails, it says so and keeps the words", async (answer, message) => {
  showQuestions([], { "POST /doctor-questions": answer });
  await screen.findByText("No questions yet.");

  await userEvent.type(box(), "Is this normal?");
  await userEvent.click(screen.getByRole("button", { name: "Add" }));

  expect(await screen.findByRole("alert")).toHaveProperty("textContent", message);
  expect(box()).toHaveProperty("value", "Is this normal?");

  fakeApi({ "POST /doctor-questions": { status: 201, body: question("q4", "Is this normal?") } });
  await userEvent.click(screen.getByRole("button", { name: "Add" }));
  expect(await openList().findByText("Is this normal?")).toBeDefined();
  expect(screen.queryByRole("alert")).toBeNull();
});

test("a question can be edited, or the edit cancelled", async () => {
  const edited = { ...first, text: "Could the bloating be related to milk?" };
  const calls = showQuestions(undefined, { "PATCH /doctor-questions/q1": { status: 200, body: edited } });
  await screen.findByText(first.text);
  const sentBefore = calls.length;

  await userEvent.click(item(first.text).getByRole("button", { name: "Edit" }));
  const form = () => within(screen.getByRole("form", { name: "Edit question" }));
  expect(form().getByLabelText("Question")).toHaveProperty("value", first.text);
  await userEvent.click(form().getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("form", { name: "Edit question" })).toBeNull();
  expect(calls.length).toBe(sentBefore);

  await userEvent.click(item(first.text).getByRole("button", { name: "Edit" }));
  await userEvent.clear(form().getByLabelText("Question"));
  expect(form().getByRole("button", { name: "Save" })).toHaveProperty("disabled", true);
  await userEvent.type(form().getByLabelText("Question"), edited.text);
  await userEvent.click(form().getByRole("button", { name: "Save" }));

  expect(await openList().findByText(edited.text)).toBeDefined();
  expect(screen.queryByRole("form", { name: "Edit question" })).toBeNull();
  expect(openTexts()).toEqual([edited.text, second.text]);
  expect(lastCall(calls)).toEqual({ method: "PATCH", path: "/doctor-questions/q1", body: { text: edited.text } });
});

test("a question marked as asked moves to the top of the asked ones", async () => {
  const nowAsked = { ...second, done_at: "2026-12-24T08:00:00Z" };
  const calls = showQuestions(undefined, { "POST /doctor-questions/q2/done": { status: 200, body: nowAsked } });
  await screen.findByText(second.text);

  await userEvent.click(item(second.text).getByRole("button", { name: "Mark as asked" }));

  expect(await askedList().findByText(second.text)).toBeDefined();
  expect(openTexts()).toEqual([first.text]);
  expect(askedList().getAllByRole("listitem").map((li) => li.querySelector("p")?.textContent)).toEqual([
    second.text,
    asked.text,
  ]);
  expect(lastCall(calls)).toEqual({ method: "POST", path: "/doctor-questions/q2/done", body: undefined });
});

test("questions marked one after another are listed latest first", async () => {
  showQuestions(undefined, {
    "POST /doctor-questions/q1/done": { status: 200, body: { ...first, done_at: "2026-12-24T08:00:00Z" } },
    "POST /doctor-questions/q2/done": { status: 200, body: { ...second, done_at: "2026-12-24T09:00:00Z" } },
  });
  await screen.findByText(first.text);

  await userEvent.click(item(first.text).getByRole("button", { name: "Mark as asked" }));
  await askedList().findByText(first.text);
  await userEvent.click(item(second.text).getByRole("button", { name: "Mark as asked" }));
  await askedList().findByText(second.text);

  expect(askedList().getAllByRole("listitem").map((li) => li.querySelector("p")?.textContent)).toEqual([
    second.text,
    first.text,
    asked.text,
  ]);
  expect(screen.getByText("No questions yet.")).toBeDefined();
});

test("deleting asks first, open or asked", async () => {
  const calls = showQuestions(undefined, {
    "DELETE /doctor-questions/q1": { status: 204 },
    "DELETE /doctor-questions/q3": { status: 204 },
  });
  await screen.findByText(first.text);
  const sentBefore = calls.length;

  await userEvent.click(item(first.text).getByRole("button", { name: "Delete" }));
  expect(item(first.text).getByText("Delete this question?")).toBeDefined();
  await userEvent.click(item(first.text).getByRole("button", { name: "Keep" }));
  expect(item(first.text).getByRole("button", { name: "Edit" })).toBeDefined();
  expect(calls.length).toBe(sentBefore);

  await userEvent.click(item(first.text).getByRole("button", { name: "Delete" }));
  await userEvent.click(item(first.text).getByRole("button", { name: "Delete" }));
  await screen.findByText(second.text);
  expect(openTexts()).toEqual([second.text]);
  expect(lastCall(calls)).toEqual({ method: "DELETE", path: "/doctor-questions/q1", body: undefined });

  await userEvent.click(item(asked.text).getByRole("button", { name: "Delete" }));
  await userEvent.click(item(asked.text).getByRole("button", { name: "Delete" }));
  expect(await screen.findByText(second.text)).toBeDefined();
  expect(screen.queryByText(asked.text)).toBeNull();
  expect(screen.queryByRole("heading", { name: "Already asked" })).toBeNull();
});

test("editing one question closes another's delete question, and back", async () => {
  showQuestions();
  await screen.findByText(first.text);

  await userEvent.click(item(first.text).getByRole("button", { name: "Delete" }));
  await userEvent.click(item(second.text).getByRole("button", { name: "Edit" }));
  expect(screen.queryByText("Delete this question?")).toBeNull();

  await userEvent.click(item(first.text).getByRole("button", { name: "Delete" }));
  expect(screen.queryByRole("form", { name: "Edit question" })).toBeNull();
});

test("a question deleted elsewhere reloads the list", async () => {
  showQuestions();
  await screen.findByText(first.text);
  // Deleted in another tab meanwhile.
  fakeApi({
    "GET /auth/me": { status: 200, body: USER },
    "GET /doctor-questions": { status: 200, body: [second] },
    "POST /doctor-questions/q1/done": { status: 404, body: { detail: "No such question" } },
  });

  await userEvent.click(item(first.text).getByRole("button", { name: "Mark as asked" }));

  await waitFor(() => expect(screen.queryByText(first.text)).toBeNull());
  expect(openTexts()).toEqual([second.text]);
  expect(screen.queryByRole("alert")).toBeNull();
});

test("the buttons can't be pressed again while one is working", async () => {
  showQuestions();
  await screen.findByText(first.text);
  let answer: (response: Response) => void = () => {};
  vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((resolve) => { answer = resolve; })));

  await userEvent.click(item(first.text).getByRole("button", { name: "Mark as asked" }));

  for (const name of ["Edit", "Mark as asked", "Delete"]) {
    expect(item(second.text).getByRole("button", { name })).toHaveProperty("disabled", true);
  }
  expect(item(asked.text).getByRole("button", { name: "Delete" })).toHaveProperty("disabled", true);
  await userEvent.type(box(), "More?");
  expect(screen.getByRole("button", { name: "Add" })).toHaveProperty("disabled", true);
  answer(new Response(JSON.stringify({ ...first, done_at: "2026-12-24T08:00:00Z" })));
  expect(await askedList().findByText(first.text)).toBeDefined();
  expect(item(second.text).getByRole("button", { name: "Edit" })).toHaveProperty("disabled", false);
});

test("if the questions can't be loaded, they can be asked for again", async () => {
  fakeApi({ ...SUMMARY, ...NO_VISITS, "GET /auth/me": { status: 200, body: USER }, "GET /doctor-questions": "offline" });
  renderAt("/doctor");

  expect(await screen.findByRole("alert")).toHaveProperty("textContent", OFFLINE);
  fakeApi({ ...SUMMARY, ...NO_VISITS, "GET /auth/me": { status: 200, body: USER }, "GET /doctor-questions": { status: 200, body: [first] } });
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));

  expect(await screen.findByText(first.text)).toBeDefined();
});
