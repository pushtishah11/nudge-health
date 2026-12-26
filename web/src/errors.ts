// What a person reads when a request fails. Fixed text, like every message
// the API sends: never the raw error.
import { ApiError } from "./api/client";

export const OFFLINE = "Couldn't reach Nudge. Check your connection and try again.";
export const SOMETHING_WENT_WRONG = "Something went wrong. Please try again.";

export function errorText(error: unknown): string {
  if (error instanceof ApiError && error.status === 0) {
    return OFFLINE;
  }
  return SOMETHING_WENT_WRONG;
}
