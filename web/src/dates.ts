// Dates and times as a person reads them, in their own time zone.

// "Mon 21 Dec" for a day like "2026-12-21". A day has no time zone: it's
// built and read in UTC, as a calendar date, not as a moment.
export function dayName(day: string): string {
  const [year, month, date] = day.split("-").map(Number);
  return new Intl.DateTimeFormat("en-GB", { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" })
    .format(new Date(Date.UTC(year!, month! - 1, date!)))
    .replace(",", "");
}

// "21 Dec", short enough to write under a chart.
export function shortDay(day: string): string {
  return dayName(day).split(" ").slice(1).join(" ");
}

// "Thu 3 Dec 2026", for days that may be in another year, like a lab report's.
export function dayWithYear(day: string): string {
  const [year] = day.split("-");
  return `${dayName(day)} ${year}`;
}

// The day n days after (or, with n below 0, before) a day like "2026-12-21".
export function addDays(day: string, n: number): string {
  const [year, month, date] = day.split("-").map(Number);
  return new Date(Date.UTC(year!, month! - 1, date! + n)).toISOString().slice(0, 10);
}

// How many days from one day to another, both included: 1 for the same day.
export function daysFrom(start: string, end: string): number {
  return (Date.parse(end) - Date.parse(start)) / 86_400_000 + 1;
}

// "12:30 am" for a moment, in the person's own time zone.
export function clockTime(moment: string, timezone: string): string {
  return new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit", timeZone: timezone })
    .format(new Date(moment))
    .toLowerCase();
}

// The date ("2026-12-21") a moment falls on in the person's own time zone:
// today unless a moment is given, e.g. the latest day a draft can move to.
export function dateIn(timezone: string, moment: Date = new Date()): string {
  // en-CA writes dates as YYYY-MM-DD.
  return new Intl.DateTimeFormat("en-CA", { timeZone: timezone }).format(moment);
}
