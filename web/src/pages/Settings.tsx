// Settings: changing what a person chose at setup, with the same fields
// (TrackingChoices). The API works out what changed and keeps the history,
// so the page only says when a change starts counting.
import { useEffect, useState, type FormEvent } from "react";

import { getCatalog, type Catalog } from "../api/catalog";
import { ApiError } from "../api/client";
import { getSettings, saveSettings, type Settings as SavedSettings } from "../api/settings";
import { errorText } from "../errors";
import { useSignedIn } from "../SignedIn";
import { asSent, problemWith, TrackingChoices, type Choices } from "./TrackingChoices";
import { YourData } from "./YourData";

export const WHEN_IT_COUNTS =
  "A symptom you add is tracked from today, or from tomorrow if you've already checked in today. One you " +
  "take off stops from tomorrow. Days you've already logged keep what they said.";
export const CANT_SAVE = "Some of this couldn't be saved. Please check it and try again.";
export const SAVED = "Saved.";

function asChoices(settings: SavedSettings): Choices {
  return {
    name: settings.name ?? "",
    timezone: settings.timezone,
    nudgeOn: settings.nudge_on,
    nudgeAt: settings.nudge_at,
    packs: Object.fromEntries(settings.packs.map((pack) => [pack.key, pack.status])),
    symptoms: new Set(settings.symptoms),
  };
}

export function Settings() {
  const { user, setUser } = useSignedIn();
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [choices, setChoices] = useState<Choices | null>(null);
  const [loadFailed, setLoadFailed] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Asked again only after a load failed, so no earlier answer can arrive late.
  useEffect(() => {
    setLoadFailed(null);
    Promise.all([getCatalog(), getSettings()]).then(
      ([loadedCatalog, settings]) => {
        setCatalog(loadedCatalog);
        setChoices(asChoices(settings));
      },
      (failure) => setLoadFailed(errorText(failure)),
    );
  }, [attempt]);

  function change(next: Choices) {
    setChoices(next);
    setSaved(false);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setSaved(false);
    const problem = problemWith(choices!);
    if (problem) {
      setError(problem);
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const settings = await saveSettings(asSent(choices!));
      setChoices(asChoices(settings));
      setSaved(true);
      // The rest of the dashboard works out "today" from the person's time zone.
      setUser({ ...user, name: settings.name, timezone: settings.timezone });
    } catch (failure) {
      setError(failure instanceof ApiError && failure.status === 422 ? CANT_SAVE : errorText(failure));
    } finally {
      setSaving(false);
    }
  }

  let body;
  if (loadFailed) {
    body = (
      <>
        <p role="alert">{loadFailed}</p>
        <button type="button" onClick={() => setAttempt((n) => n + 1)}>
          Try again
        </button>
      </>
    );
  } else if (!catalog || !choices) {
    body = <p role="status">Loading…</p>;
  } else {
    body = (
      <form onSubmit={submit} aria-label="What you track">
        <p>{WHEN_IT_COUNTS}</p>
        <TrackingChoices catalog={catalog} choices={choices} onChange={change} />
        <button type="submit" disabled={saving}>
          Save changes
        </button>
        {saved && <p role="status">{SAVED}</p>}
        {error && <p role="alert">{error}</p>}
      </form>
    );
  }

  return (
    <main>
      <h1>Settings</h1>
      {body}
      {/* Needs nothing loaded, so it's there even if what you track isn't. */}
      <YourData />
    </main>
  );
}
