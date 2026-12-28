// One symptom, day by day. A bar's height is how bad it was at its worst
// that day, never a colour, so nothing reads as good or bad. A thin line
// means it was there but how bad wasn't said, a short mark on the baseline
// means tracked and checked in but not there, and blank means not known.
import type { SymptomTrend } from "../api/trends";
import { dayName } from "../dates";
import { SEVERITY } from "../draftText";
import { DayChart } from "./DayChart";
import { DayList } from "./DayList";
import { count } from "./words";

// A multiple of 3, so mild, moderate and severe are whole units.
const HEIGHT = 60;
const TICK = 6;

type SymptomDay = SymptomTrend["days"][number];

function state(day: SymptomDay): string {
  if (day.present === null) return "not known";
  if (!day.present) return "not there";
  return day.worst ? SEVERITY[day.worst]! : "there, how bad not said";
}

export function SymptomChart({ symptom }: { symptom: SymptomTrend }) {
  const known = symptom.days.filter((day) => day.present !== null).length;
  const present = symptom.days.filter((day) => day.present).length;
  const title = (day: SymptomDay) => `${dayName(day.log_date)}: ${symptom.label}, ${state(day)}`;
  return (
    <section aria-label={symptom.label} className="trend">
      <h3>
        {symptom.label}: on {present} of {count(known, "day")} you checked in and were tracking it
      </h3>
      <DayChart
        dates={symptom.days.map((day) => day.log_date)}
        height={HEIGHT}
        label={`${symptom.label}, day by day`}
        mark={({ index, x, width }) => {
          const day = symptom.days[index]!;
          if (day.present === null) return null;
          if (!day.present) {
            return (
              <rect className="mark" x={x + width * 0.2} y={HEIGHT - TICK} width={width * 0.6} height={TICK}>
                <title>{title(day)}</title>
              </rect>
            );
          }
          if (!day.worst) {
            return (
              <rect className="mark" x={x + width * 0.45} y={0} width={width * 0.1} height={HEIGHT}>
                <title>{title(day)}</title>
              </rect>
            );
          }
          const height = (HEIGHT * day.worst) / 3;
          return (
            <rect className="mark" x={x + width * 0.2} y={HEIGHT - height} width={width * 0.6} height={height}>
              <title>{title(day)}</title>
            </rect>
          );
        }}
      />
      <DayList items={symptom.days.map((day) => `${dayName(day.log_date)}: ${state(day)}`)} />
    </section>
  );
}
