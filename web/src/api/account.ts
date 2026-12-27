// A person's whole account: the routes in app/api/account.py.
import { API_BASE, request } from "./client";

// Opened as a link: the API sends it as a file to save, so the browser
// downloads it with the sign-in cookie, and no script holds the data.
export const EXPORT_ADDRESS = `${API_BASE}/account/export`;

// The words the API requires before it deletes anything.
export const CONFIRM = "delete my account";

export function deleteAccount(): Promise<void> {
  return request("DELETE", "/account", { confirm: CONFIRM });
}
