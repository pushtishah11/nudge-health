// A draft as sentences, for the card a person checks before saving.
//
// Only what the draft holds is shown: a rating left out isn't mentioned, a
// severity not given isn't guessed. Severity is a word, never a colour.
import type { Names } from "./api/catalog";
import type { Medication } from "./api/medications";
import type { Draft } from "./api/messages";
import type { Schemas } from "./api/client";

type Timed = { part_of_day?: Schemas["PartOfDay"] | null; clock_time?: string | null };

export const SEVERITY: Record<number, string> = { 1: "mild", 2: "moderate", 3: "severe" };
const PART_OF_DAY: Record<Schemas["PartOfDay"], string> = {
  morning: "in the morning",
  afternoon: "in the afternoon",
  evening: "in the evening",
  night: "at night",
};

// "in the afternoon", "at 8:30 pm", or nothing: only as exact as was said.
export function when({ part_of_day, clock_time }: Timed): string | null {
  if (clock_time) {
    const [hours, minutes] = clock_time.split(":").map(Number);
    const half = hours! < 12 ? "am" : "pm";
    return `at ${hours! % 12 || 12}:${String(minutes).padStart(2, "0")} ${half}`;
  }
  return part_of_day ? PART_OF_DAY[part_of_day] : null;
}

function joined(...parts: (string | null | undefined)[]): string {
  return parts.filter(Boolean).join(", ");
}

export function dayLines(draft: Draft): string[] {
  const day = draft.day;
  const lines: string[] = [];
  if (!day) return lines;
  if (day.energy != null) lines.push(`Energy: ${day.energy} of 5`);
  if (day.mood != null) lines.push(`Mood: ${day.mood} of 5`);
  if (day.stress != null) lines.push(`Stress: ${day.stress} of 5`);
  if (day.sleep_hours != null) lines.push(`Sleep: ${day.sleep_hours} ${day.sleep_hours === 1 ? "hour" : "hours"}`);
  if (day.no_bowel_movement) lines.push("No bowel movement");
  if (day.notes) lines.push(`Notes: ${day.notes}`);
  return lines;
}

export function symptomLines(draft: Draft, names: Names): string[] {
  return (draft.symptoms ?? []).map((s) =>
    joined(
      s.symptom_key ? names.symptom(s.symptom_key) : `${s.other_text} (your words)`,
      s.severity ? SEVERITY[s.severity] : null,
      when(s),
    ),
  );
}

export function mealLines(draft: Draft, names: Names): string[] {
  return (draft.meals ?? []).map((meal) =>
    joined(meal.description, when(meal), meal.tags?.length ? `tagged ${meal.tags.map(names.tag).join(", ")}` : null),
  );
}

const PERIOD: Record<NonNullable<Draft["period"]>, string> = {
  started: "Started that day",
  ended: "Ended that day",
};

export function periodLines(draft: Draft): string[] {
  return draft.period ? [PERIOD[draft.period]] : [];
}

export function bowelLines(draft: Draft): string[] {
  return (draft.bowel ?? []).map((entry) =>
    joined("Bowel movement", entry.stool_type ? `Bristol type ${entry.stool_type}` : null, when(entry)),
  );
}

// In the person's words, with minutes only when they gave them: nothing is
// totalled or measured against a goal.
export function activityLines(draft: Draft): string[] {
  return (draft.activities ?? []).map((activity) =>
    joined(
      activity.what,
      activity.minutes ? `${activity.minutes} ${activity.minutes === 1 ? "minute" : "minutes"}` : null,
      when(activity),
    ),
  );
}

// A medicine as the person typed it, with its dose when they gave one, so two
// of the same name with different doses can be told apart.
export function medicineName({ name, dose }: Pick<Medication, "name" | "dose">): string {
  return dose ? `${name} (${dose})` : name;
}

// A dose names a medicine only by id, so one whose medicine isn't in the
// person's list (not matched, or deleted since) can't be saved.
export function doseMedicine(dose: { medication_id?: string | null }, medicines: Medication[]): Medication | undefined {
  return medicines.find((m) => m.id === dose.medication_id);
}

export function doseLines(draft: Draft, medicines: Medication[]): string[] {
  return (draft.doses ?? []).map((dose) => {
    const medicine = doseMedicine(dose, medicines);
    // Neutral words: "not taken", never "missed".
    return joined(medicine ? medicineName(medicine) : `${dose.said} (your words)`, dose.taken ? "taken" : "not taken", when(dose));
  });
}

// True when confirming saves nothing but the check-in itself ("all fine").
export function isEmpty(draft: Draft): boolean {
  return (
    dayLines(draft).length === 0 &&
    !draft.symptoms?.length &&
    !draft.meals?.length &&
    !draft.bowel?.length &&
    !draft.activities?.length &&
    !draft.doses?.length &&
    !draft.period
  );
}
