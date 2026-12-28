// Bowel movements, day by day: a dot on the row of each one's Bristol type
// (with a row for "type not said"), and a ring on the bottom row on days the
// person said there was none. An empty column on a check-in day means none
// was logged, which isn't the same as none: only a ring says that.
import type { TrendDay } from "../api/trends";
import { dayName } from "../dates";
import { DayChart } from "./DayChart";
import { Dot } from "./Dot";
import { count, NO_CHECK_IN } from "./words";

const ROW = 14;
// Bottom to top: "none", "not said", then types 1 to 7.
const ROWS = ["none", "not said", ...[1, 2, 3, 4, 5, 6, 7].map((type) => `Type ${type}`)];
const HEIGHT = ROW * ROWS.length;
const y = (row: number) => HEIGHT - (row + 0.5) * ROW;
const LEVELS = ROWS.map((label, row) => ({ y: y(row), label }));
const rowOf = (type: number | null) => (type === null ? 1 : type + 1);

const typeName = (type: number | null) => (type === null ? "type not said" : `type ${type}`);

// Each type logged that day, with how many: [[4, 2], [null, 1]].
function byType(types: (number | null)[]): [number | null, number][] {
  const counts = new Map<number | null, number>();
  for (const type of types) counts.set(type, (counts.get(type) ?? 0) + 1);
  return [...counts];
}

function state(day: TrendDay): string {
  if (!day.checked_in) return NO_CHECK_IN;
  if (day.no_bowel_movement) return "no bowel movement";
  if (day.bowel_types.length === 0) return "none logged";
  return day.bowel_types.map(typeName).join(", ");
}

export function BowelChart({ days }: { days: TrendDay[] }) {
  const checkIns = days.filter((day) => day.checked_in);
  const entries = checkIns.reduce((total, day) => total + day.bowel_types.length, 0);
  const noneDays = checkIns.filter((day) => day.no_bowel_movement).length;
  return (
    <>
      {/* "None at all" only when it was said: "on 0 days" would be a count of nothing. */}
      <p>
        {count(entries, "bowel movement")} logged on your {count(checkIns.length, "check-in day")}
        {noneDays > 0 ? `, and none at all on ${count(noneDays, "day")}.` : "."}
      </p>
      <DayChart
        dates={days.map((day) => day.log_date)}
        list={days.map((day) => `${dayName(day.log_date)}: ${state(day)}`)}
        height={HEIGHT}
        label="Bowel movements, day by day"
        levels={LEVELS}
        mark={(column) => {
          const day = days[column.index]!;
          const when = dayName(column.date);
          if (day.no_bowel_movement) {
            return <Dot ring column={column} y={y(0)} says={`${when}: no bowel movement`} />;
          }
          return byType(day.bowel_types).map(([type, times]) => (
            <Dot
              key={String(type)}
              column={column}
              y={y(rowOf(type))}
              says={`${when}: ${times > 1 ? `${times} at ` : ""}${typeName(type)}`}
            />
          ));
        }}
      />
    </>
  );
}
