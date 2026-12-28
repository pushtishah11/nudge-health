// Sleep, night by night: a dot at the hours slept, joined to the next
// night's when both were given. The scale runs from 0 to the longest night
// shown, and at least 12 hours, so no night is cut off.
import type { TrendDay } from "../api/trends";
import { dayName } from "../dates";
import { DayChart } from "./DayChart";
import { DayList } from "./DayList";
import { Dot } from "./Dot";
import { count, NO_CHECK_IN, NOT_REPORTED } from "./words";

const HEIGHT = 120;
// Room above the top line, so a dot there isn't cut off.
const TOP = 6;

export function SleepChart({ days }: { days: TrendDay[] }) {
  const checkIns = days.filter((day) => day.checked_in);
  const nights = checkIns.filter((day) => day.sleep_hours !== null);
  const most = Math.max(12, Math.ceil(Math.max(0, ...nights.map((day) => day.sleep_hours!))));
  const y = (hours: number) => HEIGHT - (hours / most) * (HEIGHT - TOP);
  const levels = [];
  for (let hours = 0; hours <= most; hours += 4) levels.push({ y: y(hours), label: `${hours}h` });
  const state = (day: TrendDay) =>
    !day.checked_in ? NO_CHECK_IN : day.sleep_hours === null ? NOT_REPORTED : count(day.sleep_hours, "hour");
  return (
    <section aria-label="Sleep" className="trend">
      <h3>
        Sleep, in hours: reported on {nights.length} of {count(checkIns.length, "check-in day")}
      </h3>
      <DayChart
        dates={days.map((day) => day.log_date)}
        height={HEIGHT}
        label="Sleep, night by night"
        levels={levels}
        joined={days.map((day) => (day.sleep_hours === null ? null : y(day.sleep_hours)))}
        mark={(column) => {
          const day = days[column.index]!;
          return (
            day.sleep_hours !== null && (
              <Dot column={column} y={y(day.sleep_hours)} title={`${dayName(column.date)}: slept ${count(day.sleep_hours, "hour")}`} />
            )
          );
        }}
      />
      <DayList items={days.map((day) => `${dayName(day.log_date)}: ${state(day)}`)} />
    </section>
  );
}
