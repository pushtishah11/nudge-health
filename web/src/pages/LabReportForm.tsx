// The form for one lab report, used to add one, to edit one, and to check an
// upload: the day the sample was taken, the lab, then each result in the
// report's own order. Saving an edit replaces the whole report, so the form
// is always all of it. An upload's form starts from what was read from its
// PDF, each result with the page it's on, and links to the PDF itself.
//
// Problems are checked here, in the page's own words, before anything is
// sent; the API checks everything again.
import { useState, type FormEvent } from "react";

import type { Catalog } from "../api/catalog";
import {
  isPlainNumber,
  MAX_NAME,
  MAX_RESULTS,
  MAX_UNIT,
  MAX_VALUE,
  pdfAddress,
  type LabDraft,
  type LabReport,
  type LabReportIn,
} from "../api/labs";

export const NO_DATE = "Choose the day the sample was taken.";
export const AFTER_TODAY = "The sample can't be from after today.";
export const NO_RESULTS = "Add at least one result.";
export const needsName = (n: number) => `Result ${n} needs the test's name.`;
export const needsValue = (n: number) => `Result ${n} needs its value.`;
export const rangeNotNumber = (n: number) => `Result ${n}: write each end of the range as a plain number, like 0.4.`;
export const rangeBackwards = (n: number) => `Result ${n}: the range's low end is above its high end.`;
export const CHECK_AGAINST_PDF =
  "This was read from your PDF by an AI and may have mistakes. Check every value against the PDF and fix " +
  "anything that's wrong. Nothing is saved until you do.";
export const TYPE_FROM_PDF = "Type the results in from your PDF. Nothing is saved until you do.";
export const onPage = (page: number) => `Page ${page} of the PDF`;

// One result as the form holds it. `key` is a listed test's key, or "" for
// one that isn't in the list; `id` only keeps React's rows apart. `page` is
// where an uploaded result was read from, to find it in the PDF.
type Row = {
  id: number;
  key: string;
  name: string;
  value: string;
  unit: string;
  low: string;
  high: string;
  page: number | null;
};

let nextId = 0;
const blankRow = (): Row => ({ id: nextId++, key: "", name: "", value: "", unit: "", low: "", high: "", page: null });
// A row left completely empty is skipped, so an extra one does no harm.
const isBlank = (row: Row) => !row.key && ![row.name, row.value, row.unit, row.low, row.high].some((f) => f.trim());

// What's wrong with the form, in words, or null if nothing is.
function formProblem(collectedOn: string, rows: Row[], today: string): string | null {
  if (!collectedOn) return NO_DATE;
  if (collectedOn > today) return AFTER_TODAY;
  if (rows.every(isBlank)) return NO_RESULTS;
  for (const [index, row] of rows.entries()) {
    const n = index + 1;
    if (isBlank(row)) continue;
    if (!row.name.trim()) return needsName(n);
    if (!row.value.trim()) return needsValue(n);
    const ends = [row.low, row.high].filter((end) => end.trim());
    if (!ends.every(isPlainNumber)) return rangeNotNumber(n);
    if (ends.length === 2 && Number(row.low) > Number(row.high)) return rangeBackwards(n);
  }
  return null;
}

type Props = {
  catalog: Catalog;
  // The report being edited, the upload being checked, or neither for a new one.
  report?: LabReport;
  upload?: LabDraft;
  today: string;
  busy: boolean;
  // Why the last save didn't work, from the page.
  saveProblem: string | null;
  onSave: (report: LabReportIn) => void;
  onCancel: () => void;
};

export function LabReportForm({ catalog, report, upload, today, busy, saveProblem, onSave, onCancel }: Props) {
  const markers = [...catalog.core_markers, ...catalog.packs.flatMap((pack) => pack.markers)];
  const labelOf = (key: string) => markers.find((m) => m.key === key)?.label;

  const read = upload?.draft;
  const [collectedOn, setCollectedOn] = useState(report?.collected_on ?? read?.collected_on ?? "");
  const [labName, setLabName] = useState(report?.lab_name ?? read?.lab_name ?? "");
  const [rows, setRows] = useState<Row[]>(() => {
    const results = report?.results ?? read?.results ?? [];
    if (results.length === 0) return [blankRow()];
    return results.map((r) => ({
      id: nextId++,
      // A key no longer listed shows as "not in the list", name kept.
      key: r.marker_key && labelOf(r.marker_key) ? r.marker_key : "",
      name: r.marker,
      value: r.value,
      unit: r.unit ?? "",
      low: r.low ?? "",
      high: r.high ?? "",
      page: "page" in r ? r.page : null,
    }));
  });
  const [problem, setProblem] = useState<string | null>(null);

  const change = (id: number, fields: Partial<Row>) =>
    setRows((now) => now.map((row) => (row.id === id ? { ...row, ...fields } : row)));

  // Picking a listed test fills in its name, which can then be changed to
  // what the report prints. Going back to "not in the list" clears a name
  // that only came from the list.
  function pick(row: Row, key: string) {
    const label = labelOf(key);
    change(row.id, { key, name: label ?? (row.name === labelOf(row.key) ? "" : row.name) });
  }

  function save(event: FormEvent) {
    event.preventDefault();
    const wrong = formProblem(collectedOn, rows, today);
    setProblem(wrong);
    if (wrong) return;
    onSave({
      collected_on: collectedOn,
      lab_name: labName.trim() || null,
      results: rows.filter((row) => !isBlank(row)).map((row) => ({
        marker: row.name.trim(),
        marker_key: row.key || null,
        value: row.value.trim(),
        unit: row.unit.trim() || null,
        low: row.low.trim() || null,
        high: row.high.trim() || null,
      })),
    });
  }

  const checking = Boolean(read?.results.length);
  const title = report
    ? "Edit this report"
    : upload
      ? checking
        ? "Check this report"
        : "Type in this report"
      : "Add a lab report";
  return (
    // The browser's own checks are off so every problem is said in the
    // same words; max still keeps future days out of the date picker.
    <form onSubmit={save} aria-label={title} className="lab-form" noValidate>
      <h2>{title}</h2>
      {upload && (
        <>
          <p>{checking ? CHECK_AGAINST_PDF : TYPE_FROM_PDF}</p>
          <p>
            <a href={pdfAddress(upload.id)} target="_blank" rel="noreferrer">
              Open the PDF
            </a>
          </p>
        </>
      )}
      <label>
        Day the sample was taken
        <input type="date" max={today} value={collectedOn} onChange={(e) => setCollectedOn(e.target.value)} />
      </label>
      <label>
        Lab (optional)
        <input maxLength={MAX_NAME} value={labName} onChange={(e) => setLabName(e.target.value)} />
      </label>

      {rows.map((row, index) => (
        <fieldset key={row.id}>
          <legend>Result {index + 1}</legend>
          {row.page !== null && <p>{onPage(row.page)}</p>}
          <label>
            Test
            <select value={row.key} onChange={(e) => pick(row, e.target.value)}>
              <option value="">Not in the list</option>
              <optgroup label="General">
                {catalog.core_markers.map((m) => (
                  <option key={m.key} value={m.key}>
                    {m.label}
                  </option>
                ))}
              </optgroup>
              {catalog.packs.map((pack) => (
                <optgroup key={pack.key} label={pack.name}>
                  {pack.markers.map((m) => (
                    <option key={m.key} value={m.key}>
                      {m.label}
                    </option>
                  ))}
                </optgroup>
              ))}
            </select>
          </label>
          <label>
            Name on the report
            <input maxLength={MAX_NAME} value={row.name} onChange={(e) => change(row.id, { name: e.target.value })} />
          </label>
          <label>
            Value
            <input maxLength={MAX_VALUE} value={row.value} onChange={(e) => change(row.id, { value: e.target.value })} />
          </label>
          <label>
            Unit (optional)
            <input maxLength={MAX_UNIT} value={row.unit} onChange={(e) => change(row.id, { unit: e.target.value })} />
          </label>
          <div className="range-ends">
            <label>
              Range from
              <input
                inputMode="decimal"
                maxLength={MAX_VALUE}
                value={row.low}
                onChange={(e) => change(row.id, { low: e.target.value })}
              />
            </label>
            <label>
              Range to
              <input
                inputMode="decimal"
                maxLength={MAX_VALUE}
                value={row.high}
                onChange={(e) => change(row.id, { high: e.target.value })}
              />
            </label>
          </div>
          {rows.length > 1 && (
            <button type="button" onClick={() => setRows((now) => now.filter((r) => r.id !== row.id))}>
              Remove result {index + 1}
            </button>
          )}
        </fieldset>
      ))}
      {rows.length < MAX_RESULTS && (
        <button type="button" onClick={() => setRows((now) => [...now, blankRow()])}>
          Add another result
        </button>
      )}

      {(problem ?? saveProblem) && <p role="alert">{problem ?? saveProblem}</p>}
      <div className="actions">
        <button type="submit" disabled={busy}>
          Save
        </button>
        <button type="button" disabled={busy} onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}
