// When something happened, only as exactly as the person wants to say:
// not said, a part of the day, or a clock time, never more than one.
import type { Schemas } from "../api/client";

export type When = { part_of_day?: Schemas["PartOfDay"] | null; clock_time?: string | null };

const PARTS: [Schemas["PartOfDay"], string][] = [
  ["morning", "In the morning"],
  ["afternoon", "In the afternoon"],
  ["evening", "In the evening"],
  ["night", "At night"],
];

export function WhenField({ value, onChange }: { value: When; onChange: (when: When) => void }) {
  const choice = value.clock_time != null ? "clock" : (value.part_of_day ?? "");
  return (
    <>
      <label>
        When
        <select
          value={choice}
          onChange={(event) => {
            const picked = event.target.value;
            // Only reachable when no time was set yet, so start from midday.
            if (picked === "clock") onChange({ part_of_day: null, clock_time: "12:00" });
            else onChange({ part_of_day: (picked || null) as Schemas["PartOfDay"] | null, clock_time: null });
          }}
        >
          <option value="">Not said</option>
          {PARTS.map(([part, label]) => (
            <option key={part} value={part}>
              {label}
            </option>
          ))}
          <option value="clock">At a time…</option>
        </select>
      </label>
      {choice === "clock" && (
        <label>
          Time
          <input
            type="time"
            required
            value={value.clock_time?.slice(0, 5) ?? ""}
            onChange={(event) => onChange({ part_of_day: null, clock_time: event.target.value })}
          />
        </label>
      )}
    </>
  );
}
