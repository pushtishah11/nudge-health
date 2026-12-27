// Uploading lab report PDFs on the Labs page, and the uploads waiting under
// "To check". The PDFs are a few made-up bytes: the fake API never opens them.
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { MAX_PDF_BYTES, type LabDraft } from "../api/labs";
import { OFFLINE, SOMETHING_WENT_WRONG } from "../errors";
import { fakeApi, renderAt, type Call } from "../test/helpers";
import {
  CANT_READ_NOW,
  COULDNT_READ,
  NOT_A_PDF,
  NOT_READ,
  NOTHING_READ,
  READING,
  resultsRead,
  TO_CHECK_ABOUT,
  TOO_LARGE,
  TOO_MANY,
  UPLOAD_ABOUT,
} from "./Labs";

beforeEach(() => {
  // Evening of the 21st in UTC is already the 22nd in Kolkata.
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-12-21T20:00:00Z"));
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const USER = { id: "u1", email: "made-up@example.com", name: "Asha", timezone: "Asia/Kolkata", set_up: true };
const CATALOG = { core: [], meal_tags: [], core_markers: [], packs: [] };
const TSH = { marker: "TSH", marker_key: "tsh", value: "4.31", unit: "mIU/L", low: "0.40", high: "4.0", page: 1 };
const READ: LabDraft = {
  id: "d1", status: "extracted", uploaded_at: "2026-12-21T20:00:00Z",
  draft: { collected_on: "2026-12-03", lab_name: "Made-up Labs", results: [TSH] },
};
const pdf = (name = "report.pdf", type = "application/pdf") => new File(["%PDF-1.7 made-up"], name, { type });

type Answers = Parameters<typeof fakeApi>[0];
const lists = (drafts: LabDraft[] = []): Answers => ({
  "GET /auth/me": { status: 200, body: USER },
  "GET /catalog": { status: 200, body: CATALOG },
  "GET /lab-reports": { status: 200, body: [] },
  "GET /lab-reports/drafts": { status: 200, body: drafts },
});

async function showLabs(drafts: LabDraft[] = [], answers: Answers = {}) {
  const calls = fakeApi({ ...lists(drafts), ...answers });
  renderAt("/labs");
  await screen.findByText(UPLOAD_ABOUT);
  return calls;
}
const picker = () => screen.getByLabelText("Upload a PDF of a lab report") as HTMLInputElement;
const toCheck = () => within(screen.getByRole("region", { name: "To check" }));
const upload = (name: string) => within(screen.getByRole("article", { name }));
const sent = (calls: Call[]) => calls.filter((c) => c.method !== "GET");

test("an upload says it's being read, then waits under To check with its PDF", async () => {
  await showLabs();
  const calls: Call[] = [];
  let answer: (response: Response) => void = () => {};
  const after = fakeApi(lists([READ]));
  const answerLists = vi.mocked(fetch);
  vi.stubGlobal("fetch", vi.fn((url: string, init: RequestInit) => {
    if (init.method !== "POST") return answerLists(url, init);
    calls.push({ method: "POST", path: url, body: init.body, type: (init.headers as Record<string, string>)["Content-Type"] });
    return new Promise<Response>((resolve) => { answer = resolve; });
  }));
  const file = pdf();

  await userEvent.upload(picker(), file);

  expect(screen.getByRole("status").textContent).toBe(READING);
  expect(picker()).toHaveProperty("disabled", true);
  expect(calls).toEqual([{ method: "POST", path: "/api/lab-reports/upload", body: file, type: "application/pdf" }]);

  answer(new Response(JSON.stringify(READ), { status: 201 }));

  expect(await screen.findByRole("region", { name: "To check" })).toBeDefined();
  expect(screen.queryByRole("status")).toBeNull();
  expect(picker()).toHaveProperty("disabled", false);
  expect(toCheck().getByText(TO_CHECK_ABOUT)).toBeDefined();
  // The day it was uploaded is the person's own: the 22nd in Kolkata.
  const waiting = upload("Uploaded Tue 22 Dec 2026");
  expect(waiting.getByText(resultsRead(1))).toBeDefined();
  const link = waiting.getByRole("link", { name: "Open the PDF" });
  expect([link.getAttribute("href"), link.getAttribute("target")]).toEqual(["/api/lab-reports/d1/file", "_blank"]);
  // The lists come from the API again, so the order is always its own.
  expect(after.map((c) => c.path).sort()).toEqual(["/catalog", "/lab-reports", "/lab-reports/drafts"]);
});

test("a PDF whose type the browser didn't fill in is still sent, as a PDF", async () => {
  const calls = await showLabs([], { "POST /lab-reports/upload": { status: 201, body: READ } });
  const file = pdf("REPORT.PDF", "");

  await userEvent.upload(picker(), file);

  await waitFor(() => expect(sent(calls)).toEqual([
    { method: "POST", path: "/lab-reports/upload", body: file, type: "application/pdf" },
  ]));
});

test("the picker is emptied after each pick, so the same PDF can be picked again", async () => {
  const calls = await showLabs([], { "POST /lab-reports/upload": { status: 201, body: READ } });
  const input = picker();
  let cleared = false;
  Object.defineProperty(input, "value", { configurable: true, get: () => "", set: (v) => { cleared = v === ""; } });

  fireEvent.change(input, { target: { files: [pdf()] } });

  expect(cleared).toBe(true);
  await waitFor(() => expect(sent(calls)).toHaveLength(1));
  await waitFor(() => expect(input).toHaveProperty("disabled", false));
});

test("a file that isn't a PDF, or is too large, is refused before sending", async () => {
  const calls = await showLabs();
  const large = pdf();
  Object.defineProperty(large, "size", { value: MAX_PDF_BYTES + 1 });

  // As if the browser let any file be picked.
  fireEvent.change(picker(), { target: { files: [pdf("photo.png", "image/png")] } });
  expect(screen.getByRole("alert").textContent).toBe(NOT_A_PDF);
  fireEvent.change(picker(), { target: { files: [pdf("notes.txt", "")] } });
  expect(screen.getByRole("alert").textContent).toBe(NOT_A_PDF);
  // The browser's type wins over the name when it gave one.
  fireEvent.change(picker(), { target: { files: [pdf("photo.pdf", "image/png")] } });
  expect(screen.getByRole("alert").textContent).toBe(NOT_A_PDF);
  fireEvent.change(picker(), { target: { files: [large] } });
  expect(screen.getByRole("alert").textContent).toBe(TOO_LARGE);

  expect(sent(calls)).toEqual([]);
});

test("a problem with the last pick goes once a PDF is picked", async () => {
  await showLabs([], { "POST /lab-reports/upload": { status: 201, body: READ } });
  // As if the browser let any file be picked.
  const anyFile = userEvent.setup({ applyAccept: false });
  await anyFile.upload(picker(), pdf("photo.png", "image/png"));
  expect(screen.getByRole("alert").textContent).toBe(NOT_A_PDF);

  await anyFile.upload(picker(), pdf());

  expect(screen.queryByRole("alert")).toBeNull();
  await waitFor(() => expect(picker()).toHaveProperty("disabled", false));
});

test("the size limit is the API's (MAX_PDF_BYTES in app/api/lab_uploads.py), as TOO_LARGE says", () => {
  expect(MAX_PDF_BYTES).toBe(10 * 1024 * 1024);
  expect(TOO_LARGE).toContain("10 MB");
});

test("a PDF at the size limit is sent", async () => {
  const calls = await showLabs([], { "POST /lab-reports/upload": { status: 201, body: READ } });
  const file = pdf();
  Object.defineProperty(file, "size", { value: MAX_PDF_BYTES });

  await userEvent.upload(picker(), file);

  await waitFor(() => expect(sent(calls)).toHaveLength(1));
});

test.each([
  [{ status: 413 }, TOO_LARGE],
  [{ status: 415 }, NOT_A_PDF],
  [{ status: 429 }, TOO_MANY],
  [{ status: 503 }, CANT_READ_NOW],
  [{ status: 500 }, SOMETHING_WENT_WRONG],
  ["offline" as const, OFFLINE],
])("when an upload doesn't work, the page says why in its own words and loads again", async (answer, text) => {
  await showLabs();
  // Some of these keep the PDF, so what's waiting is loaded again, not guessed at.
  const after = fakeApi({ ...lists([{ ...READ, status: "uploaded", draft: null }]), "POST /lab-reports/upload": answer });

  await userEvent.upload(picker(), pdf());

  expect((await screen.findByRole("alert")).textContent).toBe(text);
  expect(await screen.findByRole("region", { name: "To check" })).toBeDefined();
  expect(after.map((c) => `${c.method} ${c.path}`)).toContain("GET /lab-reports/drafts");
});

test("each upload says what was read from it, in the API's order", async () => {
  await showLabs([
    READ,
    { ...READ, id: "d2", uploaded_at: "2026-12-20T09:00:00Z", draft: { collected_on: null, lab_name: null, results: [] } },
    { ...READ, id: "d3", uploaded_at: "2026-12-19T09:00:00Z", status: "failed", draft: null },
    { ...READ, id: "d4", uploaded_at: "2026-12-18T09:00:00Z", status: "uploaded", draft: null },
  ]);

  const articles = toCheck().getAllByRole("article");
  expect(articles.map((a) => [a.querySelector("h3")!.textContent, a.querySelector("p")!.textContent])).toEqual([
    ["Uploaded Tue 22 Dec 2026", resultsRead(1)],
    ["Uploaded Sun 20 Dec 2026", NOTHING_READ],
    ["Uploaded Sat 19 Dec 2026", COULDNT_READ],
    ["Uploaded Fri 18 Dec 2026", NOT_READ],
  ]);
  expect(resultsRead(2)).toBe("2 results read from the PDF, waiting for you to check.");
});

test("with nothing waiting, there's no To check", async () => {
  await showLabs();
  expect(screen.queryByRole("region", { name: "To check" })).toBeNull();
});

test("discarding an upload asks first, and Keep keeps it", async () => {
  const calls = await showLabs([READ], { "DELETE /lab-reports/d1": { status: 204 } });
  const waiting = () => upload("Uploaded Tue 22 Dec 2026");

  await userEvent.click(waiting().getByRole("button", { name: "Discard" }));
  expect(waiting().getByText("Discard this upload and its PDF?")).toBeDefined();
  await userEvent.click(waiting().getByRole("button", { name: "Keep" }));
  expect(waiting().queryByText(/Discard this upload/)).toBeNull();
  expect(sent(calls)).toEqual([]);

  await userEvent.click(waiting().getByRole("button", { name: "Discard" }));
  await userEvent.click(waiting().getByRole("button", { name: "Discard" }));

  await waitFor(() => expect(screen.queryByRole("region", { name: "To check" })).toBeNull());
  expect(sent(calls)).toEqual([{ method: "DELETE", path: "/lab-reports/d1", body: undefined }]);
});

test("an upload already gone when it's discarded means the page is out of date, so it loads again", async () => {
  await showLabs([READ]);
  await userEvent.click(upload("Uploaded Tue 22 Dec 2026").getByRole("button", { name: "Discard" }));
  const after = fakeApi({ ...lists(), "DELETE /lab-reports/d1": { status: 404 } });

  await userEvent.click(upload("Uploaded Tue 22 Dec 2026").getByRole("button", { name: "Discard" }));

  await waitFor(() => expect(screen.queryByRole("region", { name: "To check" })).toBeNull());
  expect(after.map((c) => c.method)).toEqual(["DELETE", "GET", "GET", "GET"]);
  expect(screen.queryByRole("alert")).toBeNull();
});

test("a discard that doesn't go through says so beside the upload", async () => {
  await showLabs([READ], { "DELETE /lab-reports/d1": "offline" });
  await userEvent.click(upload("Uploaded Tue 22 Dec 2026").getByRole("button", { name: "Discard" }));

  await userEvent.click(upload("Uploaded Tue 22 Dec 2026").getByRole("button", { name: "Discard" }));

  expect(await upload("Uploaded Tue 22 Dec 2026").findByText(OFFLINE)).toBeDefined();
});
