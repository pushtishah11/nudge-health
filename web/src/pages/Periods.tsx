// Periods: a record of the days, newest first. Each shows how many days it
// lasted and how many days after the start of the one recorded before it,
// as the API counts them (app/periods.py), so the summary and this page
// can't disagree. Nothing here predicts a period, or says one is late,
// regular or irregular, and there are no averages.
import { useEffect, useState, type FormEvent } from "react";

import { ApiError } from "../api/client";
import { addPeriod, deletePeriod, editPeriod, listPeriods, type Period, type PeriodIn } from "../api/periods";
import { dateIn, dayWithYear } from "../dates";
import { errorText } from "../errors";
import { useSignedIn } from "../SignedIn";

export const ABOUT =
  "If you get periods, you can record them here. This is only a record of the days you had one: Nudge never " +
  "predicts a period or says whether one is late or regular.";
export const NONE_YET = "No periods recorded yet.";
export const NO_START = "Choose the day it started.";
export const AFTER_TODAY = "A period can't start or end after today.";
export const ENDS_BEFORE = "The last day can't be before the first.";
// What the API refusing a checked period can only mean.
export const OVERLAPS = "That overlaps a period you've already recorded. Check the dates and try again.";

const days = (n: number) => (n === 1 ? "1 day" : `${n} days`);

// "5 days", or "Still going: 3 days so far".
export function lengthText(period: Period): string {
  return period.end_date ? days(period.days) : `Still going: ${days(period.days)} so far`;
}

// Only recorded periods count, so a missed one makes this longer.
export const afterPreviousText = (n: number) => `Started ${days(n)} after the one recorded before it.`;

type Form = { period?: Period } | null;

export function Periods() {
  const { user } = useSignedIn();
  const today = dateIn(user.timezone);
  const [periods, setPeriods] = useState<Period[] | null>(null);
  const [loadFailed, setLoadFailed] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // The form that's open: a new period, or the one being edited.
  const [form, setForm] = useState<Form>(null);
  const [saveProblem, setSaveProblem] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const [problem, setProblem] = useState<{ id: string; message: string } | null>(null);

  async function load() {
    setLoadFailed(null);
    try {
      setPeriods(await listPeriods());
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

  // After a save the list is loaded again, so the order and the counts are
  // always the API's. A period that's gone (deleted in another tab) means
  // the page is out of date, so it's loaded again too.
  async function save(id: string | undefined, body: PeriodIn, problemFor: (message: string) => void) {
    setBusy(true);
    try {
      if (id) {
        await editPeriod(id, body);
      } else {
        await addPeriod(body);
      }
      setForm(null);
      await load();
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 404) {
        await load();
      } else if (failure instanceof ApiError && failure.status === 422) {
        problemFor(OVERLAPS);
      } else {
        problemFor(errorText(failure));
      }
    } finally {
      setBusy(false);
    }
  }

  async function remove(id: string) {
    setBusy(true);
    setProblem(null);
    try {
      await deletePeriod(id);
      setPeriods((now) => now && now.filter((period) => period.id !== id));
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
  } else if (!periods) {
    body = <p role="status">Loading…</p>;
  } else {
    const formFor = (period?: Period) => (
      <PeriodForm
        period={period}
        today={today}
        busy={busy}
        saveProblem={saveProblem}
        onSave={(next) => {
          setSaveProblem(null);
          void save(period?.id, next, setSaveProblem);
        }}
        onCancel={() => open(null)}
      />
    );
    body = (
      <>
        {form && !form.period ? (
          formFor()
        ) : (
          <button type="button" onClick={() => open({})}>
            Record a period
          </button>
        )}
        {periods.length === 0 && <p>{NONE_YET}</p>}
        {periods.map((period) => {
          const started = dayWithYear(period.start_date);
          if (form?.period?.id === period.id) return <div key={period.id}>{formFor(period)}</div>;
          return (
            <article key={period.id} aria-labelledby={`period-${period.id}`} className="period">
              <h2 id={`period-${period.id}`}>Started {started}</h2>
              <p>
                {lengthText(period)}
                {period.end_date && period.end_date !== period.start_date && `, to ${dayWithYear(period.end_date)}`}
              </p>
              {period.days_after_previous !== null && <p>{afterPreviousText(period.days_after_previous)}</p>}
              {deleting === period.id ? (
                <>
                  <p>Delete the period that started {started}?</p>
                  <div className="actions">
                    <button type="button" disabled={busy} onClick={() => remove(period.id)}>
                      Delete
                    </button>
                    <button type="button" disabled={busy} onClick={() => setDeleting(null)}>
                      Keep
                    </button>
                  </div>
                </>
              ) : (
                <div className="actions">
                  {!period.end_date && (
                    <button className="plain"
                      type="button"
                      disabled={busy}
                      onClick={() => {
                        open(null);
                        void save(period.id, { start_date: period.start_date, end_date: today }, (message) =>
                          setProblem({ id: period.id, message }),
                        );
                      }}
                    >
                      It ended today
                    </button>
                  )}
                  <button className="plain" type="button" disabled={busy} onClick={() => open({ period })}>
                    Edit
                  </button>
                  <button className="plain"
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      open(null);
                      setDeleting(period.id);
                    }}
                  >
                    Delete
                  </button>
                </div>
              )}
              {problem?.id === period.id && <p role="alert">{problem.message}</p>}
            </article>
          );
        })}
      </>
    );
  }

  return (
    <main>
      <h1>Periods</h1>
      <p>{ABOUT}</p>
      {body}
    </main>
  );
}

type FormProps = {
  // The period being edited, or none for a new one.
  period?: Period;
  today: string;
  busy: boolean;
  saveProblem: string | null;
  onSave: (period: PeriodIn) => void;
  onCancel: () => void;
};

// Problems are checked here, in the page's own words, before anything is
// sent; the API checks everything again.
function PeriodForm({ period, today, busy, saveProblem, onSave, onCancel }: FormProps) {
  const [start, setStart] = useState(period?.start_date ?? "");
  const [end, setEnd] = useState(period?.end_date ?? "");
  const [problem, setProblem] = useState<string | null>(null);

  function save(event: FormEvent) {
    event.preventDefault();
    let wrong: string | null = null;
    if (!start) wrong = NO_START;
    else if (start > today || end > today) wrong = AFTER_TODAY;
    else if (end && end < start) wrong = ENDS_BEFORE;
    setProblem(wrong);
    if (!wrong) onSave({ start_date: start, end_date: end || null });
  }

  const title = period ? "Edit this period" : "Record a period";
  return (
    // The browser's own checks are off so every problem is said in the same
    // words; max still keeps future days out of the date pickers.
    <form onSubmit={save} aria-label={title} className="period-form" noValidate>
      <h2>{title}</h2>
      <label>
        First day
        <input type="date" max={today} value={start} onChange={(e) => setStart(e.target.value)} />
      </label>
      <label>
        Last day (leave empty if it's still going)
        <input type="date" max={today} value={end} onChange={(e) => setEnd(e.target.value)} />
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
