// Signing up and in: the routes in app/api/auth.py.
import { request, type Schemas } from "./client";

export type User = Schemas["UserOut"];

// Both answer the same whether or not the email has an account, so the
// pages show one message either way.
export function signUp(email: string, timezone: string): Promise<unknown> {
  return request("POST", "/auth/sign-up", { email, timezone });
}

export function requestSignInLink(email: string): Promise<unknown> {
  return request("POST", "/auth/sign-in", { email });
}

// Uses the token from an emailed link (it works once) and starts a session:
// the API sets the cookie.
export function verify(token: string): Promise<User> {
  return request("POST", "/auth/verify", { token });
}

// Who is signed in. A 401 means nobody is.
export function getMe(): Promise<User> {
  return request("GET", "/auth/me");
}

// Ends this browser's session. Always succeeds, even if already signed out.
export function signOut(): Promise<void> {
  return request("POST", "/auth/sign-out");
}
