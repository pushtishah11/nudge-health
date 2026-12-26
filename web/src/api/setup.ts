// Setting up after the first sign-in: the catalog to choose from, and
// POST /onboarding, which records consent and what to track.
import { request, type Schemas } from "./client";
import type { User } from "./auth";

export type Catalog = Schemas["CatalogOut"];
export type SetupChoices = Schemas["OnboardingIn"];
export type PackStatus = Schemas["PackStatus"];

export function getCatalog(): Promise<Catalog> {
  return request("GET", "/catalog");
}

export function finishSetup(choices: SetupChoices): Promise<User> {
  return request("POST", "/onboarding", choices);
}
