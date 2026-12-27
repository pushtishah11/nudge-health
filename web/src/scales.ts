// The scales people log on, worded once so the draft editor and the charts
// say the same thing.

// Energy, mood and stress are 1-5. What each end means, in people's words.
export const RATINGS = [
  { field: "energy", name: "Energy", ends: "1 exhausted, 5 full of energy" },
  { field: "mood", name: "Mood", ends: "1 very low, 5 great" },
  { field: "stress", name: "Stress", ends: "1 none, 5 very high" },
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
