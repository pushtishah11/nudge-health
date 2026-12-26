// Questions for the doctor: the routes in app/api/doctor_questions.py.
import { request, type Schemas } from "./client";

export type Question = Schemas["QuestionOut"];

// The longest question the API accepts.
export const MAX_LENGTH = 1000;

// Open questions first, oldest first, then the asked ones, latest first.
export function listQuestions(): Promise<Question[]> {
  return request("GET", "/doctor-questions");
}

export function addQuestion(text: string): Promise<Question> {
  return request("POST", "/doctor-questions", { text });
}

export function editQuestion(id: string, text: string): Promise<Question> {
  return request("PATCH", `/doctor-questions/${id}`, { text });
}

// Marks it as asked. Marking it again keeps the first time.
export function markAsked(id: string): Promise<Question> {
  return request("POST", `/doctor-questions/${id}/done`);
}

export function deleteQuestion(id: string): Promise<void> {
  return request("DELETE", `/doctor-questions/${id}`);
}
