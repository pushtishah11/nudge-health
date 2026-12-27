// Trends: what a person logged, day by day, over the last 30 or 90 days.
// Every date is shown, so missing days show as missing. Nothing here is an
// average, a trend line or a prediction: only what was logged, where.
import { useEffect, useState } from "react";
import { Link } from "react-router";

import { getTrends, type Trends as TrendsData } from "../api/trends";
import { CheckInChart } from "../charts/CheckInChart";
import { SymptomChart } from "../charts/SymptomChart";
import { addDays, dateIn } from "../dates";
import { errorText } from "../errors";
import { useSignedIn } from "../SignedIn";

// 90 is the window insights count over.
const RANGES = [30, 90] as const;
type Range = (typeof RANGES)[number];

export const ABOUT =
  "Day by day, from your check-ins. A blank day is not known: no check-in that day, or not tracking it then.";
export const NO_SYMPTOMS = "None of the symptoms you track was tracked on a check-in day in this range.";

export function Trends() {
  const { user } = useSignedIn();
  const [range, setRange] = useState<Range>(30);
  const [trends, setTrends] = useState<TrendsData | null>(null);
  const [loadFailed, setLoadFailed] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    // A slower answer for the range chosen before mustn't replace this one.
    let current = true;
    const to = dateIn(user.timezone);
    setTrends(null);
    setLoadFailed(null);
    getTrends(addDays(to, -(range - 1)), to).then(
      (answer) => current && setTrends(answer),
      (failure) => current && setLoadFailed(errorText(failure)),
    );
    return () => {
      current = false;
    };
  }, [range, attempt, user.timezone]);

  let body;
  if (loadFailed) {
    body = (
      <>
        <p role="alert">{loadFailed}</p>
        <button type="button" onClick={() => setAttempt((n) => n + 1)}>
          Try again
        </button>
      </>
    );
  } else if (!trends) {
    body = <p role="status">Loading…</p>;
  } else {
    const checkIns = trends.days.filter((day) => day.checked_in).length;
    body = (
      <>
        <section aria-labelledby="check-ins">
          <h2 id="check-ins">Check-ins</h2>
          <p>
            Check-ins on {checkIns} of {trends.days.length} days.
          </p>
          <CheckInChart days={trends.days} />
        </section>
        <section aria-labelledby="symptoms">
          <h2 id="symptoms">Symptoms</h2>
          <ul className="legend">
            <li>Bar: there that day. Its height is how bad it was at its worst: mild, moderate or severe.</li>
            <li>Thin line: there, but how bad wasn't said.</li>
            <li>Short mark on the line: tracked and checked in, not there.</li>
            <li>Blank: not known.</li>
          </ul>
          {trends.symptoms.length === 0 ? (
            <p>{NO_SYMPTOMS}</p>
          ) : (
            trends.symptoms.map((symptom) => <SymptomChart key={symptom.key} symptom={symptom} />)
          )}
          <p>
            Symptoms you described in your own words aren't charted, since each is worded its own way. They're
            on your <Link to="/doctor">summary</Link>.
          </p>
        </section>
      </>
    );
  }

  return (
    <main>
      <h1>Trends</h1>
      <p>{ABOUT}</p>
      <fieldset className="range-choice">
        <legend>Show</legend>
        {RANGES.map((days) => (
          <label key={days} className="choice">
            <input type="radio" name="range" checked={range === days} onChange={() => setRange(days)} />
            Last {days} days
          </label>
        ))}
      </fieldset>
      {body}
    </main>
  );
}
