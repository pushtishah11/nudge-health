// Setup, once, after the first sign-in: consent first, then which conditions
// and symptoms to track. Nothing about the person's health is saved before
// they agree here (the API refuses health data until consent is recorded).
import { useEffect, useState, type FormEvent } from "react";

import { ApiError } from "../api/client";
import { getCatalog, type Catalog } from "../api/catalog";
import { finishSetup } from "../api/setup";
import { errorText } from "../errors";
import { useSignedIn } from "../SignedIn";
import { asSent, NUDGE_OFF, problemWith, TrackingChoices, type Choices } from "./TrackingChoices";

// Shown in full above the checkbox, so agreeing means having seen it.
export const CONSENT_TEXT = [
  "Nudge stores what you log: check-ins, symptoms, meals, and the messages you send it.",
  "To turn a message into something you can check, its text is sent to Anthropic's Claude. " +
    "Nothing is saved from it until you confirm.",
  "Your health data is never sold, and Nudge shows no ads.",
  "Nudge points out possible patterns. It doesn't diagnose or give medical advice.",
];

export function Setup() {
  const { setUser, refreshUser } = useSignedIn();
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [consent, setConsent] = useState(false);
  const [choices, setChoices] = useState<Choices>(() => ({
    name: "",
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    ...NUDGE_OFF,
    packs: {},
    symptoms: new Set(),
  }));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function load() {
    setLoadFailed(false);
    getCatalog()
      .then((loaded) => {
        setCatalog(loaded);
        // Everyone gets the core (gut) symptoms, ticked to start with.
        setChoices((choices) => ({ ...choices, symptoms: new Set(loaded.core.map((s) => s.key)) }));
      })
      .catch(() => setLoadFailed(true));
  }
  useEffect(load, []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const problem = problemWith(choices);
    if (problem) {
      setError(problem);
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const user = await finishSetup({ consent: true, ...asSent(choices) });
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

        <TrackingChoices catalog={catalog} choices={choices} onChange={setChoices} />

        <button type="submit" disabled={!consent || saving}>
          Finish setup
        </button>
        {!consent && <p>Agree to how Nudge uses your data to finish setup.</p>}
        {error && <p role="alert">{error}</p>}
      </form>
    </main>
  );
}

