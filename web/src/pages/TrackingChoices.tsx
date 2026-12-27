// The choices about what a person tracks: their name, time zone, packs and
// symptoms. Setup asks them once and Settings changes them, both with this,
// so the two can't word or handle a choice differently.
import type { Catalog } from "../api/catalog";
import type { Schemas } from "../api/client";

type PackStatus = Schemas["PackStatus"];
export type PackChoice = PackStatus | "no";

export type Choices = {
  name: string;
  timezone: string;
  // A pack not in here is "no".
  packs: Record<string, PackChoice>;
  symptoms: Set<string>;
};

const PACK_CHOICES = [
  ["no", "Not for me"],
  ["diagnosed", "Yes, diagnosed"],
  ["suspected", "Not diagnosed, but I'd like to track it"],
] as const;

// What the API takes: a blank name is no name, packs said "no" are left
// out, and symptoms are sorted so the same choices always send the same.
export function asSent(choices: Choices) {
  return {
    name: choices.name.trim() || null,
    timezone: choices.timezone,
    packs: Object.entries(choices.packs)
      .filter((entry): entry is [string, PackStatus] => entry[1] !== "no")
      .map(([key, status]) => ({ key, status })),
    symptoms: [...choices.symptoms].sort(),
  };
}

type Props = { catalog: Catalog; choices: Choices; onChange: (choices: Choices) => void };

export function TrackingChoices({ catalog, choices, onChange }: Props) {
  function choosePack(key: string, choice: PackChoice) {
    const pack = catalog.packs.find((p) => p.key === key);
    const was = choices.packs[key] ?? "no";
    let symptoms = choices.symptoms;
    // Turning a pack on ticks its symptoms; turning it off unticks them.
    // Moving between diagnosed and suspected leaves the ticks alone.
    if (pack && (was === "no") !== (choice === "no")) {
      symptoms = new Set(symptoms);
      for (const symptom of pack.symptoms) {
        if (choice === "no") symptoms.delete(symptom.key);
        else symptoms.add(symptom.key);
      }
    }
    onChange({ ...choices, packs: { ...choices.packs, [key]: choice }, symptoms });
  }

  function toggleSymptom(key: string) {
    const symptoms = new Set(choices.symptoms);
    if (!symptoms.delete(key)) symptoms.add(key);
    onChange({ ...choices, symptoms });
  }

  return (
    <>
      <fieldset>
        <legend>About you</legend>
        <label>
          What should Nudge call you? (optional)
          <input
            value={choices.name}
            maxLength={100}
            autoComplete="given-name"
            onChange={(e) => onChange({ ...choices, name: e.target.value })}
          />
        </label>
        <label>
          Time zone (it decides which day a late reply counts for)
          <select value={choices.timezone} onChange={(e) => onChange({ ...choices, timezone: e.target.value })}>
            {timezones(choices.timezone).map((zone) => (
              <option key={zone}>{zone}</option>
            ))}
          </select>
        </label>
      </fieldset>

      {catalog.packs.map((pack) => (
        <fieldset key={pack.key}>
          <legend>{pack.name}</legend>
          {PACK_CHOICES.map(([choice, label]) => (
            <label className="choice" key={choice}>
              <input
                type="radio"
                name={`pack-${pack.key}`}
                checked={(choices.packs[pack.key] ?? "no") === choice}
                onChange={() => choosePack(pack.key, choice)}
              />
              {label}
            </label>
          ))}
        </fieldset>
      ))}

      <fieldset>
        <legend>Symptoms to track</legend>
        <p>
          On days you check in, a tracked symptom you don't mention counts as not there. You can track symptoms
          from any list.
        </p>
        {[{ key: "core", name: "Gut and general", symptoms: catalog.core }, ...catalog.packs].map((group) => (
          <div key={group.key}>
            <h2>{group.name}</h2>
            {group.symptoms.map((symptom) => (
              <label className="choice" key={symptom.key}>
                <input
                  type="checkbox"
                  checked={choices.symptoms.has(symptom.key)}
                  onChange={() => toggleSymptom(symptom.key)}
                />
                {symptom.label}
              </label>
            ))}
          </div>
        ))}
      </fieldset>
    </>
  );
}

// Every time zone the browser knows, with the current one kept in the list
// even if it's an alias the list leaves out.
function timezones(current: string): string[] {
  const zones = Intl.supportedValuesOf("timeZone");
  return zones.includes(current) ? zones : [current, ...zones];
}
