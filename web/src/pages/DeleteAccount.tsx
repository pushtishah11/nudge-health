// Deleting an account, opened from the emailed link.
//
// The token is in the link after "#", which the browser never sends to a
// server, and deleting takes pressing the button (a POST), so an email
// scanner that opens every link can't delete anything. The page is outside
// the sign-in gate: the link is enough, on whatever device it's opened.
import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router";

import { deleteWithLink } from "../api/account";
import { ApiError } from "../api/client";
import { errorText } from "../errors";
import { DELETE_ABOUT } from "./YourData";

export const NO_LINK = "To delete your account, open the link we emailed you.";
export const LINK_USED = "This link has expired or was already used.";

export function DeleteAccount() {
  const location = useLocation();
  const navigate = useNavigate();
  const token = new URLSearchParams(location.hash.slice(1)).get("token");
  const [deleting, setDeleting] = useState(false);
  const [used, setUsed] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!token) {
      return;
    }
    setDeleting(true);
    setError(null);
    try {
      await deleteWithLink(token);
      // replace: the link's address, token included, leaves the history.
      navigate("/sign-in", { replace: true, state: { deleted: true } });
    } catch (failure) {
      setDeleting(false);
      if (failure instanceof ApiError && failure.status === 400) {
        setUsed(true);
      } else {
        setError(errorText(failure));
      }
    }
  }

  if (!token || used) {
    return (
      <main>
        <h1>Delete your Nudge account</h1>
        {used ? <p role="alert">{LINK_USED}</p> : <p>{NO_LINK}</p>}
        <p>
          A new link can be asked for in <Link to="/settings">Settings</Link>.
        </p>
      </main>
    );
  }

  return (
    <main>
      <h1>Delete your Nudge account</h1>
      <form onSubmit={submit} aria-label="Delete my account">
        {DELETE_ABOUT.map((line) => (
          <p key={line}>{line}</p>
        ))}
        <button type="submit" disabled={deleting}>
          Delete my account
        </button>
        {error && <p role="alert">{error}</p>}
      </form>
      <p>
        <Link to="/">Keep my account</Link>
      </p>
    </main>
  );
}
