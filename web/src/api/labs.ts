// Lab reports typed in by hand: the routes in app/api/lab_reports.py.
import { request, type Schemas } from "./client";

export type LabReport = Schemas["LabReportOut"];
export type LabResult = Schemas["LabResultOut"];
export type LabReportIn = Schemas["LabReportIn"];
export type LabResultIn = Schemas["LabResultIn"];

// The API's limits, so the form stops at the same place.
export const MAX_RESULTS = 100;
export const MAX_NAME = 200;
export const MAX_VALUE = 100;
export const MAX_UNIT = 50;

// The same rule as plain_number in app/labs/ranges.py: "4.31", "12", "-0.5".
// Only a range end has to be one; the API checks again either way.
export const isPlainNumber = (text: string) => /^-?\d+(\.\d+)?$/.test(text.trim());

// Newest first, by the day the sample was taken.
export function listReports(): Promise<LabReport[]> {
  return request("GET", "/lab-reports");
}

export function addReport(report: LabReportIn): Promise<LabReport> {
  return request("POST", "/lab-reports", report);
}

// Replaces the whole report, results included.
export function editReport(id: string, report: LabReportIn): Promise<LabReport> {
  return request("PUT", `/lab-reports/${id}`, report);
}

export function deleteReport(id: string): Promise<void> {
  return request("DELETE", `/lab-reports/${id}`);
}
