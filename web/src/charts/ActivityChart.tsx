// Activity, day by day: a dot on each day the person logged something
// active, its tooltip saying what, in their words. Blank means none was
// logged, not that there wasn't any. Nothing is totalled, and there's no
// count of active days, since that would read as a score.
import type { TrendActivity, TrendDay } from "../api/trends";
import { dayName } from "../dates";
import { DayChart } from "./DayChart";
import { DayList } from "./DayList";
import { Dot } from "./Dot";
import { count, NO_CHECK_IN } from "./words";

const HEIGHT = 12;

// "evening walk, 30 minutes": minutes only when they were said. Several in
// a day are kept apart with ";", since one can hold a comma.
const said = ({ what, minutes }: TrendActivity) => (minutes ? `${what}, ${count(minutes, "minute")}` : what);
const listed = (day: TrendDay) => day.activities.map(said).join("; ");

function state(day: TrendDay): string {
  if (!day.checked_in) return NO_CHECK_IN;
  return listed(day) || "none logged";
}

export function ActivityChart({ days }: { days: TrendDay[] }) {
  return (
    <>
      <DayChart
        dates={days.map((day) => day.log_date)}
        height={HEIGHT}
        label="Activity, day by day"
        mark={(column) => {
          const day = days[column.index]!;
          return (
            day.activities.length > 0 && (
              <Dot column={column} y={HEIGHT / 2} title={`${dayName(day.log_date)}: ${listed(day)}`} />
            )
          );
        }}
      />
      <DayList items={days.map((day) => `${dayName(day.log_date)}: ${state(day)}`)} />
    </>
  );
}
