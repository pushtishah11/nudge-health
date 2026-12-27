// Shared by the page tests: start the dashboard at an address, with a fake
// API that answers by method and path and records what it was sent.
import { render } from "@testing-library/react";
import { StrictMode } from "react";
import { MemoryRouter, useLocation, useNavigationType } from "react-router";
import { vi } from "vitest";

import { AppRoutes } from "../App";
import { addDays, dateIn } from "../dates";

// body is the parsed JSON, or, when a file was sent, the file and its type.
export type Call = { method: string; path: string; body: unknown; type?: string };
type Answer = { status: number; body?: unknown } | "offline";

// What the home page (Today) asks for when it opens, for tests that land
// there without being about it: an empty conversation.
export const EMPTY_TODAY: Record<string, Answer> = {
  "GET /messages": { status: 200, body: [] },
  "GET /catalog": { status: 200, body: { core: [], packs: [], meal_tags: [] } },
  "GET /medications": { status: 200, body: [] },
};

// What the doctor page's visits ask for when it opens, for tests that land
// there without being about them: none recorded.
export const NO_VISITS: Record<string, Answer> = {
  "GET /doctor-visits": { status: 200, body: { upcoming: [], past: [] } },
};

// What the doctor page's summary asks for when it opens (the last 90 days in
// the person's zone, as of the real clock), answered with nothing logged.
export function emptySummary(timezone: string): Record<string, Answer> {
  const to = dateIn(timezone);
  const from = addDays(to, -89);
  const nothing = { days_reported: 0, days_by_score: { 1: 0, 2: 0, 3: 0, 4: 0, 5: 0 } };
  const body = {
    start: from, end: to, days_in_range: 90, check_in_days: 0, note: "Made from what I logged in Nudge. Not a diagnosis.",
    symptoms: [], ratings: ["energy", "mood", "stress"].map((name) => ({ name, ...nothing })),
    sleep: { days_reported: 0, middle: null, shortest: null, longest: null },
    bowel: { entries: 0, entries_by_type: {}, type_not_said: 0, no_movement_days: 0 },
    labs: [], medications: [], periods: { periods: [], shortest_gap: null, longest_gap: null },
    red_flags: [], insights: [], questions: [],
  };
  return { [`GET /summary?from=${from}&to=${to}`]: { status: 200, body } };
}

export function fakeApi(answers: Record<string, Answer>) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      const method = init.method ?? "GET";
      const sent = init.body;
      if (sent instanceof Blob) {
        const type = (init.headers as Record<string, string>)["Content-Type"];
        calls.push({ method, path, body: sent, type });
      } else {
        calls.push({ method, path, body: sent ? JSON.parse(sent as string) : undefined });
      }
      const answer = answers[`${method} ${path}`];
      if (answer === undefined) {
        throw new Error(`No fake answer for ${method} ${path}`);
      }
      if (answer === "offline") {
        throw new TypeError("Failed to fetch");
      }
      const body = answer.body === undefined ? null : JSON.stringify(answer.body);
      return new Response(body, { status: answer.status });
    }),
  );
  return calls;
}

// StrictMode, as in development, so effects that would run twice are caught.
export function renderAt(address: string) {
  return render(
    <StrictMode>
      <MemoryRouter initialEntries={[address]}>
        <AppRoutes />
        <Address />
      </MemoryRouter>
    </StrictMode>,
  );
}

// Shows where the page is and how it got there ("PUSH" or "REPLACE"), so a
// test can check, e.g., that a sign-in link's address left the history.
function Address() {
  const { pathname, hash } = useLocation();
  return <span data-testid="address">{`${useNavigationType()} ${pathname}${hash}`}</span>;
}
