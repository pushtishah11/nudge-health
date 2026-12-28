// The summary a person prints and brings to an appointment. The page in the
// frame is the printable page itself, so what they check here is exactly
// what the doctor gets, worded in one place (app/summary/page.py).
//
// The JSON is asked for first: it says whether the range works and how
// complete it is, and the frame only loads once it does, so a person never
// sees the API's own error text.
//
// Once the page has loaded, the frame is made as tall as it, so the whole
// summary reads down this page with no scrollbar of its own. The page comes
// from this same site, so it can be measured; if it can't, the frame keeps
// the height the stylesheet gives it.
import { useEffect, useState, type FormEvent, type SyntheticEvent } from "react";

import { ApiError } from "../api/client";
import { DEFAULT_DAYS, getSummary, MAX_DAYS, printAddress, type Summary as SummaryData } from "../api/summary";
import { addDays, dateIn, daysFrom, dayWithYear } from "../dates";
import { errorText } from "../errors";
import { useSignedIn } from "../SignedIn";

export const BOTH_DATES = "Choose both dates.";
export const NOT_AFTER_TODAY = "The summary can't go past today.";
export const START_FIRST = "The start has to be on or before the end.";
export const AT_MOST_A_YEAR = `Choose at most ${MAX_DAYS} days.`;
export const REFUSED = "Nudge couldn't make a summary for those dates. Choose at most a year, ending by today.";

export const SINCE_A_YEAR_AGO =
  `Your last visit was more than ${MAX_DAYS} days ago, so this starts ${MAX_DAYS} days back, as far as a ` +
  "summary goes.";

type Shown = { from: string; to: string; summary: SummaryData };

// What's wrong with a range, in words, or null if nothing is.
function rangeProblem(from: string, to: string, today: string): string | null {
  if (!from || !to) return BOTH_DATES;
  if (to > today) return NOT_AFTER_TODAY;
  if (from > to) return START_FIRST;
  if (daysFrom(from, to) > MAX_DAYS) return AT_MOST_A_YEAR;
  return null;
}

// `version` goes up whenever the questions change, since the open ones are
// on the page: the frame loads it again. `lastVisit` is the day of the last
// visit had, if there is one.
export function Summary({ version, lastVisit }: { version: number; lastVisit: string | null }) {
  const { user } = useSignedIn();
  const today = dateIn(user.timezone);
  const [from, setFrom] = useState(addDays(today, -(DEFAULT_DAYS - 1)));
  const [to, setTo] = useState(today);
  const [shown, setShown] = useState<Shown | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [capped, setCapped] = useState(false);

  async function show(start: string, end: string) {
    // A range that doesn't work hides the last one, so the dates chosen and
    // the page shown never disagree.
    const wrong = rangeProblem(start, end, today);
    if (wrong) {
      setProblem(wrong);
      setShown(null);
      return;
    }
    setBusy(true);
    setProblem(null);
    try {
      setShown({ from: start, to: end, summary: await getSummary(start, end) });
    } catch (failure) {
      setProblem(failure instanceof ApiError && failure.status === 422 ? REFUSED : errorText(failure));
      setShown(null);
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    void show(from, to);
  }, []);

  function update(event: FormEvent) {
    event.preventDefault();
    setCapped(false);
    void show(from, to);
  }

  // From the visit day itself, so whatever was logged after the appointment
  // that day is in, up to today, and never more than a summary can hold.
  function sinceLastVisit(visit: string) {
    const furthest = addDays(today, -(MAX_DAYS - 1));
    const start = visit < furthest ? furthest : visit;
    setFrom(start);
    setTo(today);
    setCapped(start !== visit);
    void show(start, today);
  }

  return (
    <section aria-labelledby="summary">
      <h2 id="summary">Summary to bring</h2>
      <p>One page to print or save as a PDF: what you logged between the dates you choose, and your open questions.</p>
      {/* The browser's own checks are off so every problem is said in the
          same words; max still keeps future days out of the date picker. */}
      <form onSubmit={update} className="range" noValidate>
        <label>
          From
          <input type="date" max={today} value={from} onChange={(e) => setFrom(e.target.value)} />
        </label>
        <label>
          To
          <input type="date" max={today} value={to} onChange={(e) => setTo(e.target.value)} />
        </label>
        <button type="submit" disabled={busy}>
          Update
        </button>
      </form>
      {lastVisit && (
        <button type="button" className="since-last-visit" disabled={busy} onClick={() => sinceLastVisit(lastVisit)}>
          Since my last visit ({dayWithYear(lastVisit)})
        </button>
      )}
      {capped && <p>{SINCE_A_YEAR_AGO}</p>}
      {problem && <p role="alert">{problem}</p>}
      {busy && !shown && <p role="status">Loading…</p>}
      {shown && (
        <>
          <p>
            Check-ins on {shown.summary.check_in_days} of {shown.summary.days_in_range}{" "}
            {shown.summary.days_in_range === 1 ? "day" : "days"}.
          </p>
          <p>
            <a href={printAddress(shown.from, shown.to)} target="_blank" rel="noopener">
              Print or save as PDF
            </a>{" "}
            (opens in a new tab)
          </p>
          <iframe
            key={version}
            className="summary"
            title="The summary as it will print"
            src={printAddress(shown.from, shown.to)}
            onLoad={fitToPage}
          />
        </>
      )}
    </section>
  );
}

// Makes the frame as tall as the page in it, again whenever the window
// changes width and the page's lines wrap differently.
function fitToPage(event: SyntheticEvent<HTMLIFrameElement>) {
  const frame = event.currentTarget;
  const fit = () => {
    // The page's own height, not how much of it shows, so the frame can
    // shrink as well as grow.
    const height = frame.contentDocument?.documentElement.getBoundingClientRect().height ?? 0;
    if (!frame.isConnected) {
      window.removeEventListener("resize", fit);
    } else if (height > 0) {
      frame.style.height = `${Math.ceil(height)}px`;
    }
  };
  fit();
  window.addEventListener("resize", fit);
}
