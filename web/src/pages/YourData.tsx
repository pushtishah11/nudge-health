// Your data, on Settings: download a copy of everything, or ask to delete
// the account and everything in it. Deleting can't be undone, so asking
// waits until the person has typed the API's own words for it, and only
// emails a link: the link's page (DeleteAccount) is what deletes.
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";

import { askForDeleteLink, CONFIRM, EXPORT_ADDRESS } from "../api/account";
import { ApiError } from "../api/client";
import { errorText } from "../errors";

export const DOWNLOAD_ABOUT =
  "A copy of everything Nudge stores about you, as one file. Lab report PDFs aren't in it: each can be " +
  "downloaded from the Labs page.";
export const DELETE_ABOUT = [
  "Deleting your account deletes everything in it from Nudge: check-ins, messages, lab reports and their " +
    "PDFs, and the rest. It can't be undone, so download a copy first if you'd like one.",
  // Honest about what Nudge can't reach.
  "It deletes what Nudge stores. Message text and lab PDFs already sent to Anthropic's Claude to be read " +
    "are kept, if at all, under Anthropic's own terms.",
];
// Why it takes an email, so the extra step doesn't seem arbitrary.
export const BY_LINK =
  "We'll email you a link that deletes it, so your account can't be deleted from a computer you left signed in.";
export const TYPE_IT = `To delete your account, type "${CONFIRM}".`;
export const LINK_SENT = "Check your email for a link to delete your account. It works once, for 15 minutes.";
export const TOO_MANY_LINKS = "Too many links to delete this account. Please try again in an hour.";
export const DELETED = "Your account and everything in it have been deleted from Nudge.";

export function YourData() {
  const navigate = useNavigate();
  const [typed, setTyped] = useState("");
  const [asking, setAsking] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const confirmed = typed.trim().toLowerCase() === CONFIRM;

  async function submit(event: FormEvent) {
    event.preventDefault();
    setAsking(true);
    setSent(false);
    setError(null);
    try {
      await askForDeleteLink();
      // Cleared, so another link takes the words typed again.
      setTyped("");
      setSent(true);
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) {
        // Signed out meanwhile, e.g. in another tab.
        navigate("/sign-in", { replace: true });
        return;
      }
      setError(failure instanceof ApiError && failure.status === 429 ? TOO_MANY_LINKS : errorText(failure));
    } finally {
      setAsking(false);
    }
  }

  return (
    <section aria-labelledby="your-data">
      <h2 id="your-data">Your data</h2>
      <p>{DOWNLOAD_ABOUT}</p>
      <p>
        <a href={EXPORT_ADDRESS} download>
          Download my data
        </a>
      </p>
      <form onSubmit={submit} aria-label="Delete my account">
        {DELETE_ABOUT.map((line) => (
          <p key={line}>{line}</p>
        ))}
        <p>{BY_LINK}</p>
        <label>
          {TYPE_IT}
          <input value={typed} autoComplete="off" onChange={(e) => setTyped(e.target.value)} />
        </label>
        <button type="submit" disabled={!confirmed || asking}>
          Email me a link to delete it
        </button>
        {sent && <p role="status">{LINK_SENT}</p>}
        {error && <p role="alert">{error}</p>}
      </form>
    </section>
  );
}
