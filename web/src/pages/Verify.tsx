// Using an emailed sign-in link. The token works once, so it is sent once.
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router";

import { verify } from "../api/auth";
import { ApiError } from "../api/client";
import { errorText } from "../errors";

export function Verify({ token }: { token: string }) {
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);
  // In development React runs effects twice to surface bugs. A ref survives
  // that, so the second run doesn't spend a token that's already used.
  const sent = useRef(false);

  useEffect(() => {
    if (sent.current) {
      return;
    }
    sent.current = true;
    verify(token)
      // replace: the link's address, token included, leaves the history.
      .then(() => navigate("/", { replace: true }))
      .catch((failure: unknown) =>
        setError(
          failure instanceof ApiError && failure.status === 400
            ? "This sign-in link has expired or was already used."
            : errorText(failure),
        ),
      );
  }, [token, navigate]);

  return (
    <main>
      <h1>Signing you in</h1>
      {error ? (
        <>
          <p role="alert">{error}</p>
          <p>
            <Link to="/sign-in">Get a new link</Link>
          </p>
        </>
      ) : (
        <p role="status">One moment…</p>
      )}
    </main>
  );
}
