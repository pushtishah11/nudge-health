// Setup, once, after the first sign-in: consent first, then which conditions
// and symptoms to track. Nothing about the person's health is saved before
// they agree here (the API refuses health data until consent is recorded).
import { useEffect, useState, type FormEvent } from "react";

import { ApiError } from "../api/client";
import { getCatalog, type Catalog } from "../api/catalog";
import { finishSetup, type PackStatus } from "../api/setup";
import { errorText } from "../errors";
import { useSignedIn } from "../SignedIn";

// Shown in full above the checkbox, so agreeing means having seen it.
export const CONSENT_TEXT = [
  "Nudge stores what you log: check-ins, symptoms, meals, and the messages you send it.",
  "To turn a message into something you can check, its text is sent to Anthropic's Claude. " +
    "Nothing is saved from it until you confirm.",
  "Your health data is never sold, and Nudge shows no ads.",
  "Nudge points out possible patterns. It doesn't diagnose or give medical advice.",
];

type PackChoice = PackStatus | "no";

export function Setup() {
  const { setUser, refreshUser } = useSignedIn();
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [consent, setConsent] = useState(false);
  const [name, setName] = useState("");
  const [timezone, setTimezone] = useState(() => Intl.DateTimeFormat().resolvedOptions().timeZone);
  const [packs, setPacks] = useState<Record<string, PackChoice>>({});
  const [symptoms, setSymptoms] = useState<Set<string>>(new Set());
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function load() {
    setLoadFailed(false);
    getCatalog()
      .then((loaded) => {
        setCatalog(loaded);
        // Everyone gets the core (gut) symptoms, ticked to start with.
        setSymptoms(new Set(loaded.core.map((s) => s.key)));
      })
      .catch(() => setLoadFailed(true));
  }
  useEffect(load, []);

  function choosePack(key: string, choice: PackChoice) {
    const pack = catalog?.packs.find((p) => p.key === key);
    const was = packs[key] ?? "no";
    setPacks({ ...packs, [key]: choice });
    // Turning a pack on ticks its symptoms; turning it off unticks them.
    // Moving between diagnosed and suspected leaves the ticks alone.
    if (pack && (was === "no") !== (choice === "no")) {
      const next = new Set(symptoms);
      for (const symptom of pack.symptoms) {
        if (choice === "no") next.delete(symptom.key);
        else next.add(symptom.key);
      }
      setSymptoms(next);
    }
  }

  function toggleSymptom(key: string) {
    const next = new Set(symptoms);
    if (!next.delete(key)) next.add(key);
    setSymptoms(next);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const user = await finishSetup({
        consent: true,
        name: name.trim() || null,
        timezone,
        packs: Object.entries(packs)
          .filter((entry): entry is [string, PackStatus] => entry[1] !== "no")
          .map(([key, status]) => ({ key, status })),
        symptoms: [...symptoms].sort(),
      });
      // The person is set up now: the gate (SignedIn) takes them home.
      setUser(user);
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 409) {
        // Already set up, e.g. in another tab: ask again, and the gate
        // takes them home.
        refreshUser();
        return;
      }
      setSaving(false);
      setError(
        failure instanceof ApiError && failure.status === 422
          ? "Some of this couldn't be saved. Please check it and try again."
          : errorText(failure),
      );
    }
  }

  if (loadFailed) {
    return (
      <main>
        <h1>Set up Nudge</h1>
        <p role="alert">Couldn't load the list of symptoms.</p>
        <button type="button" onClick={load}>
          Try again
        </button>
      </main>
    );
  }
  if (!catalog) {
    return (
      <main>
        <h1>Set up Nudge</h1>
        <p role="status">Loading…</p>
      </main>
    );
  }

  return (
    <main>
      <h1>Set up Nudge</h1>
      <form onSubmit={submit}>
        <fieldset>
          <legend>Before you start</legend>
          {CONSENT_TEXT.map((line) => (
            <p key={line}>{line}</p>
          ))}
          <label className="choice">
            <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
            I agree to Nudge storing and using my health data this way.
          </label>
        </fieldset>

        <fieldset>
          <legend>About you</legend>
          <label>
            What should Nudge call you? (optional)
            <input value={name} maxLength={100} autoComplete="given-name" onChange={(e) => setName(e.target.value)} />
          </label>
          <label>
            Time zone (it decides which day a late reply counts for)
            <select value={timezone} onChange={(e) => setTimezone(e.target.value)}>
              {timezones(timezone).map((zone) => (
                <option key={zone}>{zone}</option>
              ))}
            </select>
          </label>
        </fieldset>

        {catalog.packs.map((pack) => (
          <fieldset key={pack.key}>
            <legend>{pack.name}</legend>
            {(
              [
                ["no", "Not for me"],
                ["diagnosed", "Yes, diagnosed"],
                ["suspected", "Not diagnosed, but I'd like to track it"],
              ] as const
            ).map(([choice, label]) => (
              <label className="choice" key={choice}>
                <input
                  type="radio"
                  name={`pack-${pack.key}`}
                  checked={(packs[pack.key] ?? "no") === choice}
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
            On days you check in, a tracked symptom you don't mention counts as not there. You can track
            symptoms from any list.
          </p>
          {[{ key: "core", name: "Gut and general", symptoms: catalog.core }, ...catalog.packs].map((group) => (
            <div key={group.key}>
              <h2>{group.name}</h2>
              {group.symptoms.map((symptom) => (
                <label className="choice" key={symptom.key}>
                  <input
                    type="checkbox"
                    checked={symptoms.has(symptom.key)}
                    onChange={() => toggleSymptom(symptom.key)}
                  />
                  {symptom.label}
                </label>
              ))}
            </div>
          ))}
        </fieldset>

        <button type="submit" disabled={!consent || saving}>
          Finish setup
        </button>
        {!consent && <p>Agree to how Nudge uses your data to finish setup.</p>}
        {error && <p role="alert">{error}</p>}
      </form>
    </main>
  );
}

// Every time zone the browser knows, with the current one kept in the list
// even if it's an alias the list leaves out.
function timezones(current: string): string[] {
  const zones = Intl.supportedValuesOf("timeZone");
  return zones.includes(current) ? zones : [current, ...zones];
}
