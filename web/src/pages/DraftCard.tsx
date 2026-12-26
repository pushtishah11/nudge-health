// What a pending draft will save, checked by the person before it is.
//
// Two things are shown on purpose before the buttons: the tracked symptoms
// the message didn't mention (saving counts them as not there that day), and
// the bits of the message that couldn't be placed (they won't be saved), so
// nothing changes in someone's data without them seeing it.
import { useState } from "react";

import type { Names } from "../api/catalog";
import { ApiError } from "../api/client";
import { confirmDraft, discardDraft, type Confirmed, type Draft, type Message } from "../api/messages";
import { dayName } from "../dates";
import { bowelLines, dayLines, isEmpty, mealLines, symptomLines } from "../draftText";
import { errorText } from "../errors";

export const CANT_SAVE = "This draft can't be saved as it is. Discard it, or send a new message.";

type Props = {
  message: Message & { draft: Draft };
  names: Names;
  onConfirmed: (confirmed: Confirmed) => void;
  onDiscarded: (id: string) => void;
  // The draft was saved or thrown away elsewhere (another tab): reload.
  onStale: () => void;
};

export function DraftCard({ message, names, onConfirmed, onDiscarded, onStale }: Props) {
  const { draft } = message;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function act(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (failure) {
      setBusy(false);
      if (failure instanceof ApiError && (failure.status === 404 || failure.status === 409)) {
        onStale();
      } else if (failure instanceof ApiError && failure.status === 422) {
        setError(CANT_SAVE);
      } else {
        setError(errorText(failure));
      }
    }
  }

  const groups: [string, string[]][] = [
    ["The day", dayLines(draft)],
    ["Symptoms", symptomLines(draft, names)],
    ["Meals", mealLines(draft, names)],
    ["Bowel movements", bowelLines(draft)],
  ];
  const notMentioned = message.not_mentioned ?? [];
  const unclear = draft.unclear ?? [];

  return (
    <section className="draft" aria-label={`Draft for ${dayName(message.log_date)}`}>
      <h2>Here's what I'll save for {dayName(message.log_date)}</h2>
      {isEmpty(draft) ? (
        <p>Nothing to log, just a check-in for that day.</p>
      ) : (
        groups
          .filter(([, lines]) => lines.length > 0)
          .map(([title, lines]) => (
            <div key={title}>
              <h3>{title}</h3>
              <ul>
                {lines.map((line, n) => (
                  <li key={n}>{line}</li>
                ))}
              </ul>
            </div>
          ))
      )}
      {notMentioned.length > 0 && (
        <p>Not mentioned, so they'll count as not there that day: {notMentioned.map(names.symptom).join(", ")}.</p>
      )}
      {unclear.length > 0 && (
        <div>
          <p>I couldn't place these, so they won't be saved:</p>
          <ul>
            {unclear.map((line, n) => (
              <li key={n}>{line}</li>
            ))}
          </ul>
        </div>
      )}
      <div className="actions">
        <button type="button" disabled={busy} onClick={() => act(async () => onConfirmed(await confirmDraft(message.id)))}>
          Save
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={() =>
            act(async () => {
              await discardDraft(message.id);
              onDiscarded(message.id);
            })
          }
        >
          Discard
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
    </section>
  );
}
