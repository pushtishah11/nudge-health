// The frame every trends chart shares: one column per date, oldest on the
// left, drawn as SVG so every mark can be explained. It's the same height
// for 30 days or 90; only the columns get narrower. A faint line marks each
// Monday so days can be counted, and the caller draws the marks.
import type { ReactNode } from "react";

// The chart's own units; the browser scales them to fit the page width.
export const WIDTH = 600;

export type Column = { date: string; index: number; x: number; width: number };

type Props = {
  dates: string[];
  height: number;
  // What the chart shows, for screen readers. The list beside it has the days.
  label: string;
  mark: (column: Column) => ReactNode;
};

export function DayChart({ dates, height, label, mark }: Props) {
  const width = WIDTH / dates.length;
  const columns = dates.map((date, index) => ({ date, index, x: index * width, width }));
  return (
    <svg className="day-chart" viewBox={`0 0 ${WIDTH} ${height}`} role="img" aria-label={label}>
      {columns
        .filter((column) => isMonday(column.date))
        .map((column) => (
          <line key={`monday-${column.date}`} className="monday" x1={column.x} x2={column.x} y1={0} y2={height} />
        ))}
      <line className="baseline" x1={0} x2={WIDTH} y1={height} y2={height} />
      {columns.map((column) => (
        <g key={column.date}>{mark(column)}</g>
      ))}
    </svg>
  );
}

function isMonday(day: string): boolean {
  return new Date(`${day}T00:00:00Z`).getUTCDay() === 1;
}
