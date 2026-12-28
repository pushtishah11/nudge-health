// A dot in a day's column at height y, with what it means as its tooltip.
// A chart may join it to the next day's, but only DayChart does, and only
// when that day has a value too: a line across a gap would make one up.
import type { Column } from "./DayChart";

// As big as its column allows, so it can be seen and pointed at, but never
// so big it reaches the next day's.
export const radius = (column: Column) => Math.min(column.width * 0.45, 5);

export function Dot({ column, y, title, ring = false }: { column: Column; y: number; title: string; ring?: boolean }) {
  return (
    <circle className={ring ? "ring" : "mark"} cx={column.x + column.width / 2} cy={y} r={radius(column)}>
      <title>{title}</title>
    </circle>
  );
}
