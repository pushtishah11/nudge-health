// The one form sign-up and sign-in share: an email address, a button, and
// what happened. Each page passes in what to send and what to say after.
import { useState, type FormEvent } from "react";

import { ApiError } from "../api/client";
import { errorText } from "../errors";

// The API refuses a network that has asked for too many links this hour
// (app/sign_in_limit.py), whatever the email, so this never says whether
// the email has an account either.
const TOO_MANY_LINKS = "Too many sign-in requests from this network. Please try again in an hour.";

type Props = {
  button: string;
  send: (email: string) => Promise<unknown>;
  // Shown once the request is accepted. It never says whether the email
  // has an account.
  sent: string;
};

export function EmailForm({ button, send, sent }: Props) {
  const [email, setEmail] = useState("");
  const [state, setState] = useState<"idle" | "sending" | "sent">("idle");
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setState("sending");
    setError(null);
    try {
      // No trim needed: an email field drops spaces at either end itself.
      await send(email);
      setState("sent");
    } catch (failure) {
      // The email stays in the box, to send again later.
      setState("idle");
      setError(problemWith(failure));
    }
  }

  function problemWith(failure: unknown): string {
    if (failure instanceof ApiError && failure.status === 422) return "That doesn't look like an email address.";
    if (failure instanceof ApiError && failure.status === 429) return TOO_MANY_LINKS;
    return errorText(failure);
  }

  if (state === "sent") {
    return <p role="status">{sent}</p>;
  }
  return (
    <form onSubmit={submit}>
      <label>
        Email
        <input
          type="email"
          autoComplete="email"
          required
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />
      </label>
      <button type="submit" disabled={state === "sending"}>
        {button}
      </button>
      {error && <p role="alert">{error}</p>}
    </form>
  );
}
