// Periods: the routes in app/api/periods.py.
import { request, type Schemas } from "./client";

export type Period = Schemas["PeriodOut"];
export type PeriodIn = Schemas["PeriodIn"];

// Newest first, each with its days and the days since the one before it.
export function listPeriods(): Promise<Period[]> {
  return request("GET", "/periods");
}

export function addPeriod(period: PeriodIn): Promise<Period> {
  return request("POST", "/periods", period);
}

// Replaces its dates, e.g. to say it has ended.
export function editPeriod(id: string, period: PeriodIn): Promise<Period> {
  return request("PUT", `/periods/${id}`, period);
}

export function deletePeriod(id: string): Promise<void> {
  return request("DELETE", `/periods/${id}`);
}
