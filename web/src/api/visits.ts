// Doctor visits: the routes in app/api/doctor_visits.py.
import { request, type Schemas } from "./client";

export type Visit = Schemas["VisitOut"];
export type VisitIn = Schemas["VisitIn"];
export type Visits = Schemas["RecordedVisits"];

// As the API sets it.
export const MAX_NOTES = 2000;
export const MOST_DAYS_AHEAD = 366;

// Those still to come (today's included), soonest first, and those had,
// most recent first.
export function listVisits(): Promise<Visits> {
  return request("GET", "/doctor-visits");
}

export function addVisit(visit: VisitIn): Promise<Visit> {
  return request("POST", "/doctor-visits", visit);
}

// Replaces it as a whole.
export function editVisit(id: string, visit: VisitIn): Promise<Visit> {
  return request("PUT", `/doctor-visits/${id}`, visit);
}

export function deleteVisit(id: string): Promise<void> {
  return request("DELETE", `/doctor-visits/${id}`);
}
