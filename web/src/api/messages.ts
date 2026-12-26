// In-app chat: the routes in app/api/messages.py.
import { request, type Schemas } from "./client";

export type Message = Schemas["MessageOut"];
export type Sent = Schemas["SentOut"];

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
