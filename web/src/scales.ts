// The scales people log on, worded once so the draft editor and the charts
// say the same thing.

// Energy, mood and stress are 1-5. What each end means, in people's words:
// on their own for a chart's side, and together for a heading or a field.
const rating = <Field extends string>(field: Field, name: string, low: string, high: string) => ({
  field,
  name,
  low,
  high,
  ends: `1 ${low}, 5 ${high}`,
});

export const RATINGS = [
  rating("energy", "Energy", "exhausted", "full of energy"),
  rating("mood", "Mood", "very low", "great"),
  rating("stress", "Stress", "none", "very high"),
] as const;

export type Rating = (typeof RATINGS)[number]["field"];

// The Bristol stool scale's own descriptions: what each type looks like.
export const BRISTOL: [number, string][] = [
  [1, "Type 1: separate hard lumps"],
  [2, "Type 2: lumpy, sausage-shaped"],
  [3, "Type 3: sausage-shaped with cracks"],
  [4, "Type 4: smooth and soft"],
  [5, "Type 5: soft blobs with clear edges"],
  [6, "Type 6: mushy, ragged edges"],
  [7, "Type 7: liquid"],
];
