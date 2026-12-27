// The gate in front of every page that needs a signed-in, set-up person,
// and the frame around those pages (name, menu, sign out).
//
// It asks the API who is signed in, once, and decides where they belong:
// signed out -> sign-in; not set up -> setup (and only setup); set up ->
// anywhere but setup. Pages inside read the person with useSignedIn().
// Setup doesn't navigate when it's done: it hands the gate the updated
// person, and the gate moves on, so this stays the one place that decides.
import { useCallback, useEffect, useState } from "react";
import { Link, Navigate, Outlet, useLocation, useNavigate, useOutletContext } from "react-router";

import { getMe, signOut, type User } from "./api/auth";
import { ApiError } from "./api/client";
import { errorText } from "./errors";

type SignedInContext = {
  user: User;
  // For setup and settings: the person as the API now has them.
  setUser: (user: User) => void;
  // Ask the API again, e.g. when setup turns out to be done already.
  refreshUser: () => void;
};

export function useSignedIn(): SignedInContext {
  return useOutletContext<SignedInContext>();
}

type State =
  | { kind: "loading" }
  | { kind: "signed-out" }
  | { kind: "failed"; message: string }
  | { kind: "ready"; user: User };

export function SignedIn() {
  const [state, setState] = useState<State>({ kind: "loading" });
  const { pathname } = useLocation();

  const refreshUser = useCallback(() => {
    setState({ kind: "loading" });
    getMe()
      .then((user) => setState({ kind: "ready", user }))
      .catch((failure: unknown) =>
        setState(
          failure instanceof ApiError && failure.status === 401
            ? { kind: "signed-out" }
            : { kind: "failed", message: errorText(failure) },
        ),
      );
  }, []);
  useEffect(refreshUser, [refreshUser]);

  switch (state.kind) {
    case "loading":
      return (
        <main>
          <p role="status">Loading…</p>
        </main>
      );
    case "signed-out":
      return <Navigate to="/sign-in" replace />;
    case "failed":
      return (
        <main>
          <p role="alert">{state.message}</p>
          <button type="button" onClick={refreshUser}>
            Try again
          </button>
        </main>
      );
  }

  const { user } = state;
  const atSetup = pathname === "/setup";
  if (!user.set_up && !atSetup) {
    return <Navigate to="/setup" replace />;
  }
  if (user.set_up && atSetup) {
    return <Navigate to="/" replace />;
  }
  const context: SignedInContext = { user, setUser: (next) => setState({ kind: "ready", user: next }), refreshUser };
  return (
    <>
      <Header showMenu={user.set_up} />
      <Outlet context={context} />
    </>
  );
}

function Header({ showMenu }: { showMenu: boolean }) {
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);

  async function leave() {
    setError(null);
    try {
      await signOut();
      navigate("/sign-in", { replace: true });
    } catch (failure) {
      setError(errorText(failure));
    }
  }

  return (
    <header>
      <span className="name">Nudge</span>
      {showMenu && (
        <nav aria-label="Main">
          <Link to="/">Today</Link> <Link to="/trends">Trends</Link> <Link to="/patterns">Patterns</Link>{" "}
          <Link to="/labs">Labs</Link> <Link to="/periods">Periods</Link> <Link to="/medicines">Medicines</Link>{" "}
          <Link to="/doctor">For my doctor</Link> <Link to="/settings">Settings</Link>
        </nav>
      )}
      <button type="button" onClick={leave}>
        Sign out
      </button>
      {error && <p role="alert">{error}</p>}
    </header>
  );
}
