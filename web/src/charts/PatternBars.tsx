// Under a pattern's sentence, its two sides as bars: how many of each kind of
// day had the symptom, each bar on its own 0-to-all scale, so the two can be
// compared at a glance. The labels are the API's, in the sentence's own
// words, and the counts are shown as "8 of 11", never a percentage.
//
// Both bars are one colour (--mark), so neither side reads as better or
// worse. The sentence above already says everything, so screen readers
// skip the bars rather than hear it twice.
import type { Insight } from "../api/insights";

type Side = { label: string; had: number; of: number };

export function PatternBars({ insight }: { insight: Insight }) {
  const { counts } = insight;
  const sides: Side[] = [
    { label: insight.side_with, had: Number(counts.symptom_with), of: Number(counts.days_with) },
    { label: insight.side_without, had: Number(counts.symptom_without), of: Number(counts.days_without) },
  ];
  // Counts the API didn't send can't be drawn, and the sentence still says them.
  if (sides.some((side) => !Number.isInteger(side.had) || !Number.isInteger(side.of) || side.of <= 0)) {
    return null;
  }
  return (
    <div className="pattern-bars" aria-hidden="true">
      {sides.map((side) => (
        <div className="pattern-side" key={side.label}>
          <span className="pattern-label">{side.label}</span>
          <svg className="pattern-bar" viewBox="0 0 100 10" preserveAspectRatio="none">
            <rect className="track" x={0} y={0} width={100} height={10} />
            <rect className="mark" x={0} y={0} width={(side.had / side.of) * 100} height={10} />
          </svg>
          <span className="pattern-count">
            {side.had} of {side.of}
          </span>
        </div>
      ))}
    </div>
  );
}
