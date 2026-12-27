// Labs: the lab reports a person has typed in, newest first. Each result is
// compared only with the range printed on its own report, and the API says
// where it sits (below, within or above), so that rule lives in one place:
// app/labs/ranges.py. A report can be added, edited or deleted.
import { useEffect, useState } from "react";

import { getCatalog, type Catalog } from "../api/catalog";
import { ApiError } from "../api/client";
import {
  addReport,
  deleteReport,
  editReport,
  listReports,
  type LabReport,
  type LabReportIn,
  type LabResult,
} from "../api/labs";
import { dateIn, dayWithYear } from "../dates";
import { errorText } from "../errors";
import { useSignedIn } from "../SignedIn";
import { LabReportForm } from "./LabReportForm";

export const ABOUT =
  "Results you've typed in from your lab reports. Each one is compared only with the range printed on its own " +
  "report: below, within or above it. Labs use different ranges, so one report's range is never used for another. " +
  "A result that isn't a plain number, or has no range, is shown as typed and not compared.";
export const NONE_YET = "No lab reports yet. You can type one in from a printed report or a photo of it.";
export const CANT_SAVE = "That report couldn't be saved. Check it and try again.";

// "0.40 to 4.0 mIU/L", "up to 34", "from 30", or that there wasn't one.
export function rangeText(result: LabResult): string {
  const unit = result.unit ? ` ${result.unit}` : "";
  if (result.low && result.high) return `${result.low} to ${result.high}${unit}`;
  if (result.high) return `up to ${result.high}${unit}`;
  if (result.low) return `from ${result.low}${unit}`;
  return "none printed";
}

const count = (n: number) => (n === 1 ? "1 result" : `${n} results`);

type Form = { report?: LabReport } | null;

export function Labs() {
  const { user } = useSignedIn();
  const today = dateIn(user.timezone);
  const [reports, setReports] = useState<LabReport[] | null>(null);
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [loadFailed, setLoadFailed] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // The form that's open: a new report, or the one being edited.
  const [form, setForm] = useState<Form>(null);
  const [saveProblem, setSaveProblem] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const [problem, setProblem] = useState<{ id: string; message: string } | null>(null);

  async function load() {
    setLoadFailed(null);
    try {
      const [listed, known] = await Promise.all([listReports(), getCatalog()]);
      setReports(listed);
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

  // After a save the list is loaded again, so the order is always the API's.
  // A report that's gone (deleted in another tab) means the page is out of
  // date, so it's loaded again too, and its form goes with it.
  async function save(body: LabReportIn) {
    setBusy(true);
    setSaveProblem(null);
    try {
      if (form?.report) {
        await editReport(form.report.id, body);
      } else {
        await addReport(body);
      }
      setForm(null);
      await load();
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 404) {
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

  async function remove(id: string) {
    setBusy(true);
    setProblem(null);
    try {
      await deleteReport(id);
      setReports((now) => now && now.filter((report) => report.id !== id));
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
  } else if (!reports || !catalog) {
    body = <p role="status">Loading…</p>;
  } else {
    const formFor = (report?: LabReport) => (
      <LabReportForm
        catalog={catalog}
        report={report}
        today={today}
        busy={busy}
        saveProblem={saveProblem}
        onSave={save}
        onCancel={() => open(null)}
      />
    );
    body = (
      <>
        {form && !form.report ? (
          formFor()
        ) : (
          <button type="button" onClick={() => open({})}>
            Add a lab report
          </button>
        )}
        {reports.length === 0 && <p>{NONE_YET}</p>}
        {reports.map((report) =>
          form?.report?.id === report.id ? (
            <div key={report.id}>{formFor(report)}</div>
          ) : (
            <article key={report.id} aria-labelledby={`report-${report.id}`} className="lab-report">
              <h2 id={`report-${report.id}`}>
                {dayWithYear(report.collected_on)}
                {report.lab_name && `, ${report.lab_name}`}
              </h2>
              <table>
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
                      <td>
                        {result.value}
                        {result.unit && ` ${result.unit}`}
                      </td>
                      <td>{rangeText(result)}</td>
                      <td>{result.position ?? "not compared"}</td>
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
                  <button type="button" disabled={busy} onClick={() => open({ report })}>
                    Edit
                  </button>
                  <button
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
      </>
    );
  }

  return (
    <main>
      <h1>Labs</h1>
      <p>{ABOUT}</p>
      {body}
    </main>
  );
}
