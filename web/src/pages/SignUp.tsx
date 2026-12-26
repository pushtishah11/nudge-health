// Creating an account: just an email. Consent and what to track come at
// setup, once the emailed link has shown the person owns the address.
import { Link } from "react-router";

import { signUp } from "../api/auth";
import { EmailForm } from "./EmailForm";

export function SignUp() {
  // The browser's own time zone, so nobody has to pick one. It decides
  // which day a late-night reply counts for.
  const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  return (
    <main>
      <h1>Create your Nudge account</h1>
      <EmailForm
        button="Email me a link"
        send={(email) => signUp(email, timezone)}
        sent="Check your email for a link to finish signing up. It works once, for 15 minutes."
      />
      <p>
        Already have an account? <Link to="/sign-in">Sign in</Link>
      </p>
    </main>
  );
}
