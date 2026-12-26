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
