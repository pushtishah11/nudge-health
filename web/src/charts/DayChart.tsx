// The frame every trends chart shares: one column per date, oldest on the
// left, drawn as SVG so every mark can be explained. It's the same height
// for 30 days or 90; only the columns get narrower. A faint line marks each
// Monday so days can be counted, its date is written under the chart, and
// the caller draws the marks. Pointing at a day draws a guide line down it
// and a card with what the day was, the same words as the list of days
// under the chart, so the two can't disagree. A chart of values can have
// them joined, but
// only between days next to each other: a missing day breaks the line, so
// nothing is drawn for a day that wasn't logged.
//
// Every chart keeps the same gutter on the left, labelled or not, so a day
// sits in the same place on every chart and they can be read down a column.
import { useState, type PointerEvent, type ReactNode } from "react";

import { shortDay } from "../dates";
import { DayList } from "./DayList";

// The chart's own units; the browser scales them to fit the page width. The
// gutter is wide enough for a scale's words, like "5 full of energy".
export const GUTTER = 96;
export const WIDTH = GUTTER + 600;
// Room under the baseline for the dates.
export const AXIS = 14;
// About how wide a date like "24 Sept" is, so two never overlap and none is
// cut off at the right edge.
const DATE_ROOM = 36;

export type Column = { date: string; index: number; x: number; width: number };
// A faint line across the chart at height y, named in the gutter.
export type Level = { y: number; label: string };

type Props = {
  dates: string[];
  // What each day was, in words: for the card and the list of days.
  list: string[];
  height: number;
  // What the chart shows, for screen readers. The list beside it has the days.
  label: string;
  levels?: Level[];
  // The height of each day's value, or null where there's none, to join.
  joined?: (number | null)[];
  mark: (column: Column) => ReactNode;
};

export function DayChart({ dates, list, height, label, levels = [], joined, mark }: Props) {
  const width = (WIDTH - GUTTER) / dates.length;
  const columns = dates.map((date, index) => ({ date, index, x: GUTTER + index * width, width }));
  const [pointedAt, setPointedAt] = useState<number | null>(null);
  const pointed = pointedAt === null ? null : (columns[pointedAt] ?? null);

  // The column under the pointer, worked out from where it is across the
  // chart, so a day can be pointed at anywhere in its column, not only on
  // its mark. Nothing in the gutter.
  function point(event: PointerEvent<SVGSVGElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    const x = ((event.clientX - box.left) / box.width) * WIDTH;
    const index = Math.floor((x - GUTTER) / width);
    setPointedAt(x < GUTTER || index >= columns.length ? null : index);
  }

  return (
    <>
      <div className="day-chart-frame">
        {pointed && <DayCard column={pointed} text={list[pointed.index]!} />}
        <svg
          className="day-chart"
          viewBox={`0 0 ${WIDTH} ${height + AXIS}`}
          role="img"
          aria-label={label}
          onPointerMove={point}
          onPointerLeave={() => setPointedAt(null)}
        >
          {levels.map((level) => (
            <g key={level.label}>
              <line className="level" x1={GUTTER} x2={WIDTH} y1={level.y} y2={level.y} />
              <text className="level-label" x={GUTTER - 6} y={level.y}>
                {level.label}
              </text>
            </g>
          ))}
          {columns.filter((column) => isMonday(column.date)).map((column) => (
            <line key={`monday-${column.date}`} className="monday" x1={column.x} x2={column.x} y1={0} y2={height} />
          ))}
          {pointed && (
            <line
              className="guide"
              x1={pointed.x + pointed.width / 2}
              x2={pointed.x + pointed.width / 2}
              y1={0}
              y2={height}
            />
          )}
          <line className="baseline" x1={GUTTER} x2={WIDTH} y1={height} y2={height} />
          {datedColumns(columns).map((column) => (
            <text key={`date-${column.date}`} className="date-label" x={column.x} y={height + AXIS - 3}>
              {shortDay(column.date)}
            </text>
          ))}
          {/* Under the marks, so a dot sits on its line. Hidden from screen
              readers: the marks and the list already say every value. */}
          {joined && <path className="join" d={backToBack(columns, joined)} aria-hidden="true" />}
          {columns.map((column) => (
            <g key={column.date}>{mark(column)}</g>
          ))}
        </svg>
      </div>
      <DayList items={list} />
    </>
  );
}

// What the pointed-at day was, over the chart. As the day moves across, the
// card slides from hanging right of it to hanging left, so it never runs
// off either side. Hidden from screen readers: the list says every day.
function DayCard({ column, text }: { column: Column; text: string }) {
  const across = ((column.x + column.width / 2) / WIDTH) * 100;
  return (
    <p className="day-card" aria-hidden="true" style={{ left: `${across}%`, transform: `translateX(-${across}%)` }}>
      {text}
    </p>
  );
}

// The columns whose date is written under the chart: the first day, so the
// start of the range is always named, then each Monday with room after the
// date before it. A date too close to the right edge is left out rather
// than cut off.
function datedColumns(columns: Column[]): Column[] {
  const dated: Column[] = [];
  for (const column of columns) {
    if (column.index > 0 && !isMonday(column.date)) continue;
    const before = dated.at(-1);
    if (before && column.x - before.x < DATE_ROOM) continue;
    if (column.x + DATE_ROOM > WIDTH) continue;
    dated.push(column);
  }
  return dated;
}

// The line's path: a stroke from each day with a value to the next day,
// only when that day has one too. Its middle is where the day's dot is. A
// day with nothing on either side has no line, only its dot.
function backToBack(columns: Column[], values: (number | null)[]): string {
  const strokes: string[] = [];
  columns.forEach((column, index) => {
    const y = values[index];
    const before = values[index - 1];
    if (y === null || y === undefined) return;
    const x = column.x + column.width / 2;
    const joinsBefore = before !== null && before !== undefined;
    strokes.push(`${joinsBefore ? "L" : "M"}${x} ${y}`);
  });
  return strokes.join(" ");
}

function isMonday(day: string): boolean {
  return new Date(`${day}T00:00:00Z`).getUTCDay() === 1;
}

