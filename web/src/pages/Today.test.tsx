import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import type { Message } from "../api/messages";
import { fakeApi, renderAt } from "../test/helpers";
import { CANT_READ, CHECK_FIRST, HINT, MAX_LENGTH, TOO_MANY } from "./Today";

afterEach(() => {
  vi.unstubAllGlobals();
});

const USER = { id: "u1", email: "made-up@example.com", name: "Asha", timezone: "Asia/Kolkata", set_up: true };
const CATALOG = { core: [{ key: "bloating", label: "Bloating" }], packs: [], meal_tags: [] };
// Every page load asks who is signed in, then for the catalog and the messages.
const ME = {
  "GET /auth/me": { status: 200, body: USER },
  "GET /catalog": { status: 200, body: CATALOG },
  "GET /medications": { status: 200, body: [] },
};

let next = 0;
function message(changes: Partial<Message> = {}): Message {
  next += 1;
  return {
    id: `m${next}`,
    direction: "inbound",
    body: `Made-up message ${next}`,
    log_date: "2026-12-21",
    created_at: "2026-12-21T14:00:00+00:00",
    draft: null,
    status: null,
    edited: false,
    red_flag: null,
    not_mentioned: null,
    ...changes,
  };
}
const reply = (body: string, changes: Partial<Message> = {}) => message({ direction: "outbound", body, ...changes });

const conversation = () => within(screen.getByRole("list", { name: "Conversation" }));
const items = () => conversation().getAllByRole("listitem").map((item) => item.textContent);
const box = () => screen.getByLabelText("Your message");
const sendButton = () => screen.getByRole("button", { name: "Send" });

async function type(text: string) {
  await userEvent.type(box(), text);
}

test("with no messages, it says what to write about", async () => {
  fakeApi({ ...ME, "GET /messages": { status: 200, body: [] } });
  renderAt("/");

  expect(await screen.findByText(/No messages yet/)).toBeDefined();
});

test("the conversation reads oldest first, with who and when", async () => {
  // Newest first from the API. 19:00 UTC is 12:30am in India: it counts for the day before.
  const late = message({ body: "Bloated after dinner", created_at: "2026-12-21T19:00:00+00:00", log_date: "2026-12-21", status: "discarded" });
  const answer = reply("Got it. Anything to fix before I save it?", { created_at: "2026-12-21T19:00:05+00:00" });
  const saved = message({ body: "All fine today", created_at: "2026-12-20T15:00:00+00:00", log_date: "2026-12-20", status: "confirmed" });
  fakeApi({ ...ME, "GET /messages": { status: 200, body: [answer, late, saved] } });
  renderAt("/");

  await screen.findByText("All fine today");
  expect(items()).toEqual([
    "You · 8:30 pmAll fine todaySaved.",
    "You · 12:30 amBloated after dinnerNot saved.",
    "Nudge · 12:30 amGot it. Anything to fix before I save it?",
  ]);
});

test("a line with the day starts each day's messages, the day they count for", async () => {
  // 19:00 UTC is 12:30am in India: it goes under the day before, with its answer.
  const saved = message({ body: "All fine today", created_at: "2026-12-20T15:00:00+00:00", log_date: "2026-12-20" });
  const answered = reply("Saved. Thank you!", { created_at: "2026-12-20T15:01:00+00:00", log_date: "2026-12-20" });
  const late = message({ body: "Bloated after dinner", created_at: "2026-12-21T19:00:00+00:00", log_date: "2026-12-21" });
  const answer = reply("Got it. Anything to fix before I save it?", { created_at: "2026-12-21T19:00:05+00:00" });
  fakeApi({ ...ME, "GET /messages": { status: 200, body: [answer, late, answered, saved] } });
  renderAt("/");

  const list = await screen.findByRole("list", { name: "Conversation" });
  expect(within(list).getAllByText("Sun 20 Dec")).toHaveLength(1);
  expect(within(list).getAllByText("Mon 21 Dec")).toHaveLength(1);
  expect(list.textContent).toMatch(/^Sun 20 DecYou.*All fine today.*Saved\. Thank you!Mon 21 DecYou.*Bloated after dinner.*Got it/);
  // The lines aren't messages.
  expect(items()).toHaveLength(4);
});

test("a run of messages from one side says who and when once, and still says it to screen readers", async () => {
  // In India: 8:30pm, 8:31pm, 8:33pm (a run of two), 8:40pm (too long after), then the next day.
  const mine = message({ body: "All fine today", created_at: "2026-12-20T15:00:00+00:00", log_date: "2026-12-20" });
  const gotIt = reply("Got it.", { created_at: "2026-12-20T15:01:00+00:00", log_date: "2026-12-20" });
  const saved = reply("Saved. Thank you!", { created_at: "2026-12-20T15:03:00+00:00", log_date: "2026-12-20" });
  const later = reply("Later reply.", { created_at: "2026-12-20T15:10:00+00:00", log_date: "2026-12-20" });
  const nextDay = reply("Next day's reply.", { created_at: "2026-12-20T15:11:00+00:00", log_date: "2026-12-21" });
  fakeApi({ ...ME, "GET /messages": { status: 200, body: [nextDay, later, saved, gotIt, mine] } });
  renderAt("/");
  await screen.findByText("All fine today");
  const shown = (who: string) => !conversation().getByText(who).classList.contains("visually-hidden");

  expect(shown("You · 8:30 pm")).toBe(true);
  expect(shown("Nudge · 8:31 pm")).toBe(true);
  expect(shown("Nudge · 8:33 pm")).toBe(false);
  expect(shown("Nudge · 8:40 pm")).toBe(true);
  expect(shown("Nudge · 8:41 pm")).toBe(true);
});

test("earlier messages load before the first one shown", async () => {
  const page = Array.from({ length: 50 }, (_, n) =>
    message({ created_at: `2026-12-21T10:${String(59 - n).padStart(2, "0")}:00+00:00` }),
  );
  const older = message({ body: "An older one", created_at: "2026-12-01T10:00:00+00:00" });
  const calls = fakeApi({
    ...ME,
    "GET /messages": { status: 200, body: page },
    "GET /messages?before=2026-12-21T10%3A10%3A00%2B00%3A00": { status: 200, body: [older] },
  });
  renderAt("/");

  await userEvent.click(await screen.findByRole("button", { name: "Show earlier messages" }));

  expect(await screen.findByText("An older one")).toBeDefined();
  expect(items()[0]).toContain("An older one");
  expect(items()).toHaveLength(51);
  // Fewer than a page came back: there's nothing earlier.
  expect(screen.queryByRole("button", { name: "Show earlier messages" })).toBeNull();
  expect(calls.at(-1)?.path).toBe("/messages?before=2026-12-21T10%3A10%3A00%2B00%3A00");
});

test("with less than a page, there's nothing earlier to show", async () => {
  fakeApi({ ...ME, "GET /messages": { status: 200, body: [message()] } });
  renderAt("/");

  await screen.findByRole("list", { name: "Conversation" });
  expect(screen.queryByRole("button", { name: "Show earlier messages" })).toBeNull();
});

test("a sent message shows while it's read, then the answer replaces it", async () => {
  fakeApi({ ...ME, "GET /messages": { status: 200, body: [] } });
  let answer: (response: Response) => void = () => {};
  renderAt("/");
  await screen.findByText(/No messages yet/);
  const sentBack = message({ body: "Rajma chawal for lunch, bloated after", status: "pending" });
  vi.stubGlobal("fetch", vi.fn(() => new Promise<Response>((resolve) => { answer = resolve; })));

  await type("Rajma chawal for lunch, bloated after");
  await userEvent.click(sendButton());

  expect(screen.getByRole("status").textContent).toBe("Reading your message…");
  // Nudge's side reads, in a bubble of its own after the message.
  expect(items()).toEqual(["YouRajma chawal for lunch, bloated after", "Reading your message…"]);
  expect(conversation().getByRole("status").closest("li")?.classList.contains("from-nudge")).toBe(true);
  expect(sendButton()).toHaveProperty("disabled", true);

  answer(new Response(JSON.stringify({ message: sentBack, reply: reply("Got it. Anything to fix before I save it?") }), { status: 201 }));

  expect(await screen.findByText("Got it. Anything to fix before I save it?")).toBeDefined();
  expect(items()).toHaveLength(2);
  expect(screen.queryByRole("status")).toBeNull();
  expect(box()).toHaveProperty("value", "");
});

test("what's sent is exactly what was typed", async () => {
  const calls = fakeApi({
    ...ME,
    "GET /messages": { status: 200, body: [] },
    "POST /messages": { status: 201, body: { message: message(), reply: reply("Got it.") } },
  });
  renderAt("/");
  await screen.findByText(/No messages yet/);

  await type("  thoda bloating, energy 3  ");
  await userEvent.click(sendButton());

  await screen.findByText("Got it.");
  expect(calls.find((c) => c.method === "POST")?.body).toEqual({ text: "  thoda bloating, energy 3  " });
});

test("the box says what to write, and Enter makes a new line rather than sending", async () => {
  const calls = fakeApi({ ...ME, "GET /messages": { status: 200, body: [] } });
  renderAt("/");
  await screen.findByText(/No messages yet/);

  expect(box().getAttribute("placeholder")).toBe(HINT);
  await type("Lunch mein dal chawal{Enter}Thoda bloating");

  expect(box()).toHaveProperty("value", "Lunch mein dal chawal\nThoda bloating");
  expect(calls.some((c) => c.method === "POST")).toBe(false);
});

test("an empty box can't be sent, and the box holds at most what the API takes", async () => {
  fakeApi({ ...ME, "GET /messages": { status: 200, body: [] } });
  renderAt("/");
  await screen.findByText(/No messages yet/);

  expect(sendButton()).toHaveProperty("disabled", true);
  await type("   ");
  expect(sendButton()).toHaveProperty("disabled", true);
  expect(box().getAttribute("maxlength")).toBe(String(MAX_LENGTH));
});

test("over the daily limit, nothing is saved and the words stay in the box", async () => {
  const calls = fakeApi({
    ...ME,
    "GET /messages": { status: 200, body: [] },
    "POST /messages": { status: 429, body: { detail: "That's a lot of messages for one day. Please try again tomorrow." } },
  });
  renderAt("/");
  await screen.findByText(/No messages yet/);

  await type("One more thing");
  const loads = () => calls.filter((c) => c.method === "GET" && c.path === "/messages").length;
  const loadsBefore = loads();
  await userEvent.click(sendButton());

  expect(await screen.findByRole("alert")).toHaveProperty("textContent", TOO_MANY);
  expect(box()).toHaveProperty("value", "One more thing");
  expect(loads()).toBe(loadsBefore);  // nothing new to show, so no reload
  expect(screen.getByText(/No messages yet/)).toBeDefined();
});

test("when messages can't be read, the saved message shows and the box is free", async () => {
  const saved = message({ body: "Headache since morning" });
  fakeApi({ ...ME, "GET /messages": { status: 200, body: [] } });
  renderAt("/");
  await screen.findByText(/No messages yet/);
  await type("Headache since morning");
  fakeApi({
    ...ME,
    "GET /messages": { status: 200, body: [saved] },
    "POST /messages": { status: 503, body: { detail: "Drafting isn't available right now. Your message is saved." } },
  });

  await userEvent.click(sendButton());

  expect(await screen.findByRole("alert")).toHaveProperty("textContent", CANT_READ);
  expect(await screen.findByText("Headache since morning")).toBeDefined();
  expect(box()).toHaveProperty("value", "");
});

test("if sending fails some other way, it says to check before sending again", async () => {
  fakeApi({ ...ME, "GET /messages": { status: 200, body: [] } });
  renderAt("/");
  await screen.findByText(/No messages yet/);
  await type("Gas after chai");
  // The connection dropped after the message was saved: the reload shows it.
  fakeApi({ ...ME, "GET /messages": { status: 200, body: [message({ body: "Gas after chai" })] }, "POST /messages": "offline" });

  await userEvent.click(sendButton());

  expect(await screen.findByRole("list", { name: "Conversation" })).toBeDefined();
  expect(items()[0]).toContain("Gas after chai");

  expect(await screen.findByRole("alert")).toHaveProperty(
    "textContent",
    `Couldn't reach Nudge. Check your connection and try again. ${CHECK_FIRST}`,
  );
  expect(box()).toHaveProperty("value", "Gas after chai");
  expect(sendButton()).toHaveProperty("disabled", false);
});

test("if the conversation can't load, it can be tried again", async () => {
  fakeApi({ ...ME, "GET /messages": "offline" });
  renderAt("/");

  expect(await screen.findByRole("alert")).toHaveProperty(
    "textContent",
    "Couldn't reach Nudge. Check your connection and try again.",
  );
  fakeApi({ ...ME, "GET /messages": { status: 200, body: [message({ body: "Back again" })] } });
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));

  expect(await screen.findByText("Back again")).toBeDefined();
});
