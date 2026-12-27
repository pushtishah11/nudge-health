// The same facts as a chart, as text: for screen readers, and for anyone
// checking what a mark means. Closed until opened, since it lists every day.
export function DayList({ items }: { items: string[] }) {
  return (
    <details>
      <summary>Show the days as a list</summary>
      <ul>
        {items.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </details>
  );
}
