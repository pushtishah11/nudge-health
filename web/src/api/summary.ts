// The doctor summary: the routes in app/api/summary.py. The JSON says
// whether a range works and how complete it is; the printable page is the
// summary itself, built by the API from the same numbers.
import { API_BASE, request, type Schemas } from "./client";

export type Summary = Schemas["Summary"];

// As the API: 90 days by default, at most a year with a leap day.
export const DEFAULT_DAYS = 90;
export const MAX_DAYS = 366;

const range = (from: string, to: string) => `from=${from}&to=${to}`;

export function getSummary(from: string, to: string): Promise<Summary> {
  return request("GET", `/summary?${range(from, to)}`);
}

// The page to print or save as a PDF, for the same range.
export function printAddress(from: string, to: string): string {
  return `${API_BASE}/summary/print?${range(from, to)}`;
}
