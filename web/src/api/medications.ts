// Medicines and supplements: the routes in app/api/medications.py.
import { request, type Schemas } from "./client";

export type Medication = Schemas["MedicationOut"];
export type MedicationIn = Schemas["MedicationIn"];

// Those still taken first, by name, then those stopped, most recent first.
export function listMedications(): Promise<Medication[]> {
  return request("GET", "/medications");
}

export function addMedication(medication: MedicationIn): Promise<Medication> {
  return request("POST", "/medications", medication);
}

// Replaces it as a whole, e.g. to say it was stopped.
export function editMedication(id: string, medication: MedicationIn): Promise<Medication> {
  return request("PUT", `/medications/${id}`, medication);
}

export function deleteMedication(id: string): Promise<void> {
  return request("DELETE", `/medications/${id}`);
}
