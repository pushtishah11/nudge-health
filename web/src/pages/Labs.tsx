// Labs: the person's lab reports, newest first. Each result is compared only
// with the range printed on its own report, and the API says where it sits
// (below, within or above), so that rule lives in one place:
// app/labs/ranges.py. A report can be added, edited or deleted.
//
// Below the reports, each listed test that's on two or more of them is
// shown across them, oldest first, as the API lines them up
// (app/labs/history.py). Its rows use the same cells as a report's, so a
// result can't read differently in the two places.
//
// A PDF can be uploaded instead. The AI reads it into a draft, and the
// upload waits under "To check" until the person has checked it; until then
// nothing from it is shown as a result.
import { useEffect, useState, type ChangeEvent } from "react";

import { getCatalog, type Catalog } from "../api/catalog";
import { ApiError } from "../api/client";
import {
  addReport,
  confirmDraft,
  deleteReport,
  editReport,
  listByTest,
  listDrafts,
  listReports,
  MAX_PDF_BYTES,
  pdfAddress,
  uploadReport,
  type LabDraft,
  type LabReport,
  type LabReportIn,
  type LabResult,
  type TestHistory,
} from "../api/labs";
import { dateIn, dayWithYear } from "../dates";
import { errorText } from "../errors";
import { useSignedIn } from "../SignedIn";
import { LabReportForm } from "./LabReportForm";

export const ABOUT =
  "Results from your lab reports, typed in or read from a PDF and checked by you. Each one is compared only " +
  "with the range printed on its own report: below, within or above it. Labs use different ranges, so one " +
  "report's range is never used for another. A result that isn't a plain number, or has no range, is shown as " +
  "typed and not compared.";
export const NONE_YET =
  "No lab reports yet. You can upload a PDF of one, or type one in from a printed report or a photo of it.";
export const CANT_SAVE = "That report couldn't be saved. Check it and try again.";
export const BY_TEST_ABOUT =
  "Each test that's on two or more of your reports, oldest first. Every result is compared only with the range on " +
  "its own report, so the range can change from row to row. Only tests chosen from the list line up here: one " +
  "typed in by its name stays on its report.";

export const UPLOAD_ABOUT =
  "The PDF is sent to Claude, Anthropic's AI, to read the results into a draft. You check every value against the " +
  "PDF before anything is saved.";
export const READING = "Reading your report… This can take a minute or two.";
export const NOT_A_PDF = "Choose a PDF file.";
export const TOO_LARGE = "That PDF is over 10 MB, which is too large to upload. You can type the report in instead.";
export const TOO_MANY = "That's a lot of reports for one day. Please try again tomorrow, or type this one in.";
export const CANT_READ_NOW =
  "Reports can't be read right now. Your PDF is saved under To check, and you can type the report in from it.";
export const TO_CHECK_ABOUT = "Nothing from an upload is saved until you've checked it.";
export const NOTHING_READ = "No results could be read from this PDF. You can type the report in from it.";
export const COULDNT_READ = "This PDF couldn't be read. You can type the report in from it.";
export const NOT_READ = "This PDF hasn't been read. You can type the report in from it.";
export const resultsRead = (n: number) => `${count(n)} read from the PDF, waiting for you to check.`;

// What's known about an upload, in words.
function draftText(upload: LabDraft): string {
  if (upload.status === "failed") return COULDNT_READ;
  if (!upload.draft) return NOT_READ;
  const n = upload.draft.results.length;
  return n === 0 ? NOTHING_READ : resultsRead(n);
}

// A picked file's own type can be empty, so its name counts too.
const looksLikePdf = (file: File) =>
  file.type === "application/pdf" || (file.type === "" && /\.pdf$/i.test(file.name));

// "0.40 to 4.0 mIU/L", "up to 34", "from 30", or that there wasn't one.
export function rangeText(result: Pick<LabResult, "unit" | "low" | "high">): string {
  const unit = result.unit ? ` ${result.unit}` : "";
  if (result.low && result.high) return `${result.low} to ${result.high}${unit}`;
  if (result.high) return `up to ${result.high}${unit}`;
  if (result.low) return `from ${result.low}${unit}`;
  return "none printed";
}

// A result's value, its report's range and where it sits: the same cells in a
// report and in a test across reports.
function ResultCells({ result }: { result: Omit<LabResult, "marker" | "marker_key"> }) {
  return (
    <>
      <td className="one-line">
        {result.value}
        {result.unit && ` ${result.unit}`}
      </td>
      <td className="one-line">{rangeText(result)}</td>
      <td>{result.position ?? "not compared"}</td>
    </>
  );
}

const count = (n: number) => (n === 1 ? "1 result" : `${n} results`);

// The form that's open: a new report, one being edited, or an upload being checked.
type Form = { report?: LabReport; upload?: LabDraft } | null;

export function Labs() {
  const { user } = useSignedIn();
  const today = dateIn(user.timezone);
  const [reports, setReports] = useState<LabReport[] | null>(null);
  const [drafts, setDrafts] = useState<LabDraft[] | null>(null);
  const [histories, setHistories] = useState<TestHistory[] | null>(null);
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [loadFailed, setLoadFailed] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadProblem, setUploadProblem] = useState<string | null>(null);
  const [form, setForm] = useState<Form>(null);
  const [saveProblem, setSaveProblem] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const [problem, setProblem] = useState<{ id: string; message: string } | null>(null);

  async function load() {
    setLoadFailed(null);
    try {
      const [listed, waiting, across, known] = await Promise.all([
        listReports(),
        listDrafts(),
        listByTest(),
        getCatalog(),
      ]);
      setReports(listed);
      setDrafts(waiting);
      setHistories(across);
      setCatalog(known);
    } catch (failure) {
      setLoadFailed(errorText(failure));
    }
  }
  useEffect(() => {
    void load();
  }, []);

  function open(next: Form) {
    setForm(next);
    setSaveProblem(null);
    setDeleting(null);
    setProblem(null);
  }

  // After a save the lists are loaded again, so the order is always the API's.
  // A report that's gone (deleted in another tab), or an upload already
  // checked there, means the page is out of date, so it's loaded again too,
  // and its form goes with it, having nothing left to show.
  async function save(body: LabReportIn) {
    setBusy(true);
    setSaveProblem(null);
    try {
      if (form?.upload) {
        await confirmDraft(form.upload.id, body);
      } else if (form?.report) {
        await editReport(form.report.id, body);
      } else {
        await addReport(body);
      }
      setForm(null);
      await load();
    } catch (failure) {
      if (failure instanceof ApiError && (failure.status === 404 || failure.status === 409)) {
        await load();
      } else if (failure instanceof ApiError && failure.status === 422) {
        setSaveProblem(CANT_SAVE);
      } else {
        setSaveProblem(errorText(failure));
      }
    } finally {
      setBusy(false);
    }
  }

  // Whatever the answer, the lists are loaded again: an upload that failed
  // part way may still have been saved, and isn't guessed at.
  async function upload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = ""; // so the same file can be picked again
    if (!file) return;
    if (!looksLikePdf(file)) return setUploadProblem(NOT_A_PDF);
    if (file.size > MAX_PDF_BYTES) return setUploadProblem(TOO_LARGE);
    setUploadProblem(null);
    setUploading(true);
    try {
      await uploadReport(file);
    } catch (failure) {
      setUploadProblem(uploadFailureText(failure));
    }
    await load();
    setUploading(false);
  }

  // Deleting a report, or discarding an upload: the same route. Then the
  // lists are loaded again, since a report deleted may take a test's history
  // with it, and which ones is the API's to say.
  async function remove(id: string) {
    setBusy(true);
    setProblem(null);
    try {
      await deleteReport(id);
      await load();
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 404) {
        await load();
      } else {
        setProblem({ id, message: errorText(failure) });
      }
    } finally {
      setBusy(false);
    }
  }

  let body;
  if (loadFailed) {
    body = (
      <>
        <p role="alert">{loadFailed}</p>
        <button type="button" onClick={load}>
          Try again
        </button>
      </>
    );
  } else if (!reports || !drafts || !histories || !catalog) {
    body = <p role="status">Loading…</p>;
  } else {
    const formFor = (target: { report?: LabReport; upload?: LabDraft } = {}) => (
      <LabReportForm
        catalog={catalog}
        report={target.report}
        upload={target.upload}
        today={today}
        busy={busy}
        saveProblem={saveProblem}
        onSave={save}
        onCancel={() => open(null)}
      />
    );
    body = (
      <>
        <label className="upload">
          Upload a PDF of a lab report
          <input type="file" accept="application/pdf,.pdf" disabled={uploading || busy} onChange={upload} />
        </label>
        <p>{UPLOAD_ABOUT}</p>
        {uploading && <p role="status">{READING}</p>}
        {uploadProblem && <p role="alert">{uploadProblem}</p>}
        {drafts.length > 0 && (
          <section aria-labelledby="to-check" className="to-check">
            <h2 id="to-check">To check</h2>
            <p>{TO_CHECK_ABOUT}</p>
            {drafts.map((upload) =>
              form?.upload?.id === upload.id ? (
                <div key={upload.id}>{formFor({ upload })}</div>
              ) : (
                <article key={upload.id} aria-labelledby={`upload-${upload.id}`} className="lab-upload">
                  <h3 id={`upload-${upload.id}`}>
                    Uploaded {dayWithYear(dateIn(user.timezone, new Date(upload.uploaded_at)))}
                  </h3>
                  <p>{draftText(upload)}</p>
                  <p>
                    <a href={pdfAddress(upload.id)} target="_blank" rel="noreferrer">
                      Open the PDF
                    </a>
                  </p>
                  {deleting === upload.id ? (
                    <>
                      <p>Discard this upload and its PDF?</p>
                      <div className="actions">
                        <button type="button" disabled={busy} onClick={() => remove(upload.id)}>
                          Discard
                        </button>
                        <button type="button" disabled={busy} onClick={() => setDeleting(null)}>
                          Keep
                        </button>
                      </div>
                    </>
                  ) : (
                    <div className="actions">
                      <button type="button" disabled={busy} onClick={() => open({ upload })}>
                        {upload.draft?.results.length ? "Check and save" : "Type it in"}
                      </button>
                      <button className="plain"
                        type="button"
                        disabled={busy}
                        onClick={() => {
                          open(null);
                          setDeleting(upload.id);
                        }}
                      >
                        Discard
                      </button>
                    </div>
                  )}
                  {problem?.id === upload.id && <p role="alert">{problem.message}</p>}
                </article>
              ),
            )}
          </section>
        )}
        {form && !form.report && !form.upload ? (
          formFor()
        ) : (
          <button type="button" onClick={() => open({})}>
            Add a lab report
          </button>
        )}
        {reports.length === 0 && <p>{NONE_YET}</p>}
        {reports.map((report) =>
          form?.report?.id === report.id ? (
            <div key={report.id}>{formFor({ report })}</div>
          ) : (
            <article key={report.id} aria-labelledby={`report-${report.id}`} className="lab-report">
              <h2 id={`report-${report.id}`}>
                {dayWithYear(report.collected_on)}
                {report.lab_name && `, ${report.lab_name}`}
              </h2>
              <table className="lab-results">
                <thead>
                  <tr>
                    <th scope="col">Test</th>
                    <th scope="col">Result</th>
                    <th scope="col">Range on this report</th>
                    <th scope="col">Compared with that range</th>
                  </tr>
                </thead>
                <tbody>
                  {report.results.map((result, index) => (
                    <tr key={index}>
                      <th scope="row">{result.marker}</th>
                      <ResultCells result={result} />
                    </tr>
                  ))}
                </tbody>
              </table>
              {deleting === report.id ? (
                <>
                  <p>
                    Delete the report from {dayWithYear(report.collected_on)} and its {count(report.results.length)}?
                  </p>
                  <div className="actions">
                    <button type="button" disabled={busy} onClick={() => remove(report.id)}>
                      Delete
                    </button>
                    <button type="button" disabled={busy} onClick={() => setDeleting(null)}>
                      Keep
                    </button>
                  </div>
                </>
              ) : (
                <div className="actions">
                  <button className="plain" type="button" disabled={busy} onClick={() => open({ report })}>
                    Edit
                  </button>
                  <button className="plain"
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      open(null);
                      setDeleting(report.id);
                    }}
                  >
                    Delete
                  </button>
                </div>
              )}
              {problem?.id === report.id && <p role="alert">{problem.message}</p>}
            </article>
          ),
        )}
        {histories.length > 0 && (
          <section aria-labelledby="by-test">
            <h2 id="by-test">Each test over time</h2>
            <p>{BY_TEST_ABOUT}</p>
            {histories.map((history) => (
              <section
                key={history.marker_key}
                aria-labelledby={`test-${history.marker_key}`}
                className="lab-test"
              >
                <h3 id={`test-${history.marker_key}`}>{history.label}</h3>
                <table className="lab-results">
                  <thead>
                    <tr>
                      <th scope="col">Day taken</th>
                      <th scope="col">Name on the report</th>
                      <th scope="col">Result</th>
                      <th scope="col">Range on that report</th>
                      <th scope="col">Compared with that range</th>
                    </tr>
                  </thead>
                  <tbody>
                    {history.results.map((result, index) => (
                      <tr key={index}>
                        <th scope="row" className="one-line">
                          {dayWithYear(result.collected_on)}
                        </th>
                        <td>{result.marker}</td>
                        <ResultCells result={result} />
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
            ))}
          </section>
        )}
      </>
    );
  }

  // Wide, like Trends, so a report's table has room for its columns.
  return (
    <main className="wide">
      <h1>Labs</h1>
      <p>{ABOUT}</p>
      {body}
    </main>
  );
}

function uploadFailureText(failure: unknown): string {
  if (failure instanceof ApiError) {
    if (failure.status === 413) return TOO_LARGE;
    if (failure.status === 415) return NOT_A_PDF;
    if (failure.status === 429) return TOO_MANY;
    if (failure.status === 503) return CANT_READ_NOW;
  }
  return errorText(failure);
}
