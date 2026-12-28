// Lab reports, typed in or uploaded as a PDF: the routes in
// app/api/lab_reports.py and app/api/lab_uploads.py.
import { API_BASE, request, sendFile, type Schemas } from "./client";

export type LabReport = Schemas["LabReportOut"];
export type LabResult = Schemas["LabResultOut"];
export type LabReportIn = Schemas["LabReportIn"];
export type LabResultIn = Schemas["LabResultIn"];
// An uploaded report waiting to be checked, with what was read from it.
export type LabDraft = Schemas["LabDraftOut"];
export type DraftResult = Schemas["DraftResult"];
// One test across the reports, its results oldest first.
export type TestHistory = Schemas["MarkerHistory"];

// The API's limits, so the form stops at the same place.
export const MAX_RESULTS = 100;
export const MAX_NAME = 200;
export const MAX_VALUE = 100;
export const MAX_UNIT = 50;
export const MAX_PDF_BYTES = 10 * 1024 * 1024;

// The same rule as plain_number in app/labs/ranges.py: "4.31", "12", "-0.5".
// Only a range end has to be one; the API checks again either way.
export const isPlainNumber = (text: string) => /^-?\d+(\.\d+)?$/.test(text.trim());

// Newest first, by the day the sample was taken.
export function listReports(): Promise<LabReport[]> {
  return request("GET", "/lab-reports");
}

// Each listed test on two or more reports, in the catalog's order. The API
// lines them up by the test chosen from the list, never by the name printed.
export function listByTest(): Promise<TestHistory[]> {
  return request("GET", "/lab-reports/by-test");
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

// Sends the PDF, then waits while it's read, which can take a minute or two.
export function uploadReport(pdf: File): Promise<LabDraft> {
  return sendFile("/lab-reports/upload", pdf, "application/pdf");
}

// Uploads not yet checked, newest first.
export function listDrafts(): Promise<LabDraft[]> {
  return request("GET", "/lab-reports/drafts");
}

// Saves an upload as the person checked it; it then joins listReports.
export function confirmDraft(id: string, report: LabReportIn): Promise<LabReport> {
  return request("POST", `/lab-reports/${id}/confirm`, report);
}

// Where the browser opens an upload's PDF.
export const pdfAddress = (id: string) => `${API_BASE}/lab-reports/${id}/file`;
