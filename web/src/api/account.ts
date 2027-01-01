// A person's whole account: the routes in app/api/account.py.
import { API_BASE, request } from "./client";

// Opened as a link: the API sends it as a file to save, so the browser
// downloads it with the sign-in cookie, and no script holds the data.
export const EXPORT_ADDRESS = `${API_BASE}/account/export`;

// The words the API requires before it emails a link to delete the account.
export const CONFIRM = "delete my account";

export function askForDeleteLink(): Promise<unknown> {
  return request("POST", "/account/delete-link", { confirm: CONFIRM });
}

// Uses the token from an emailed link. It needs no session: the link is enough.
export function deleteWithLink(token: string): Promise<void> {
  return request("POST", "/account/delete", { token });
}
