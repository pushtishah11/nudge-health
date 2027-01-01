import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import type { Insight } from "../api/insights";
import { OFFLINE } from "../errors";
import { emptySummary, fakeApi, NO_VISITS, renderAt } from "../test/helpers";
import { ABOUT, ADDED, ALREADY_THERE, NONE_YET } from "./Patterns";

afterEach(() => {
  vi.unstubAllGlobals();
});

const USER = { id: "u1", email: "made-up@example.com", name: "Asha", timezone: "Asia/Kolkata", set_up: true };
const ME = { "GET /auth/me": { status: 200, body: USER } };

// counts: days with, symptom on them, days without, symptom on them.
function insight(id: string, text: string, tag: string, [withDays, withSymptom, withoutDays, withoutSymptom]: number[]): Insight {
  return {
    id,
    type: "symptom_with_meal_tag",
    text,
    counts: { days_with: withDays, symptom_with: withSymptom, days_without: withoutDays, symptom_without: withoutSymptom },
    side_with: `Days you logged ${tag}`,
    side_without: "Days you logged meals without it",
  };
}
const dairy = insight(
  "i1",
  "In the last 90 days: Bloating on 8 of the 11 days you logged dairy, and on 3 of the 14 days you logged " +
    "meals without it. A possible pattern, not proof.",
  "dairy",
  [11, 8, 14, 3],
);
const spicy = insight(
  "i2",
  "In the last 90 days: Acid reflux on 5 of the 6 days you logged spicy food, and on 2 of the 19 days you " +
    "logged meals without it. A possible pattern, not proof.",
  "spicy food",
  [6, 5, 19, 2],
);
const question = {
  id: "q1", text: "Bloating on 8 of the 11 days I logged dairy… Could they be related?", insight_id: "i1",
  created_at: "2026-12-24T10:00:00Z", done_at: null,
};

function showPatterns(list: Insight[] = [dairy, spicy], answers: Parameters<typeof fakeApi>[0] = {}) {
  const calls = fakeApi({ ...ME, "GET /insights": { status: 200, body: list }, ...answers });
  renderAt("/patterns");
  return calls;
}
const texts = () =>
  within(screen.getByRole("list", { name: "Possible patterns" }))
    .getAllByRole("listitem")
    .map((li) => li.querySelector("p")?.textContent);
const item = (pattern: Insight) => within(screen.getByText(pattern.text).closest("li")!);

test("patterns are shown word for word, in the API's order, with what they are", async () => {
  showPatterns();

  expect(await screen.findByText(dairy.text)).toBeDefined();
  expect(screen.getByRole("heading", { name: "Possible patterns" })).toBeDefined();
  expect(screen.getByText(ABOUT)).toBeDefined();
  expect(texts()).toEqual([dairy.text, spicy.text]);
  const menu = within(screen.getByRole("navigation", { name: "Main" }));
  expect(menu.getByRole("link", { name: "Patterns" }).getAttribute("href")).toBe("/patterns");
});

test("under each sentence, its two sides are bars labelled in the API's words, with their counts", async () => {
  showPatterns();
  await screen.findByText(dairy.text);

  const bars = item(dairy).getByText("Days you logged dairy").closest(".pattern-bars")!;
  const sides = [...bars.querySelectorAll(".pattern-side")].map((side) => [
    side.querySelector(".pattern-label")?.textContent,
    side.querySelector(".pattern-count")?.textContent,
    side.querySelector("rect.mark")?.getAttribute("width"),
  ]);
  // Each bar is how many of its own kind of day: 8 of 11, and 3 of 14.
  expect(sides).toEqual([
    ["Days you logged dairy", "8 of 11", String((8 / 11) * 100)],
    ["Days you logged meals without it", "3 of 14", String((3 / 14) * 100)],
  ]);
  expect(item(spicy).getByText("Days you logged spicy food")).toBeDefined();
  expect(item(spicy).getByText("5 of 6")).toBeDefined();
});

test("the bars are one colour, never a percentage, and screen readers skip them", async () => {
  showPatterns();
  await screen.findByText(dairy.text);

  const bars = item(dairy).getByText("8 of 11").closest(".pattern-bars")!;
  // The sentence says it all, so it isn't heard twice.
  expect(bars.getAttribute("aria-hidden")).toBe("true");
  expect(bars.textContent).not.toContain("%");
  // Both filled parts are the same kind of mark, with no colour of their own.
  const marks = [...bars.querySelectorAll("rect.mark")];
  expect(marks).toHaveLength(2);
  expect(marks.every((mark) => !mark.hasAttribute("fill") && !mark.hasAttribute("style"))).toBe(true);
});

test("a side with none has an empty bar, and counts that can't be drawn leave just the sentence", async () => {
  const none = insight("i3", "In the last 90 days: Gas on 5 of the 5 days you logged wheat, and on 0 of the 9 days…", "wheat", [5, 5, 9, 0]);
  const broken = { ...insight("i4", "In the last 90 days: Headache on…", "onion", [5, 5, 9, 0]), counts: {} };
  showPatterns([none, broken]);
  await screen.findByText(none.text);

  expect(item(none).getByText("0 of 9").closest(".pattern-side")!.querySelector("rect.mark")!.getAttribute("width")).toBe("0");
  expect(item(broken).queryByText("Days you logged onion")).toBeNull();
  expect(item(broken).getByRole("button", { name: "Hide" })).toBeDefined();
});

test("with none yet, it says why", async () => {
  showPatterns([]);

  expect(await screen.findByText(NONE_YET)).toBeDefined();
  expect(screen.queryByRole("list")).toBeNull();
});

test("a pattern added to the questions says so, with the way to them", async () => {
  const calls = showPatterns(undefined, {
    "POST /insights/i1/question": { status: 201, body: question },
    "GET /doctor-questions": { status: 200, body: [question] },
    ...emptySummary(USER.timezone),
    ...NO_VISITS,
  });
  await screen.findByText(dairy.text);

  await userEvent.click(item(dairy).getByRole("button", { name: "Add to my doctor questions" }));

  expect(await item(dairy).findByRole("status")).toHaveProperty("textContent", `${ADDED} See your questions`);
  expect(item(dairy).queryByRole("button", { name: "Add to my doctor questions" })).toBeNull();
  expect(item(dairy).getByRole("button", { name: "Hide" })).toBeDefined();
  expect(item(spicy).getByRole("button", { name: "Add to my doctor questions" })).toBeDefined();
  expect(calls.at(-1)).toEqual({ method: "POST", path: "/insights/i1/question", body: undefined });

  await userEvent.click(item(dairy).getByRole("link", { name: "See your questions" }));
  expect(await screen.findByText(question.text)).toBeDefined();
  expect(screen.getByTestId("address").textContent).toBe("PUSH /doctor");
});

test("a pattern already on the questions says that instead", async () => {
  showPatterns(undefined, { "POST /insights/i2/question": { status: 200, body: question } });
  await screen.findByText(spicy.text);

  await userEvent.click(item(spicy).getByRole("button", { name: "Add to my doctor questions" }));

  expect(await item(spicy).findByRole("status")).toHaveProperty("textContent", `${ALREADY_THERE} See your questions`);
  expect(item(dairy).queryByRole("status")).toBeNull();
});

test("each pattern keeps what happened to it", async () => {
  showPatterns(undefined, {
    "POST /insights/i1/question": { status: 201, body: question },
    "POST /insights/i2/question": { status: 200, body: question },
  });
  await screen.findByText(dairy.text);

  await userEvent.click(item(dairy).getByRole("button", { name: "Add to my doctor questions" }));
  await item(dairy).findByRole("status");
  await userEvent.click(item(spicy).getByRole("button", { name: "Add to my doctor questions" }));
  await item(spicy).findByRole("status");

  expect(item(dairy).getByRole("status").textContent).toContain(ADDED);
  expect(item(spicy).getByRole("status").textContent).toContain(ALREADY_THERE);
});

test("hiding asks first, and a hidden pattern goes", async () => {
  const calls = showPatterns(undefined, {
    "POST /insights/i1/dismiss": { status: 204 },
    "POST /insights/i2/dismiss": { status: 204 },
  });
  await screen.findByText(dairy.text);
  const sentBefore = calls.length;

  await userEvent.click(item(dairy).getByRole("button", { name: "Hide" }));
  expect(item(dairy).getByText("Hide this pattern? It won't be shown again, even if it comes back.")).toBeDefined();
  expect(item(dairy).queryByRole("button", { name: "Add to my doctor questions" })).toBeNull();
  await userEvent.click(item(dairy).getByRole("button", { name: "Keep" }));
  expect(item(dairy).getByRole("button", { name: "Add to my doctor questions" })).toBeDefined();
  expect(calls.length).toBe(sentBefore);

  await userEvent.click(item(dairy).getByRole("button", { name: "Hide" }));
  await userEvent.click(item(dairy).getByRole("button", { name: "Hide" }));
  await waitFor(() => expect(screen.queryByText(dairy.text)).toBeNull());
  expect(texts()).toEqual([spicy.text]);
  expect(calls.at(-1)).toEqual({ method: "POST", path: "/insights/i1/dismiss", body: undefined });

  await userEvent.click(item(spicy).getByRole("button", { name: "Hide" }));
  await userEvent.click(item(spicy).getByRole("button", { name: "Hide" }));
  expect(await screen.findByText(NONE_YET)).toBeDefined();
});

test.each([
  ["adding", "Add to my doctor questions", "POST /insights/i1/question"],
  ["hiding", "Hide", "POST /insights/i1/dismiss"],
])("a pattern gone since it was shown reloads the list when %s", async (_, button, route) => {
  showPatterns();
  await screen.findByText(dairy.text);
  // The check-ins were recounted meanwhile, and it no longer passes.
  fakeApi({ ...ME, "GET /insights": { status: 200, body: [spicy] }, [route]: { status: 404, body: { detail: "No such insight" } } });

  await userEvent.click(item(dairy).getByRole("button", { name: button }));
  if (button === "Hide") await userEvent.click(item(dairy).getByRole("button", { name: "Hide" }));

  await waitFor(() => expect(screen.queryByText(dairy.text)).toBeNull());
  expect(texts()).toEqual([spicy.text]);
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.queryByText(/Hide this pattern/)).toBeNull();
});

test("if adding fails, it says so on that pattern and can be tried again", async () => {
  showPatterns(undefined, { "POST /insights/i1/question": "offline" });
  await screen.findByText(dairy.text);

  await userEvent.click(item(dairy).getByRole("button", { name: "Add to my doctor questions" }));

  expect(await item(dairy).findByRole("alert")).toHaveProperty("textContent", OFFLINE);
  expect(item(spicy).queryByRole("alert")).toBeNull();
  fakeApi({ "POST /insights/i1/question": { status: 201, body: question } });
  await userEvent.click(item(dairy).getByRole("button", { name: "Add to my doctor questions" }));
  expect(await item(dairy).findByRole("status")).toBeDefined();
  expect(screen.queryByRole("alert")).toBeNull();
});

test("the buttons can't be pressed again while one is working", async () => {
  showPatterns();
  await screen.findByText(dairy.text);
  // Halfway through hiding the other one.
  await userEvent.click(item(spicy).getByRole("button", { name: "Hide" }));
  let answer: (response: Response) => void = () => {};
  vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((resolve) => { answer = resolve; })));

  await userEvent.click(item(dairy).getByRole("button", { name: "Add to my doctor questions" }));

  expect(item(spicy).getAllByRole("button").map((b) => b.textContent)).toEqual(["Hide", "Keep"]);
  for (const pattern of [dairy, spicy]) {
    for (const button of item(pattern).getAllByRole("button")) {
      expect(button).toHaveProperty("disabled", true);
    }
  }
  answer(new Response(JSON.stringify(question), { status: 201 }));
  expect(await item(dairy).findByRole("status")).toBeDefined();
  expect(item(spicy).getByRole("button", { name: "Keep" })).toHaveProperty("disabled", false);
});

test("if the patterns can't be loaded, they can be asked for again", async () => {
  fakeApi({ ...ME, "GET /insights": { status: 500 } });
  renderAt("/patterns");

  expect(await screen.findByRole("alert")).toHaveProperty("textContent", "Something went wrong. Please try again.");
  fakeApi({ ...ME, "GET /insights": { status: 200, body: [dairy] } });
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));

  expect(await screen.findByText(dairy.text)).toBeDefined();
});
