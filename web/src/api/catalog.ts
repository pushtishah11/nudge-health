// The catalog: symptoms (core and by pack) and meal tags, with the names
// people read. Public and the same for everyone.
import { request, type Schemas } from "./client";

export type Catalog = Schemas["CatalogOut"];

export function getCatalog(): Promise<Catalog> {
  return request("GET", "/catalog");
}

// Readable names from the catalog, falling back to the key itself (with
// spaces) for anything it doesn't list, so nothing ever shows up blank.
export type Names = { symptom: (key: string) => string; tag: (value: string) => string };

export function namesFrom(catalog: Catalog): Names {
  const symptoms = new Map(
    [...catalog.core, ...catalog.packs.flatMap((pack) => pack.symptoms)].map((s) => [s.key, s.label]),
  );
  const tags = new Map(catalog.meal_tags.map((t) => [t.value, t.name]));
  const plain = (key: string) => key.replaceAll("_", " ");
  return {
    symptom: (key) => symptoms.get(key) ?? plain(key),
    tag: (value) => tags.get(value) ?? plain(value),
  };
}
