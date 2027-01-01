// Medicines: what the person takes or took, as they typed it. Nudge never
// checks a name or a dose against a list of drugs, never suggests one, and
// never reminds anyone to take one. Stopping one keeps it in the list, so
// the history is there for the doctor summary; deleting is for a mistake.
import { useEffect, useState, type FormEvent } from "react";

import { ApiError } from "../api/client";
import {
  addMedication,
  deleteMedication,
  editMedication,
  listMedications,
  type Medication,
  type MedicationIn,
} from "../api/medications";
import { dateIn, dayWithYear } from "../dates";
import { errorText } from "../errors";
import { useSignedIn } from "../SignedIn";

export const ABOUT =
  "The medicines and supplements you take, so your doctor summary can list them. Type them as they're written " +
  "on the pack: Nudge never checks a dose or suggests a medicine.";
export const NONE_YET = "No medicines or supplements recorded yet.";
export const NO_NAME = "Type its name.";
export const AFTER_TODAY = "A medicine can't start or stop after today.";
export const STOPS_BEFORE = "The day you stopped can't be before the day you started.";
// The page checks everything the API does, so a refusal means something the
// page couldn't see, like the day changing while it was open.
export const CANT_SAVE = "That couldn't be saved. Check it and try again.";
export const DELETE_ABOUT = "Only delete one added by mistake. If you stopped taking it, use Edit to say when.";

// "Since Thu 3 Dec 2026", or the days it was taken, as far as they're known.
export function datesText(medication: Medication): string {
  const { started_on: started, stopped_on: stopped } = medication;
  if (!stopped) return started ? `Since ${dayWithYear(started)}` : "Start day not recorded";
  if (!started) return `Stopped ${dayWithYear(stopped)} (start day not recorded)`;
  return `${dayWithYear(started)} to ${dayWithYear(stopped)}`;
}

const withoutId = ({ name, dose, started_on, stopped_on }: Medication): MedicationIn => ({
  name, dose, started_on, stopped_on,
});

type Form = { medication?: Medication } | null;

export function Medicines() {
  const { user } = useSignedIn();
  const today = dateIn(user.timezone);
  const [medications, setMedications] = useState<Medication[] | null>(null);
  const [loadFailed, setLoadFailed] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // The form that's open: a new medicine, or the one being edited.
  const [form, setForm] = useState<Form>(null);
  const [saveProblem, setSaveProblem] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const [problem, setProblem] = useState<{ id: string; message: string } | null>(null);

  async function load() {
    setLoadFailed(null);
    try {
      setMedications(await listMedications());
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

  // After a save the list is loaded again, so its order is always the API's.
  // A medicine that's gone (deleted in another tab) means the page is out of
  // date, so it's loaded again too.
  async function save(id: string | undefined, body: MedicationIn, problemFor: (message: string) => void) {
    setBusy(true);
    try {
      if (id) {
        await editMedication(id, body);
      } else {
        await addMedication(body);
      }
      setForm(null);
      await load();
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 404) {
        await load();
      } else if (failure instanceof ApiError && failure.status === 422) {
        problemFor(CANT_SAVE);
      } else {
        problemFor(errorText(failure));
      }
    } finally {
      setBusy(false);
    }
  }

  async function remove(id: string) {
    setBusy(true);
    setProblem(null);
    try {
      await deleteMedication(id);
      setMedications((now) => now && now.filter((medication) => medication.id !== id));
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

  function card(medication: Medication) {
    if (form?.medication?.id === medication.id) return <div key={medication.id}>{formFor(medication)}</div>;
    const heading = `medication-${medication.id}`;
    return (
      <article key={medication.id} aria-labelledby={heading} className="medication">
        <h3 id={heading}>{medication.name}</h3>
        {medication.dose && <p>{medication.dose}</p>}
        <p>{datesText(medication)}</p>
        {deleting === medication.id ? (
          <>
            <p>Delete {medication.name}? {DELETE_ABOUT}</p>
            <div className="actions">
              <button type="button" disabled={busy} onClick={() => remove(medication.id)}>
                Delete
              </button>
              <button type="button" disabled={busy} onClick={() => setDeleting(null)}>
                Keep
              </button>
            </div>
          </>
        ) : (
          <div className="actions">
            {!medication.stopped_on && (
              <button className="plain"
                type="button"
                disabled={busy}
                onClick={() => {
                  open(null);
                  void save(medication.id, { ...withoutId(medication), stopped_on: today }, (message) =>
                    setProblem({ id: medication.id, message }),
                  );
                }}
              >
                I stopped it today
              </button>
            )}
            <button className="plain" type="button" disabled={busy} onClick={() => open({ medication })}>
              Edit
            </button>
            <button className="plain"
              type="button"
              disabled={busy}
              onClick={() => {
                open(null);
                setDeleting(medication.id);
              }}
            >
              Delete
            </button>
          </div>
        )}
        {problem?.id === medication.id && <p role="alert">{problem.message}</p>}
      </article>
    );
  }

  function formFor(medication?: Medication) {
    return (
      <MedicineForm
        medication={medication}
        today={today}
        busy={busy}
        saveProblem={saveProblem}
        onSave={(next) => {
          setSaveProblem(null);
          void save(medication?.id, next, setSaveProblem);
        }}
        onCancel={() => open(null)}
      />
    );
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
  } else if (!medications) {
    body = <p role="status">Loading…</p>;
  } else {
    const taking = medications.filter((m) => !m.stopped_on);
    const stopped = medications.filter((m) => m.stopped_on);
    body = (
      <>
        {form && !form.medication ? (
          formFor()
        ) : (
          <button type="button" onClick={() => open({})}>
            Add a medicine or supplement
          </button>
        )}
        {medications.length === 0 && <p>{NONE_YET}</p>}
        {taking.length > 0 && (
          <section aria-labelledby="taking">
            <h2 id="taking">Taking now</h2>
            {taking.map(card)}
          </section>
        )}
        {stopped.length > 0 && (
          <section aria-labelledby="stopped">
            <h2 id="stopped">Stopped</h2>
            {stopped.map(card)}
          </section>
        )}
      </>
    );
  }

  return (
    <main>
      <h1>Medicines</h1>
      <p>{ABOUT}</p>
      {body}
    </main>
  );
}

type FormProps = {
  // The medicine being edited, or none for a new one.
  medication?: Medication;
  today: string;
  busy: boolean;
  saveProblem: string | null;
  onSave: (medication: MedicationIn) => void;
  onCancel: () => void;
};

// Problems are checked here, in the page's own words, before anything is
// sent; the API checks everything again.
function MedicineForm({ medication, today, busy, saveProblem, onSave, onCancel }: FormProps) {
  const [name, setName] = useState(medication?.name ?? "");
  const [dose, setDose] = useState(medication?.dose ?? "");
  const [started, setStarted] = useState(medication?.started_on ?? "");
  const [stopped, setStopped] = useState(medication?.stopped_on ?? "");
  const [problem, setProblem] = useState<string | null>(null);

  function save(event: FormEvent) {
    event.preventDefault();
    let wrong: string | null = null;
    if (!name.trim()) wrong = NO_NAME;
    else if (started > today || stopped > today) wrong = AFTER_TODAY;
    else if (started && stopped && stopped < started) wrong = STOPS_BEFORE;
    setProblem(wrong);
    if (!wrong) {
      onSave({ name: name.trim(), dose: dose.trim() || null, started_on: started || null, stopped_on: stopped || null });
    }
  }

  const title = medication ? `Edit ${medication.name}` : "Add a medicine or supplement";
  return (
    // The browser's own checks are off so every problem is said in the same
    // words; max still keeps future days out of the date pickers.
    <form onSubmit={save} aria-label={title} className="medication-form" noValidate>
      <h2>{title}</h2>
      <label>
        Name
        <input maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      <label>
        Dose, as on the pack (optional)
        <input maxLength={100} value={dose} onChange={(e) => setDose(e.target.value)} />
      </label>
      <label>
        Day you started (leave empty if you don't remember)
        <input type="date" max={today} value={started} onChange={(e) => setStarted(e.target.value)} />
      </label>
      <label>
        Day you stopped (leave empty if you still take it)
        <input type="date" max={today} value={stopped} onChange={(e) => setStopped(e.target.value)} />
      </label>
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
