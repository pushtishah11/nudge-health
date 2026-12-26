// Setting up after the first sign-in: POST /onboarding, which records
// consent and what to track. The choices come from the catalog (catalog.ts).
import { request, type Schemas } from "./client";
import type { User } from "./auth";

export type SetupChoices = Schemas["OnboardingIn"];
export type PackStatus = Schemas["PackStatus"];

export function finishSetup(choices: SetupChoices): Promise<User> {
  return request("POST", "/onboarding", choices);
}
