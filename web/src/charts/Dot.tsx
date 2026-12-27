// A dot in a day's column at height y, with what it means as its tooltip.
// Never joined to the next one: a line would make up the days in between.
import type { Column } from "./DayChart";

export function Dot({ column, y, title, ring = false }: { column: Column; y: number; title: string; ring?: boolean }) {
  return (
    <circle className={ring ? "ring" : "mark"} cx={column.x + column.width / 2} cy={y} r={Math.min(column.width * 0.3, 3.5)}>
      <title>{title}</title>
    </circle>
  );
}
