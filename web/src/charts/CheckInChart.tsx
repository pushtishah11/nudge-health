// Which days have a check-in: a mark on each, nothing on the others. Days
// in a row aren't counted, so there's no streak to keep or break.
import type { TrendDay } from "../api/trends";
import { dayName } from "../dates";
import { DayChart } from "./DayChart";
import { DayList } from "./DayList";
import { NO_CHECK_IN } from "./words";

const HEIGHT = 12;

export function CheckInChart({ days }: { days: TrendDay[] }) {
  const text = (day: TrendDay) => `${dayName(day.log_date)}: ${day.checked_in ? "checked in" : NO_CHECK_IN}`;
  return (
    <>
      <DayChart
        dates={days.map((day) => day.log_date)}
        height={HEIGHT}
        label="Check-ins, day by day"
        mark={({ index, x, width }) =>
          days[index]!.checked_in && (
            <rect className="mark" x={x + width * 0.2} y={0} width={width * 0.6} height={HEIGHT}>
              <title>{text(days[index]!)}</title>
            </rect>
          )
        }
      />
      <DayList items={days.map(text)} />
    </>
  );
}
