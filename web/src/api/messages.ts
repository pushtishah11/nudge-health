// In-app chat: the routes in app/api/messages.py.
import { request, type Schemas } from "./client";

export type Message = Schemas["MessageOut"];
export type Sent = Schemas["SentOut"];
export type Draft = Schemas["Draft-Output"];
export type Confirmed = Schemas["ConfirmedOut"];

// How many come back at a time (the API's default).
export const PAGE_SIZE = 50;

// The conversation, newest first. `before` is the oldest created_at already
// shown, to get the page before it.
export function listMessages(before?: string): Promise<Message[]> {
  const query = before ? `?before=${encodeURIComponent(before)}` : "";
  return request("GET", `/messages${query}`);
}

// Sends a message and waits while it is read: the answer holds the message
// (with its draft, if one was made) and Nudge's reply.
export function sendMessage(text: string): Promise<Sent> {
  return request("POST", "/messages", { text });
}

export type EditedDraft = Schemas["Draft-Input"];

// Saves a pending draft: as it was shown, or with the person's edits and on
// another day. The answer holds the message, now saved, and Nudge's reply
// ("Saved", or the doctor reply if the safety rules see a red flag).
export function confirmDraft(id: string, edits: { draft?: EditedDraft; log_date?: string } = {}): Promise<Confirmed> {
  return request("POST", `/messages/${id}/confirm`, edits);
}

// Throws a pending draft away. Nothing is saved from it.
export function discardDraft(id: string): Promise<void> {
  return request("POST", `/messages/${id}/discard`);
}
