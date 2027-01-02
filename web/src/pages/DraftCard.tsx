// What a pending draft will save, checked by the person before it is.
//
// Two things are shown on purpose before the buttons: the tracked symptoms
// the message didn't mention (saving counts them as not there that day), and
// the bits of the message that couldn't be placed (they won't be saved), so
// nothing changes in someone's data without them seeing it.
import { useState } from "react";

import type { Catalog, Names } from "../api/catalog";
import { ApiError } from "../api/client";
import type { Medication } from "../api/medications";
import { confirmDraft, discardDraft, type Confirmed, type Draft, type Message } from "../api/messages";
import { dateIn, dayName } from "../dates";
import {
  activityLines,
  bowelLines,
  dayLines,
  doseLines,
  doseMedicine,
  isEmpty,
  mealLines,
  periodLines,
  symptomLines,
} from "../draftText";
import { errorText } from "../errors";
import { useSignedIn } from "../SignedIn";
import { DraftEditor } from "./DraftEditor";

export const CANT_SAVE = "This draft can't be saved as it is. Edit it, or discard it.";
export const CANT_SAVE_EDITED = "Some of this couldn't be saved. Check it and try again.";
// A period that overlaps one already recorded, or ends one that isn't going,
// is refused too, and that's the one the person can't see from the draft.
export const CANT_SAVE_PERIOD =
  "This draft can't be saved as it is. The period in it may not fit the ones you've recorded: check your " +
  "Periods page, then edit or discard this.";
export const CANT_SAVE_EDITED_PERIOD =
  "Some of this couldn't be saved. The period may not fit the ones you've recorded: check your Periods page " +
  "and try again.";

// A dose is only saved against one of the person's own medicines, and the
// card can't choose one for them.
export const NOT_MATCHED =
  "I couldn't tell which of your medicines a dose was. Use Edit to choose it. If it isn't in your list, add it " +
  "on your Medicines page first.";
export const CHOOSE_FIRST = "Choose which medicine each dose was before saving: use Edit.";

type Props = {
  message: Message & { draft: Draft };
  catalog: Catalog;
  names: Names;
  medicines: Medication[];
  onConfirmed: (confirmed: Confirmed) => void;
  onDiscarded: (id: string) => void;
  // The draft was saved or thrown away elsewhere (another tab): reload.
  onStale: () => void;
};

export function DraftCard({ message, catalog, names, medicines, onConfirmed, onDiscarded, onStale }: Props) {
  const { draft } = message;
  const { user } = useSignedIn();
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // `period`: whether what's being saved says a period started or ended.
  async function act(action: () => Promise<void>, period = false) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (failure) {
      setBusy(false);
      if (failure instanceof ApiError && (failure.status === 404 || failure.status === 409)) {
        onStale();
      } else if (failure instanceof ApiError && failure.status === 422) {
        if (editing) setError(period ? CANT_SAVE_EDITED_PERIOD : CANT_SAVE_EDITED);
        else setError(period ? CANT_SAVE_PERIOD : CANT_SAVE);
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
    ["Activity", activityLines(draft)],
    ["Medicines", doseLines(draft, medicines)],
    ["Period", periodLines(draft)],
  ];
  const notMentioned = message.not_mentioned ?? [];
  const unclear = draft.unclear ?? [];
  const unmatched = (draft.doses ?? []).some((dose) => !doseMedicine(dose, medicines));

  if (editing) {
    return (
      <section className="draft" aria-label={`Draft for ${dayName(message.log_date)}`}>
        <h2>Fix anything that's wrong, then save</h2>
        <DraftEditor
          draft={draft}
          logDate={message.log_date}
          latestDay={dateIn(user.timezone)}
          catalog={catalog}
          names={names}
          medicines={medicines}
          busy={busy}
          onSave={(edited, logDate) =>
            act(
              async () => onConfirmed(await confirmDraft(message.id, { draft: edited, log_date: logDate })),
              Boolean(edited.period),
            )
          }
          onCancel={() => {
            setEditing(false);
            setError(null);
          }}
        />
        {error && <p role="alert">{error}</p>}
      </section>
    );
  }

  return (
    <section className="draft" aria-label={`Draft for ${dayName(message.log_date)}`}>
      <h2>Here's what I'll save for {dayName(message.log_date)}</h2>
      {isEmpty(draft) ? (
        <p>Nothing to log, just a check-in for that day.</p>
      ) : (
        // Each part is a row: what it is, then what will be saved for it.
        <div className="draft-groups">
          {groups
            .filter(([, lines]) => lines.length > 0)
            .map(([title, lines]) => (
              <div key={title} className="draft-group">
                <h3>{title}</h3>
                <ul>
                  {lines.map((line, n) => (
                    <li key={n}>{line}</li>
                  ))}
                </ul>
              </div>
            ))}
        </div>
      )}
      {/* What saving does beyond the rows above, set apart so it's read. */}
      {unmatched && <p className="draft-note">{NOT_MATCHED}</p>}
      {notMentioned.length > 0 && (
        <p className="draft-note">
          Not mentioned, so they'll count as not there that day: {notMentioned.map(names.symptom).join(", ")}.
        </p>
      )}
      {unclear.length > 0 && (
        <div className="draft-note">
          <p>I couldn't place these, so they won't be saved:</p>
          <ul>
            {unclear.map((line, n) => (
              <li key={n}>{line}</li>
            ))}
          </ul>
        </div>
      )}
      <div className="actions">
        <button
          type="button"
          className="primary"
          disabled={busy}
          onClick={() =>
            unmatched
              ? setError(CHOOSE_FIRST)
              : act(async () => onConfirmed(await confirmDraft(message.id)), Boolean(draft.period))
          }
        >
          Save
        </button>
        <button type="button" disabled={busy} onClick={() => setEditing(true)}>
          Edit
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
