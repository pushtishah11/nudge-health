// A bar in a day's column, with what it means as its tooltip. Its corners
// are rounded a little, which is only its look: its height carries the fact.
export function Bar({ x, y, width, height, title }: { x: number; y: number; width: number; height: number; title: string }) {
  return (
    <rect className="mark" x={x} y={y} width={width} height={height} rx={Math.min(width / 4, 3)}>
      <title>{title}</title>
    </rect>
  );
}
