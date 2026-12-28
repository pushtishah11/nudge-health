// Trends: what a person logged, day by day, over the last 30 or 90 days.
// Every date is shown, so missing days show as missing. Nothing here is an
// average, a trend line or a prediction: only what was logged, where.
import { useEffect, useState } from "react";
import { Link } from "react-router";

import { getTrends, type Trends as TrendsData } from "../api/trends";
import { ActivityChart } from "../charts/ActivityChart";
import { BowelChart } from "../charts/BowelChart";
import { CheckInChart } from "../charts/CheckInChart";
import { MedicineChart } from "../charts/MedicineChart";
import { PeriodChart } from "../charts/PeriodChart";
import { RatingChart } from "../charts/RatingChart";
import { SleepChart } from "../charts/SleepChart";
import { SymptomChart } from "../charts/SymptomChart";
import { addDays, dateIn } from "../dates";
import { errorText } from "../errors";
import { RATINGS } from "../scales";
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
        <section aria-labelledby="check-ins" className="trend-group">
          <h2 id="check-ins">Check-ins</h2>
          <p>
            Check-ins on {checkIns} of {trends.days.length} days.
          </p>
          <CheckInChart days={trends.days} />
        </section>
        {/* Only for someone with a period recorded in the range, since not
            everyone gets them. */}
        {trends.days.some((day) => day.period) && (
          <section aria-labelledby="periods" className="trend-group">
            <h2 id="periods">Periods</h2>
            <ul className="legend">
              <li>
                A mark is a day inside a period you recorded on the <Link to="/periods">Periods</Link> page.
              </li>
              <li>Blank: no period recorded that day.</li>
            </ul>
            <PeriodChart days={trends.days} />
          </section>
        )}
        <section aria-labelledby="symptoms" className="trend-group">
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
        <section aria-labelledby="days" className="trend-group">
          <h2 id="days">How the days were</h2>
          <ul className="legend">
            <li>A dot is what you gave that day: a score, 1 at the bottom, or the hours you slept.</li>
            <li>
              A line joins two days next to each other that both have one. A missing day breaks the line, so
              nothing is drawn for a day you didn't log.
            </li>
          </ul>
          {RATINGS.map((rating) => (
            <RatingChart key={rating.field} rating={rating} days={trends.days} />
          ))}
          <SleepChart days={trends.days} />
        </section>
        <section aria-labelledby="bowel" className="trend-group">
          <h2 id="bowel">Bowel movements</h2>
          <ul className="legend">
            <li>A dot is a bowel movement, on the row of its Bristol type.</li>
            <li>A ring on the bottom row: you said there was none that day.</li>
            <li>An empty column: none logged, or no check-in. Only a ring means there was none.</li>
          </ul>
          <BowelChart days={trends.days} />
        </section>
        {/* Only for someone with an activity logged in the range, so a page
            without any doesn't look like a gap to fill. */}
        {trends.days.some((day) => day.activities.length > 0) && (
          <section aria-labelledby="activity" className="trend-group">
            <h2 id="activity">Activity</h2>
            <ul className="legend">
              <li>A dot is a day you logged an activity. Pointing at it, or the list, says what, in your words.</li>
              <li>Blank: none logged, or no check-in.</li>
            </ul>
            <ActivityChart days={trends.days} />
          </section>
        )}
        {/* Only for someone who said a dose in the range, since not everyone
            takes medicines. */}
        {trends.medicines.length > 0 && (
          <section aria-labelledby="medicines" className="trend-group">
            <h2 id="medicines">Medicines</h2>
            <ul className="legend">
              <li>A dot on the top row: you said you took it that day.</li>
              <li>A ring on the bottom row: you said you didn't take it that day.</li>
              <li>
                Blank: not mentioned, or no check-in. Only a ring means it wasn't taken. Your medicines are on
                the <Link to="/medicines">Medicines</Link> page.
              </li>
            </ul>
            {trends.medicines.map((medicine) => (
              <MedicineChart key={medicine.id} medicine={medicine} days={trends.days} />
            ))}
          </section>
        )}
      </>
    );
  }

  return (
    <main className="wide">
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
