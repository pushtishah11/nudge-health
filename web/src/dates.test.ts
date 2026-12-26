import { expect, test } from "vitest";

import { clockTime, dayName, dateIn } from "./dates";

test("a day reads as its weekday and date, wherever the browser is", () => {
  expect(dayName("2026-12-21")).toBe("Mon 21 Dec");
  expect(dayName("2027-01-01")).toBe("Fri 1 Jan");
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
