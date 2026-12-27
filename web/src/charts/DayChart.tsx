// The frame every trends chart shares: one column per date, oldest on the
// left, drawn as SVG so every mark can be explained. It's the same height
// for 30 days or 90; only the columns get narrower. A faint line marks each
// Monday so days can be counted, and the caller draws the marks.
//
// Every chart keeps the same gutter on the left, labelled or not, so a day
// sits in the same place on every chart and they can be read down a column.
import type { ReactNode } from "react";

// The chart's own units; the browser scales them to fit the page width.
export const GUTTER = 48;
export const WIDTH = GUTTER + 600;

export type Column = { date: string; index: number; x: number; width: number };
// A faint line across the chart at height y, named in the gutter.
export type Level = { y: number; label: string };

type Props = {
  dates: string[];
  height: number;
  // What the chart shows, for screen readers. The list beside it has the days.
  label: string;
  levels?: Level[];
  mark: (column: Column) => ReactNode;
};

export function DayChart({ dates, height, label, levels = [], mark }: Props) {
  const width = (WIDTH - GUTTER) / dates.length;
  const columns = dates.map((date, index) => ({ date, index, x: GUTTER + index * width, width }));
  return (
    <svg className="day-chart" viewBox={`0 0 ${WIDTH} ${height}`} role="img" aria-label={label}>
      {levels.map((level) => (
        <g key={level.label}>
          <line className="level" x1={GUTTER} x2={WIDTH} y1={level.y} y2={level.y} />
          <text className="level-label" x={GUTTER - 4} y={level.y}>
            {level.label}
          </text>
        </g>
      ))}
      {columns
        .filter((column) => isMonday(column.date))
        .map((column) => (
          <line key={`monday-${column.date}`} className="monday" x1={column.x} x2={column.x} y1={0} y2={height} />
        ))}
      <line className="baseline" x1={GUTTER} x2={WIDTH} y1={height} y2={height} />
      {columns.map((column) => (
        <g key={column.date}>{mark(column)}</g>
      ))}
    </svg>
  );
}

function isMonday(day: string): boolean {
  return new Date(`${day}T00:00:00Z`).getUTCDay() === 1;
}
