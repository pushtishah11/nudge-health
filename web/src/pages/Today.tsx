// Today: the conversation with Nudge, and the box to write in.
//
// A message is read by the AI, which takes a few seconds, so it shows right
// away with "Reading your message…" and is swapped for the real one when the
// answer comes. Every outcome a send can have is handled here.
import { Fragment, useEffect, useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from "react";

import { getCatalog, namesFrom, type Catalog, type Names } from "../api/catalog";
import { ApiError } from "../api/client";
import { listMedications, type Medication } from "../api/medications";
import { listMessages, PAGE_SIZE, sendMessage, type Confirmed, type Draft, type Message } from "../api/messages";
import { clockTime, dayName } from "../dates";
import { errorText } from "../errors";
import { useSignedIn } from "../SignedIn";
import { DraftCard } from "./DraftCard";

export const MAX_LENGTH = 2000; // as the API
export const TOO_MANY = "That's a lot of messages for one day. Please try again tomorrow.";
export const CANT_READ =
  "Your message is saved, but Nudge can't read messages right now, so there's nothing to check yet.";
export const CHECK_FIRST = "Check the conversation above before sending again, in case it was saved.";
export const HINT = "Tell Nudge how today went";

type Loaded = { messages: Message[]; hasEarlier: boolean; catalog: Catalog; names: Names; medicines: Medication[] };

export function Today() {
  const { user } = useSignedIn();
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [loadFailed, setLoadFailed] = useState<string | null>(null);
  const [text, setText] = useState("");
  // The message being read, shown until the answer replaces it.
  const [reading, setReading] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLTextAreaElement>(null);

  // The box grows with what's typed, up to the height the stylesheet allows,
  // and shrinks back once it's sent. Measured before the browser paints, so
  // it never flickers at the wrong height.
  useLayoutEffect(() => {
    const textarea = box.current;
    if (!textarea) return;
    textarea.style.height = "auto";
    if (textarea.scrollHeight > 0) textarea.style.height = `${textarea.scrollHeight}px`;
  }, [text, loaded]);

  async function loadLatest() {
    setLoadFailed(null);
    try {
      // The catalog gives symptoms and meal tags their names on the cards, and
      // the person's medicines are what a dose can be saved against.
      const [newestFirst, catalog, medicines] = await Promise.all([listMessages(), getCatalog(), listMedications()]);
      setLoaded({
        messages: newestFirst.reverse(),
        hasEarlier: newestFirst.length === PAGE_SIZE,
        catalog,
        names: namesFrom(catalog),
        medicines,
      });
    } catch (failure) {
      setLoadFailed(errorText(failure));
    }
  }
  useEffect(() => {
    void loadLatest();
  }, []);

  async function showEarlier() {
    if (!loaded) return;
    try {
      const older = await listMessages(loaded.messages[0]?.created_at);
      setLoaded({ ...loaded, messages: [...older.reverse(), ...loaded.messages], hasEarlier: older.length === PAGE_SIZE });
    } catch (failure) {
      setNotice(errorText(failure));
    }
  }

  async function send(event: FormEvent) {
    event.preventDefault();
    const sending = text;
    setReading(sending);
    setNotice(null);
    try {
      const sent = await sendMessage(sending);
      setText("");
      setLoaded((now) => now && { ...now, messages: [...now.messages, sent.message, sent.reply] });
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 429) {
        // Nothing was saved: the words stay in the box for later.
        setNotice(TOO_MANY);
      } else if (failure instanceof ApiError && failure.status === 503) {
        // Saved without a draft: show it, and the box is free again.
        setText("");
        setNotice(CANT_READ);
        await loadLatest();
      } else {
        // It may or may not have been saved before things went wrong.
        setNotice(`${errorText(failure)} ${CHECK_FIRST}`);
        await loadLatest();
      }
    } finally {
      setReading(null);
    }
  }

  // Saved: the message as the API has it now, and Nudge's reply after it.
  function confirmed({ message, reply }: Confirmed) {
    setLoaded((now) => now && { ...now, messages: [...now.messages.map((m) => (m.id === message.id ? message : m)), reply] });
  }

  function discarded(id: string) {
    setLoaded(
      (now) =>
        now && {
          ...now,
          messages: now.messages.map((m) => (m.id === id ? { ...m, status: "discarded", not_mentioned: null } : m)),
        },
    );
  }

  useEffect(() => {
    end.current?.scrollIntoView?.({ block: "end" });
  }, [loaded, reading]);

  if (loadFailed) {
    return (
      <main>
        <h1>Today</h1>
        <p role="alert">{loadFailed}</p>
        <button type="button" onClick={loadLatest}>
          Try again
        </button>
      </main>
    );
  }
  if (!loaded) {
    return (
      <main>
        <h1>Today</h1>
        <p role="status">Loading…</p>
      </main>
    );
  }

  return (
    <main>
      <h1>Today</h1>
      {loaded.hasEarlier && (
        <button type="button" onClick={showEarlier}>
          Show earlier messages
        </button>
      )}
      {loaded.messages.length === 0 && !reading ? (
        <p className="empty">
          No messages yet. Tell Nudge how today went: what you ate, how you felt, anything else.
        </p>
      ) : (
        <ol className="conversation" aria-label="Conversation">
          {loaded.messages.map((message, n) => (
            <Fragment key={message.id}>
              {/* A line wherever the day changes: the day the messages count for. */}
              {message.log_date !== loaded.messages[n - 1]?.log_date && (
                <li className="day" role="presentation">
                  {dayName(message.log_date)}
                </li>
              )}
              <MessageItem
                message={message}
                timezone={user.timezone}
                continues={continuesRun(message, loaded.messages[n - 1])}
              >
                {message.status === "pending" && message.draft && (
                  <DraftCard
                    message={message as Message & { draft: Draft }}
                    catalog={loaded.catalog}
                    names={loaded.names}
                    medicines={loaded.medicines}
                    onConfirmed={confirmed}
                    onDiscarded={discarded}
                    onStale={loadLatest}
                  />
                )}
              </MessageItem>
            </Fragment>
          ))}
          {reading !== null && (
            <>
              <li className="from-you">
                <p className="who">You</p>
                <p className="body">{reading}</p>
              </li>
              {/* Nudge's side while it reads: three dots to see, and the
                  words for screen readers. */}
              <li className="from-nudge reading">
                <span className="dots" aria-hidden="true">
                  <span />
                  <span />
                  <span />
                </span>
                <p role="status" className="visually-hidden">
                  Reading your message…
                </p>
              </li>
            </>
          )}
        </ol>
      )}
      {/* Scrolled to after each message, clear of the send box below. */}
      <div ref={end} className="end" />

      {/* One rounded bar, as in a chat, with Send inside it. Enter makes a new
          line, as it always has: a long message isn't sent halfway through. */}
      <form onSubmit={send} className="send">
        <div className="composer">
          <label>
            <span className="visually-hidden">Your message</span>
            <textarea
              ref={box}
              value={text}
              maxLength={MAX_LENGTH}
              rows={1}
              placeholder={HINT}
              onChange={(event) => setText(event.target.value)}
            />
          </label>
          <button type="submit" disabled={reading !== null || text.trim() === ""}>
            Send
          </button>
        </div>
      </form>
      {notice && <p role="alert">{notice}</p>}
    </main>
  );
}

// Messages from one side a few minutes apart read as one run, as in any
// chat: only the first says who and when. The rest still say it to screen
// readers, which can't see where a run starts.
export const RUN_MINUTES = 5;

function continuesRun(message: Message, before: Message | undefined): boolean {
  if (!before || before.direction !== message.direction || before.log_date !== message.log_date) return false;
  const apart = Date.parse(message.created_at) - Date.parse(before.created_at);
  return apart >= 0 && apart <= RUN_MINUTES * 60_000;
}

type ItemProps = { message: Message; timezone: string; continues: boolean; children?: ReactNode };

function MessageItem({ message, timezone, continues, children }: ItemProps) {
  const fromYou = message.direction === "inbound";
  return (
    <li className={`${fromYou ? "from-you" : "from-nudge"}${continues ? " continues" : ""}`}>
      <p className={continues ? "who visually-hidden" : "who"}>
        {/* Which day it counts for is the line above it: a 12:30am message is under the day before. */}
        {fromYou ? "You" : "Nudge"} · {clockTime(message.created_at, timezone)}
      </p>
      <p className="body">{message.body}</p>
      {fromYou && message.status && message.status !== "pending" && (
        <p className="draft-status">{DRAFT_STATUS[message.status]}</p>
      )}
      {children}
    </li>
  );
}

const DRAFT_STATUS: Record<string, string> = {
  confirmed: "Saved.",
  discarded: "Not saved.",
};
