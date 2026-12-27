// Your data, on Settings: download a copy of everything, or delete the
// account and everything in it. Deleting can't be undone, so it waits until
// the person has typed the API's own words for it.
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";

import { CONFIRM, deleteAccount, EXPORT_ADDRESS } from "../api/account";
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
export const TYPE_IT = `To delete your account, type "${CONFIRM}".`;
export const DELETED = "Your account and everything in it have been deleted from Nudge.";

export function YourData() {
  const navigate = useNavigate();
  const [typed, setTyped] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const confirmed = typed.trim().toLowerCase() === CONFIRM;

  async function submit(event: FormEvent) {
    event.preventDefault();
    setDeleting(true);
    setError(null);
    try {
      await deleteAccount();
      // Sign-in is outside the gate, so nothing asks who this was again.
      navigate("/sign-in", { replace: true, state: { deleted: true } });
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) {
        // Signed out meanwhile, e.g. in another tab: sign-in says nothing more.
        navigate("/sign-in", { replace: true });
        return;
      }
      setDeleting(false);
      setError(errorText(failure));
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
        <label>
          {TYPE_IT}
          <input value={typed} autoComplete="off" onChange={(e) => setTyped(e.target.value)} />
        </label>
        <button type="submit" disabled={!confirmed || deleting}>
          Delete my account
        </button>
        {error && <p role="alert">{error}</p>}
      </form>
    </section>
  );
}
