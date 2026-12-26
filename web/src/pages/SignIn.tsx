// Signing in: ask for a link, or, when the page was opened from one, use it.
//
// The token is in the link after "#", which the browser never sends to a
// server, and using it takes a POST (in Verify), so an email scanner that
// opens every link can't use it up.
import { Link, useLocation } from "react-router";

import { requestSignInLink } from "../api/auth";
import { EmailForm } from "./EmailForm";
import { Verify } from "./Verify";

export function SignIn() {
  const token = new URLSearchParams(useLocation().hash.slice(1)).get("token");
  if (token) {
    return <Verify token={token} />;
  }
  return (
    <main>
      <h1>Sign in to Nudge</h1>
      <EmailForm
        button="Email me a link"
        send={requestSignInLink}
        sent="If that email has an account, a sign-in link is on its way. It works once, for 15 minutes."
      />
      <p>
        New to Nudge? <Link to="/sign-up">Create an account</Link>
      </p>
    </main>
  );
}
