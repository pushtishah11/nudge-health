import { expect, test } from "vitest";

import { addDays, clockTime, dateIn, dayName, dayWithYear, daysFrom } from "./dates";

test("a day reads as its weekday and date, wherever the browser is", () => {
  expect(dayName("2026-12-21")).toBe("Mon 21 Dec");
  expect(dayName("2027-01-01")).toBe("Fri 1 Jan");
});

test("a day can say its year too", () => {
  expect(dayWithYear("2026-12-03")).toBe("Thu 3 Dec 2026");
  expect(dayWithYear("2027-01-01")).toBe("Fri 1 Jan 2027");
});

test("a moment reads as a time in the person's own zone", () => {
  // 19:00 UTC is 12:30 the next morning in India.
  expect(clockTime("2026-12-21T19:00:00Z", "Asia/Kolkata")).toBe("12:30 am");
  expect(clockTime("2026-12-21T19:00:00Z", "Europe/London")).toBe("7:00 pm");
});

test("a moment's date is the one in the person's own zone", () => {
  // 19:00 UTC on the 21st is already the 22nd in India.
  const moment = new Date("2026-12-21T19:00:00Z");
  expect(dateIn("Asia/Kolkata", moment)).toBe("2026-12-22");
  expect(dateIn("America/New_York", moment)).toBe("2026-12-21");
});

test("days are added and counted as calendar days, across months and years", () => {
  expect(addDays("2026-12-22", -89)).toBe("2026-09-24");
  expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
  expect(addDays("2028-02-28", 1)).toBe("2028-02-29");
  expect(daysFrom("2026-12-22", "2026-12-22")).toBe(1);
  expect(daysFrom("2026-09-24", "2026-12-22")).toBe(90);
  expect(daysFrom("2028-01-01", "2028-12-31")).toBe(366);
});
