// Which days are inside a period the person recorded: a mark on each,
// nothing on the others. Blank only means none was recorded that day.
// Nothing is drawn ahead of today, so no day is predicted.
import type { TrendDay } from "../api/trends";
import { dayName } from "../dates";
import { DayChart } from "./DayChart";
import { DayList } from "./DayList";

const HEIGHT = 12;

export const NO_PERIOD = "no period recorded";

export function PeriodChart({ days }: { days: TrendDay[] }) {
  const text = (day: TrendDay) => `${dayName(day.log_date)}: ${day.period ? "period" : NO_PERIOD}`;
  return (
    <>
      <DayChart
        dates={days.map((day) => day.log_date)}
        height={HEIGHT}
        label="Periods, day by day"
        mark={({ index, x, width }) =>
          days[index]!.period && (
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
