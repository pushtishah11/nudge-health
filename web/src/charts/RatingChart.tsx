// Energy, mood or stress, day by day: a dot at the score given, 1 at the
// bottom and 5 at the top, joined to the next day's when both were given.
// Only the score, never whether it's a good one.
import type { TrendDay } from "../api/trends";
import { dayName } from "../dates";
import { RATINGS } from "../scales";
import { DayChart } from "./DayChart";
import { DayList } from "./DayList";
import { Dot } from "./Dot";
import { count, NO_CHECK_IN, NOT_REPORTED } from "./words";

const ROW = 24;
const HEIGHT = ROW * 5;
const y = (score: number) => HEIGHT - (score - 0.5) * ROW;

export function RatingChart({ rating, days }: { rating: (typeof RATINGS)[number]; days: TrendDay[] }) {
  const { field, name, ends, low, high } = rating;
  // The ends say what they mean, so the scale reads without the heading.
  const levels = [1, 2, 3, 4, 5].map((score) => ({
    y: y(score),
    label: score === 1 ? `1 ${low}` : score === 5 ? `5 ${high}` : String(score),
  }));
  const checkIns = days.filter((day) => day.checked_in);
  const reported = checkIns.filter((day) => day[field] !== null).length;
  const state = (day: TrendDay) => (!day.checked_in ? NO_CHECK_IN : (day[field]?.toString() ?? NOT_REPORTED));
  return (
    <section aria-label={name} className="trend">
      <h3>
        {name} ({ends}): reported on {reported} of {count(checkIns.length, "check-in day")}
      </h3>
      <DayChart
        dates={days.map((day) => day.log_date)}
        height={HEIGHT}
        label={`${name}, day by day`}
        levels={levels}
        joined={days.map((day) => (day[field] === null ? null : y(day[field])))}
        mark={(column) => {
          const score = days[column.index]![field];
          return (
            score !== null && (
              <Dot column={column} y={y(score)} title={`${dayName(column.date)}: ${name.toLowerCase()} ${score}`} />
            )
          );
        }}
      />
      <DayList items={days.map((day) => `${dayName(day.log_date)}: ${state(day)}`)} />
    </section>
  );
}
