import { expect, test } from "vitest";

import { namesFrom } from "./api/catalog";
import { bowelLines, dayLines, isEmpty, mealLines, periodLines, symptomLines, when } from "./draftText";

const names = namesFrom({
  core: [{ key: "bloating", label: "Bloating" }],
  core_markers: [],
  packs: [{ key: "pcos", name: "PCOS", symptoms: [{ key: "acne", label: "Acne" }], markers: [] }],
  meal_tags: [{ value: "legumes", name: "legumes (like rajma, chana or dal)" }, { value: "dairy", name: "dairy" }],
});

test("a time is only as exact as it was said", () => {
  expect(when({ part_of_day: "afternoon" })).toBe("in the afternoon");
  expect(when({ part_of_day: "night" })).toBe("at night");
  expect(when({ clock_time: "20:30:00" })).toBe("at 8:30 pm");
  expect(when({ clock_time: "00:05:00" })).toBe("at 12:05 am");
  expect(when({ clock_time: "12:00:00" })).toBe("at 12:00 pm");
  expect(when({})).toBeNull();
});

test("the day shows only what was given", () => {
  expect(dayLines({ day: { energy: 3, stress: 1, sleep_hours: 7.5, notes: "Long day", no_bowel_movement: false } })).toEqual([
    "Energy: 3 of 5",
    "Stress: 1 of 5",
    "Sleep: 7.5 hours",
    "Notes: Long day",
  ]);
  expect(dayLines({ day: { mood: 4, sleep_hours: 1, no_bowel_movement: true } })).toEqual([
    "Mood: 4 of 5",
    "Sleep: 1 hour",
    "No bowel movement",
  ]);
  expect(dayLines({})).toEqual([]);
});

test("symptoms read with their name, how bad and when, if said", () => {
  expect(
    symptomLines(
      {
        symptoms: [
          { symptom_key: "bloating", severity: 2, part_of_day: "afternoon" },
          { symptom_key: "acne" },
          { other_text: "itchy eyes", severity: 1, clock_time: "09:00:00" },
          { symptom_key: "not_in_catalog" },
        ],
      },
      names,
    ),
  ).toEqual(["Bloating, moderate, in the afternoon", "Acne", "itchy eyes (your words), mild, at 9:00 am", "not in catalog"]);
});

test("meals read in the person's words, with when and tags", () => {
  expect(
    mealLines(
      { meals: [{ description: "rajma chawal", part_of_day: "afternoon", tags: ["legumes", "dairy"] }, { description: "chai" }] },
      names,
    ),
  ).toEqual(["rajma chawal, in the afternoon, tagged legumes (like rajma, chana or dal), dairy", "chai"]);
});

test("bowel movements read with their type and when, if said", () => {
  expect(bowelLines({ bowel: [{ stool_type: 4, part_of_day: "morning" }, {}] })).toEqual([
    "Bowel movement, Bristol type 4, in the morning",
    "Bowel movement",
  ]);
});

test("a period reads as started or ended that day, and nothing when not said", () => {
  expect(periodLines({ period: "started" })).toEqual(["Started that day"]);
  expect(periodLines({ period: "ended" })).toEqual(["Ended that day"]);
  expect(periodLines({})).toEqual([]);
});

test("a draft with nothing in it is just a check-in", () => {
  expect(isEmpty({})).toBe(true);
  expect(isEmpty({ day: { no_bowel_movement: false }, unclear: ["something"] })).toBe(true);
  expect(isEmpty({ day: { no_bowel_movement: true } })).toBe(false);
  expect(isEmpty({ meals: [{ description: "chai" }] })).toBe(false);
  expect(isEmpty({ symptoms: [{ symptom_key: "gas" }] })).toBe(false);
  expect(isEmpty({ bowel: [{}] })).toBe(false);
  expect(isEmpty({ period: "started" })).toBe(false);
  expect(isEmpty({ period: null })).toBe(true);
});
