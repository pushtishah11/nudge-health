// A bar in a day's column. What it means is in `says`, as for a Dot: people
// read it in the day's card and the list. Its corners are rounded a little,
// which is only its look: its height carries the fact.
export function Bar({ x, y, width, height, says }: { x: number; y: number; width: number; height: number; says: string }) {
  return <rect className="mark" x={x} y={y} width={width} height={height} rx={Math.min(width / 4, 3)} data-says={says} />;
}
