// Trends: the route in app/api/trends.py. Every date in the range comes
// back, checked in or not, so the charts never fill gaps themselves.
import { request, type Schemas } from "./client";

export type Trends = Schemas["Trends"];
export type TrendDay = Schemas["TrendDay"];
export type SymptomTrend = Schemas["SymptomTrend"];
export type MedicineTrend = Schemas["MedicineTrend"];
export type TrendActivity = Schemas["TrendActivity"];

export function getTrends(from: string, to: string): Promise<Trends> {
  return request("GET", `/trends?from=${from}&to=${to}`);
}
