// Possible patterns: the routes in app/api/insights.py. Reading them
// recounts them, so the numbers are always current.
import type { Question } from "./questions";
import { request, requestWithStatus, type Schemas } from "./client";

export type Insight = Schemas["InsightOut"];

// Shown, biggest difference first. Hidden ones are left out.
export function listInsights(): Promise<Insight[]> {
  return request("GET", "/insights");
}

// Stops showing it, for good, even if the pattern comes back.
export function hideInsight(id: string): Promise<void> {
  return request("POST", `/insights/${id}/dismiss`);
}

// Adds it to the doctor questions, worded as a question. `added` is false
// when it was already there and not yet asked: that question comes back.
export async function askDoctor(id: string): Promise<{ question: Question; added: boolean }> {
  const { status, body } = await requestWithStatus<Question>("POST", `/insights/${id}/question`);
  return { question: body, added: status === 201 };
}
