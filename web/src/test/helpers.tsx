// Shared by the page tests: start the dashboard at an address, with a fake
// API that answers by method and path and records what it was sent.
import { render } from "@testing-library/react";
import { StrictMode } from "react";
import { MemoryRouter, useLocation, useNavigationType } from "react-router";
import { vi } from "vitest";

import { AppRoutes } from "../App";

export type Call = { method: string; path: string; body: unknown };
type Answer = { status: number; body?: unknown } | "offline";

// What the home page (Today) asks for when it opens, for tests that land
// there without being about it: an empty conversation.
export const EMPTY_TODAY: Record<string, Answer> = {
  "GET /messages": { status: 200, body: [] },
  "GET /catalog": { status: 200, body: { core: [], packs: [], meal_tags: [] } },
};

export function fakeApi(answers: Record<string, Answer>) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit) => {
      const path = url.replace(/^\/api/, "");
      const method = init.method ?? "GET";
      calls.push({ method, path, body: init.body ? JSON.parse(init.body as string) : undefined });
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
