// Doctor visits: a record of appointments, those booked and those had. The
// split between them is the API's (a visit today is still to come), so the
// summary's "since my last visit" agrees with this list. A booked visit is
// only a record: nothing here reminds anyone of it. Notes are shown as
// typed, and never go on the summary.
import { useEffect, useState, type FormEvent } from "react";

import { ApiError } from "../api/client";
import {
  addVisit,
  deleteVisit,
  editVisit,
  listVisits,
  MAX_NOTES,
  MOST_DAYS_AHEAD,
  type Visit,
  type VisitIn,
  type Visits as VisitsData,
} from "../api/visits";
import { addDays, dateIn, dayWithYear } from "../dates";
import { errorText } from "../errors";
import { useSignedIn } from "../SignedIn";

export const ABOUT =
  "A record of your appointments, ones you've had and ones you've booked. Nudge doesn't send reminders. " +
  "Notes stay here: they aren't printed on your summary.";
export const NONE_YET = "No visits recorded yet.";
export const NO_DAY = "Choose the day of the visit.";
export const TOO_FAR_AHEAD = "A visit can be booked at most a year ahead.";
export const CANT_SAVE = "That visit couldn't be saved. Check it and try again.";

type Form = { visit?: Visit } | null;

// `onLoaded` is told the visits each time they're loaded, since the summary
// can start from the last one had.
export function Visits({ onLoaded }: { onLoaded: (visits: VisitsData) => void }) {
  const { user } = useSignedIn();
  const today = dateIn(user.timezone);
  const [visits, setVisits] = useState<VisitsData | null>(null);
  const [loadFailed, setLoadFailed] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // The form that's open: a new visit, or the one being edited.
  const [form, setForm] = useState<Form>(null);
  const [saveProblem, setSaveProblem] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const [problem, setProblem] = useState<{ id: string; message: string } | null>(null);

  async function load() {
    setLoadFailed(null);
    try {
      const loaded = await listVisits();
      setVisits(loaded);
      onLoaded(loaded);
    } catch (failure) {
      setLoadFailed(errorText(failure));
    }
  }
  useEffect(() => {
    void load();
  }, []);

  function open(next: Form) {
    setForm(next);
    setSaveProblem(null);
    setDeleting(null);
    setProblem(null);
  }

  // After a save the list is loaded again, so which visits are still to
  // come, and their order, are always the API's. A visit that's gone
  // (deleted in another tab) means the page is out of date, so it's loaded
  // again too.
  async function save(id: string | undefined, body: VisitIn) {
    setBusy(true);
    setSaveProblem(null);
    try {
      if (id) {
        await editVisit(id, body);
      } else {
        await addVisit(body);
      }
      setForm(null);
      await load();
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 404) {
        setForm(null);
        await load();
      } else if (failure instanceof ApiError && failure.status === 422) {
        setSaveProblem(CANT_SAVE);
      } else {
        setSaveProblem(errorText(failure));
      }
    } finally {
      setBusy(false);
    }
  }

  async function remove(id: string) {
    setBusy(true);
    setProblem(null);
    try {
      await deleteVisit(id);
      setDeleting(null);
      await load();
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 404) {
        await load();
      } else {
        setProblem({ id, message: errorText(failure) });
      }
    } finally {
      setBusy(false);
    }
  }

  function visitItem(visit: Visit) {
    const day = dayWithYear(visit.visit_date);
    if (form?.visit?.id === visit.id) {
      return (
        <li key={visit.id}>
          <VisitForm
            visit={visit}
            today={today}
            busy={busy}
            saveProblem={saveProblem}
            onSave={(next) => save(visit.id, next)}
            onCancel={() => open(null)}
          />
        </li>
      );
    }
    return (
      <li key={visit.id}>
        <p className="visit-day">{visit.visit_date === today ? `Today, ${day}` : day}</p>
        {visit.notes && <p className="notes">{visit.notes}</p>}
        {deleting === visit.id ? (
          <>
            <p>Delete the visit on {day}?</p>
            <div className="actions">
              <button type="button" disabled={busy} onClick={() => remove(visit.id)}>
                Delete
              </button>
              <button type="button" disabled={busy} onClick={() => setDeleting(null)}>
                Keep
              </button>
            </div>
          </>
        ) : (
          <div className="actions">
            <button className="plain" type="button" disabled={busy} onClick={() => open({ visit })}>
              Edit
            </button>
            <button className="plain"
              type="button"
              disabled={busy}
              onClick={() => {
                open(null);
                setDeleting(visit.id);
              }}
            >
              Delete
            </button>
          </div>
        )}
        {problem?.id === visit.id && <p role="alert">{problem.message}</p>}
      </li>
    );
  }

  let body;
  if (loadFailed) {
    body = (
      <>
        <p role="alert">{loadFailed}</p>
        <button type="button" onClick={load}>
          Try again
        </button>
      </>
    );
  } else if (!visits) {
    body = <p role="status">Loading…</p>;
  } else {
    body = (
      <>
        {visits.upcoming.length === 0 && visits.past.length === 0 && <p>{NONE_YET}</p>}
        {visits.upcoming.length > 0 && (
          <>
            <h3>Coming up</h3>
            <ul aria-label="Coming up" className="visits">
              {visits.upcoming.map(visitItem)}
            </ul>
          </>
        )}
        {visits.past.length > 0 && (
          <>
            <h3>Had</h3>
            <ul aria-label="Had" className="visits">
              {visits.past.map(visitItem)}
            </ul>
          </>
        )}
        {form && !form.visit ? (
          <VisitForm
            today={today}
            busy={busy}
            saveProblem={saveProblem}
            onSave={(next) => save(undefined, next)}
            onCancel={() => open(null)}
          />
        ) : (
          <button type="button" onClick={() => open({})}>
            Record a visit
          </button>
        )}
      </>
    );
  }

  return (
    <section aria-labelledby="visits">
      <h2 id="visits">Visits</h2>
      <p>{ABOUT}</p>
      {body}
    </section>
  );
}

type FormProps = {
  // The visit being edited, or none for a new one.
  visit?: Visit;
  today: string;
  busy: boolean;
  saveProblem: string | null;
  onSave: (visit: VisitIn) => void;
  onCancel: () => void;
};

// Problems are checked here, in the page's own words, before anything is
// sent; the API checks everything again.
function VisitForm({ visit, today, busy, saveProblem, onSave, onCancel }: FormProps) {
  const latest = addDays(today, MOST_DAYS_AHEAD);
  const [day, setDay] = useState(visit?.visit_date ?? "");
  const [notes, setNotes] = useState(visit?.notes ?? "");
  const [problem, setProblem] = useState<string | null>(null);

  function save(event: FormEvent) {
    event.preventDefault();
    let wrong: string | null = null;
    if (!day) wrong = NO_DAY;
    else if (day > latest) wrong = TOO_FAR_AHEAD;
    setProblem(wrong);
    if (!wrong) onSave({ visit_date: day, notes: notes.trim() || null });
  }

  const title = visit ? "Edit this visit" : "Record a visit";
  return (
    // The browser's own checks are off so every problem is said in the same
    // words; max still keeps days too far ahead out of the date picker.
    <form onSubmit={save} aria-label={title} className="visit-form" noValidate>
      <h3>{title}</h3>
      <label>
        Day
        <input type="date" max={latest} value={day} onChange={(e) => setDay(e.target.value)} />
      </label>
      <label>
        Notes (optional, only for you)
        <textarea maxLength={MAX_NOTES} value={notes} onChange={(e) => setNotes(e.target.value)} />
      </label>
      {(problem ?? saveProblem) && <p role="alert">{problem ?? saveProblem}</p>}
      <div className="actions">
        <button type="submit" disabled={busy}>
          Save
        </button>
        <button type="button" disabled={busy} onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}
