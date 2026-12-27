// "1 day", "3 days": counts read as words, the same way on every chart.
export function count(n: number, one: string, many = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`;
}

// What a day's column says when there's nothing on it to say.
export const NO_CHECK_IN = "no check-in";
export const NOT_REPORTED = "not reported";
