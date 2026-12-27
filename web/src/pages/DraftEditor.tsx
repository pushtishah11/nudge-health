// Editing a draft before it's saved: the person can change anything the AI
// drafted, add what it missed, remove what's wrong, and move it to another
// day. Fixing a draft by chatting isn't built, so this is how a draft gets
// fixed. What's sent is checked again by the API, safety rules included.
import { useState, type FormEvent } from "react";

import type { Catalog, Names } from "../api/catalog";
import type { Medication } from "../api/medications";
import type { Draft, EditedDraft } from "../api/messages";
import type { Schemas } from "../api/client";
import { dayName } from "../dates";
import { doseMedicine, medicineName } from "../draftText";
import { BRISTOL, RATINGS } from "../scales";
import { WhenField, type When } from "./WhenField";

type Symptom = Schemas["DraftSymptom"];
type Meal = Schemas["DraftMeal"];
type Bowel = Schemas["DraftBowel"];
type Activity = Schemas["DraftActivity"];
type Day = Schemas["DraftDay-Input"];
type PeriodSaid = NonNullable<EditedDraft["period"]>;
// A dose added here starts with neither taken nor not taken: the person says.
type Dose = Omit<Schemas["DraftDose"], "taken"> & { taken: boolean | null };

const SEVERITIES: [number, string][] = [[1, "Mild"], [2, "Moderate"], [3, "Severe"]];
const OWN_WORDS = "__own_words__";
const PERIOD_CHOICES: [PeriodSaid | null, string][] = [
  [null, "Not mentioned"],
  ["started", "A period started that day"],
  ["ended", "A period ended that day"],
];
export const DOSE_INCOMPLETE = "For each dose, choose which medicine it was and whether it was taken.";
export const NO_MEDICINES = "To log doses, add your medicines on your Medicines page first.";

type Props = {
  draft: Draft;
  logDate: string;
  latestDay: string;
  catalog: Catalog;
  names: Names;
  medicines: Medication[];
  busy: boolean;
  onSave: (draft: EditedDraft, logDate: string) => void;
  onCancel: () => void;
};

export function DraftEditor({ draft, logDate, latestDay, catalog, names, medicines, busy, onSave, onCancel }: Props) {
  const [day, setDay] = useState<Day>({ ...draft.day, no_bowel_movement: draft.day?.no_bowel_movement ?? false });
  const [symptoms, setSymptoms] = useState<Symptom[]>(draft.symptoms ?? []);
  const [meals, setMeals] = useState<Meal[]>(draft.meals ?? []);
  const [bowel, setBowel] = useState<Bowel[]>(draft.bowel ?? []);
  const [activities, setActivities] = useState<Activity[]>(draft.activities ?? []);
  const [date, setDate] = useState(logDate);
  const [period, setPeriod] = useState<PeriodSaid | null>(draft.period ?? null);
  const [doses, setDoses] = useState<Dose[]>(draft.doses ?? []);
  const [problem, setProblem] = useState<string | null>(null);

  function change<T>(list: T[], set: (next: T[]) => void, index: number, changes: Partial<T>) {
    set(list.map((item, n) => (n === index ? { ...item, ...changes } : item)));
  }
  const without = <T,>(list: T[], index: number) => list.filter((_, n) => n !== index);

  function addSymptom(choice: string) {
    setSymptoms([...symptoms, choice === OWN_WORDS ? { other_text: "" } : { symptom_key: choice }]);
  }

  function addBowel() {
    setBowel([...bowel, {}]);
    // Saying a bowel movement happened undoes "none today".
    setDay({ ...day, no_bowel_movement: false });
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    const checked: Schemas["DraftDose"][] = [];
    for (const dose of doses) {
      const medicine = doseMedicine(dose, medicines);
      if (!medicine || dose.taken === null) {
        setProblem(DOSE_INCOMPLETE);
        return;
      }
      // One added here has no words of the person's, so it's kept as the name.
      checked.push({ ...dose, said: dose.said || medicine.name, taken: dose.taken });
    }
    setProblem(null);
    onSave({ day, symptoms, meals, bowel, doses: checked, activities, period, unclear: draft.unclear ?? [] }, date);
  }

  const groups = [{ key: "core", name: "Gut and general", symptoms: catalog.core }, ...catalog.packs];
  const medicineGroups: [string, Medication[]][] = [
    ["Taking now", medicines.filter((m) => !m.stopped_on)],
    ["Stopped", medicines.filter((m) => m.stopped_on)],
  ];

  return (
    <form className="editor" onSubmit={submit} aria-label="Edit draft">
      <label>
        Which day is this for?
        <input type="date" required value={date} max={latestDay} onChange={(e) => setDate(e.target.value)} />
      </label>
      {date !== logDate && (
        <p>
          The symptoms that will count as not there were worked out for {dayName(logDate)}. If you tracked different
          symptoms on {dayName(date)}, that may be a little different.
        </p>
      )}

      <fieldset>
        <legend>The day</legend>
        {RATINGS.map(({ field, name, ends }) => (
          <label key={field}>
            {name} ({ends})
            <select
              value={day[field] ?? ""}
              onChange={(e) => setDay({ ...day, [field]: e.target.value ? Number(e.target.value) : null })}
            >
              <option value="">Not said</option>
              {[1, 2, 3, 4, 5].map((n) => (
                <option key={n}>{n}</option>
              ))}
            </select>
          </label>
        ))}
        <label>
          Sleep, in hours
          <input
            type="number"
            min={0}
            max={24}
            step={0.1}
            value={day.sleep_hours ?? ""}
            onChange={(e) => setDay({ ...day, sleep_hours: e.target.value === "" ? null : Number(e.target.value) })}
          />
        </label>
        <label className="choice">
          <input
            type="checkbox"
            checked={day.no_bowel_movement}
            disabled={bowel.length > 0}
            onChange={(e) => setDay({ ...day, no_bowel_movement: e.target.checked })}
          />
          No bowel movement that day
        </label>
        {bowel.length > 0 && <p>That can't be ticked while bowel movements are listed below.</p>}
        <label>
          Notes
          <textarea
            maxLength={2000}
            value={day.notes ?? ""}
            onChange={(e) => setDay({ ...day, notes: e.target.value || null })}
          />
        </label>
      </fieldset>

      <fieldset>
        <legend>Symptoms</legend>
        {symptoms.map((symptom, n) => (
          <div className="entry" key={n} role="group" aria-label={`Symptom ${n + 1}`}>
            {symptom.symptom_key ? (
              <p>{names.symptom(symptom.symptom_key)}</p>
            ) : (
              <label>
                In your words
                <input
                  required
                  maxLength={200}
                  value={symptom.other_text ?? ""}
                  onChange={(e) => change(symptoms, setSymptoms, n, { other_text: e.target.value })}
                />
              </label>
            )}
            <label>
              How bad
              <select
                value={symptom.severity ?? ""}
                onChange={(e) => change(symptoms, setSymptoms, n, { severity: e.target.value ? Number(e.target.value) : null })}
              >
                <option value="">Not said</option>
                {SEVERITIES.map(([level, label]) => (
                  <option key={level} value={level}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <WhenField value={symptom} onChange={(when: When) => change(symptoms, setSymptoms, n, when)} />
            <button type="button" onClick={() => setSymptoms(without(symptoms, n))}>
              Remove
            </button>
          </div>
        ))}
        <label>
          Add a symptom
          {/* Always back at "Choose…": picking an option adds it below. */}
          <select value="" onChange={(e) => addSymptom(e.target.value)}>
            <option value="">Choose…</option>
            {groups.map((group) => (
              <optgroup key={group.key} label={group.name}>
                {group.symptoms.map((s) => (
                  <option key={s.key} value={s.key}>
                    {s.label}
                  </option>
                ))}
              </optgroup>
            ))}
            <option value={OWN_WORDS}>Something else, in my words</option>
          </select>
        </label>
      </fieldset>

      <fieldset>
        <legend>Meals</legend>
        {meals.map((meal, n) => (
          <div className="entry" key={n} role="group" aria-label={`Meal ${n + 1}`}>
            <label>
              What it was
              <input
                required
                maxLength={500}
                value={meal.description}
                onChange={(e) => change(meals, setMeals, n, { description: e.target.value })}
              />
            </label>
            <WhenField value={meal} onChange={(when: When) => change(meals, setMeals, n, when)} />
            <p>What was in it</p>
            {catalog.meal_tags.map((tag) => {
              const tags = meal.tags ?? [];
              const has = tags.includes(tag.value as Schemas["MealTag"]);
              return (
                <label className="choice" key={tag.value}>
                  <input
                    type="checkbox"
                    checked={has}
                    onChange={() =>
                      change(meals, setMeals, n, {
                        tags: has ? tags.filter((t) => t !== tag.value) : [...tags, tag.value as Schemas["MealTag"]],
                      })
                    }
                  />
                  {tag.name}
                </label>
              );
            })}
            <button type="button" onClick={() => setMeals(without(meals, n))}>
              Remove
            </button>
          </div>
        ))}
        <button type="button" onClick={() => setMeals([...meals, { description: "" }])}>
          Add a meal
        </button>
      </fieldset>

      <fieldset>
        <legend>Bowel movements</legend>
        {bowel.map((entry, n) => (
          <div className="entry" key={n} role="group" aria-label={`Bowel movement ${n + 1}`}>
            <label>
              Type
              <select
                value={entry.stool_type ?? ""}
                onChange={(e) => change(bowel, setBowel, n, { stool_type: e.target.value ? Number(e.target.value) : null })}
              >
                <option value="">Not said</option>
                {BRISTOL.map(([type, label]) => (
                  <option key={type} value={type}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <WhenField value={entry} onChange={(when: When) => change(bowel, setBowel, n, when)} />
            <button type="button" onClick={() => setBowel(without(bowel, n))}>
              Remove
            </button>
          </div>
        ))}
        <button type="button" onClick={addBowel}>
          Add a bowel movement
        </button>
      </fieldset>

      <fieldset>
        <legend>Activity</legend>
        {activities.map((activity, n) => (
          <div className="entry" key={n} role="group" aria-label={`Activity ${n + 1}`}>
            <label>
              What it was
              <input
                required
                maxLength={200}
                value={activity.what}
                onChange={(e) => change(activities, setActivities, n, { what: e.target.value })}
              />
            </label>
            {/* Left empty when no number was said: never estimated. */}
            <label>
              How long, in minutes
              <input
                type="number"
                min={1}
                max={1440}
                value={activity.minutes ?? ""}
                onChange={(e) =>
                  change(activities, setActivities, n, { minutes: e.target.value === "" ? null : Number(e.target.value) })
                }
              />
            </label>
            <WhenField value={activity} onChange={(when: When) => change(activities, setActivities, n, when)} />
            <button type="button" onClick={() => setActivities(without(activities, n))}>
              Remove
            </button>
          </div>
        ))}
        <button type="button" onClick={() => setActivities([...activities, { what: "" }])}>
          Add an activity
        </button>
      </fieldset>

      <fieldset>
        <legend>Medicines</legend>
        {doses.map((dose, n) => (
          <div className="entry" key={n} role="group" aria-label={`Dose ${n + 1}`}>
            {dose.said && <p>In your words: {dose.said}</p>}
            <label>
              Which medicine was it?
              {/* One not in the list (not matched, or deleted since) shows as "Choose…". */}
              <select
                value={dose.medication_id ?? ""}
                onChange={(e) => change(doses, setDoses, n, { medication_id: e.target.value })}
              >
                <option value="">Choose…</option>
                {medicineGroups
                  .filter(([, list]) => list.length > 0)
                  .map(([label, list]) => (
                    <optgroup key={label} label={label}>
                      {list.map((medicine) => (
                        <option key={medicine.id} value={medicine.id}>
                          {medicineName(medicine)}
                        </option>
                      ))}
                    </optgroup>
                  ))}
              </select>
            </label>
            {([[true, "Taken"], [false, "Not taken"]] as const).map(([taken, label]) => (
              <label className="choice" key={label}>
                <input
                  type="radio"
                  name={`dose-${n}`}
                  checked={dose.taken === taken}
                  onChange={() => change(doses, setDoses, n, { taken })}
                />
                {label}
              </label>
            ))}
            <WhenField value={dose} onChange={(when: When) => change(doses, setDoses, n, when)} />
            <button type="button" onClick={() => setDoses(without(doses, n))}>
              Remove
            </button>
          </div>
        ))}
        {medicines.length > 0 ? (
          <button type="button" onClick={() => setDoses([...doses, { said: "", medication_id: null, taken: null }])}>
            Add a dose
          </button>
        ) : (
          <p>{NO_MEDICINES}</p>
        )}
      </fieldset>

      <fieldset>
        <legend>Period</legend>
        {PERIOD_CHOICES.map(([value, label]) => (
          <label className="choice" key={label}>
            <input type="radio" name="period" checked={period === value} onChange={() => setPeriod(value)} />
            {label}
          </label>
        ))}
        {period && <p>Saving records it on your Periods page.</p>}
      </fieldset>

      {(draft.unclear ?? []).length > 0 && (
        <div>
          <p>I couldn't place these, so they won't be saved. Add them above if they matter:</p>
          <ul>
            {draft.unclear!.map((line, n) => (
              <li key={n}>{line}</li>
            ))}
          </ul>
        </div>
      )}
      <p>When you save, any symptom you track that isn't listed here counts as not there that day.</p>

      {problem && <p role="alert">{problem}</p>}
      <div className="actions">
        <button type="submit" disabled={busy}>
          Save changes
        </button>
        <button type="button" disabled={busy} onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}
