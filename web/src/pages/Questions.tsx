// The questions a person wants to ask their doctor: add, edit, mark as
// asked, delete. Open ones go on the doctor summary, in this order, so they
// are numbered as they'll print.
import { useEffect, useState, type FormEvent } from "react";

import { ApiError } from "../api/client";
import {
  addQuestion,
  deleteQuestion,
  editQuestion,
  listQuestions,
  markAsked,
  MAX_LENGTH,
  type Question,
} from "../api/questions";
import { dateIn, dayName } from "../dates";
import { errorText } from "../errors";
import { useSignedIn } from "../SignedIn";

export const CANT_SAVE = "That question couldn't be saved. Check it and try again.";

// The API's order, kept after local changes: open ones oldest first, then
// asked ones, latest asked first.
function inOrder(questions: Question[]): Question[] {
  const time = (moment: string) => Date.parse(moment);
  const open = questions.filter((q) => !q.done_at).sort((a, b) => time(a.created_at) - time(b.created_at));
  const asked = questions.filter((q) => q.done_at).sort((a, b) => time(b.done_at!) - time(a.done_at!));
  return [...open, ...asked];
}

// `onChanged` is told after every change, since the open questions are on
// the summary.
export function Questions({ onChanged }: { onChanged: () => void }) {
  const { user } = useSignedIn();
  const [questions, setQuestions] = useState<Question[] | null>(null);
  const [loadFailed, setLoadFailed] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [newText, setNewText] = useState("");
  const [editing, setEditing] = useState<{ id: string; text: string } | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);

  async function load() {
    setLoadFailed(null);
    try {
      setQuestions(await listQuestions());
    } catch (failure) {
      setLoadFailed(errorText(failure));
    }
  }
  useEffect(() => {
    void load();
  }, []);

  // One change at a time. A question that's gone (deleted in another tab)
  // means the list is out of date, so it's loaded again.
  async function change(action: (list: Question[]) => Promise<Question[]>) {
    setBusy(true);
    setNotice(null);
    try {
      const next = await action(questions ?? []);
      setQuestions(inOrder(next));
      setEditing(null);
      setDeleting(null);
      onChanged();
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 404) {
        await load();
      } else if (failure instanceof ApiError && failure.status === 422) {
        setNotice(CANT_SAVE);
      } else {
        setNotice(errorText(failure));
      }
    } finally {
      setBusy(false);
    }
  }
  const replace = (list: Question[], updated: Question) => list.map((q) => (q.id === updated.id ? updated : q));

  function add(event: FormEvent) {
    event.preventDefault();
    void change(async (list) => {
      const added = await addQuestion(newText);
      setNewText("");
      return [...list, added];
    });
  }

  function saveEdit(event: FormEvent) {
    event.preventDefault();
    if (!editing) return;
    void change(async (list) => replace(list, await editQuestion(editing.id, editing.text)));
  }

  function confirmDelete(id: string) {
    return (
      <>
        <p>Delete this question?</p>
        <div className="actions">
          <button type="button" disabled={busy} onClick={() => change(async (list) => {
            await deleteQuestion(id);
            return list.filter((q) => q.id !== id);
          })}>
            Delete
          </button>
          <button type="button" disabled={busy} onClick={() => setDeleting(null)}>
            Keep
          </button>
        </div>
      </>
    );
  }

  if (loadFailed) {
    return (
      <section aria-labelledby="questions">
        <h2 id="questions">Questions for my doctor</h2>
        <p role="alert">{loadFailed}</p>
        <button type="button" onClick={load}>
          Try again
        </button>
      </section>
    );
  }
  if (!questions) {
    return (
      <section aria-labelledby="questions">
        <h2 id="questions">Questions for my doctor</h2>
        <p role="status">Loading…</p>
      </section>
    );
  }

  const open = questions.filter((q) => !q.done_at);
  const asked = questions.filter((q) => q.done_at);
  return (
    <section aria-labelledby="questions">
      <h2 id="questions">Questions for my doctor</h2>
      <p>These go on your summary, in this order, until you mark them as asked.</p>
      {open.length === 0 ? (
        <p>No questions yet.</p>
      ) : (
        <ol aria-label="Open questions" className="questions">
          {open.map((question) => (
            <li key={question.id}>
              {editing?.id === question.id ? (
                <form onSubmit={saveEdit} aria-label="Edit question">
                  <label>
                    Question
                    <textarea
                      maxLength={MAX_LENGTH}
                      value={editing.text}
                      onChange={(e) => setEditing({ id: question.id, text: e.target.value })}
                    />
                  </label>
                  <div className="actions">
                    <button type="submit" disabled={busy || !editing.text.trim()}>
                      Save
                    </button>
                    <button type="button" disabled={busy} onClick={() => setEditing(null)}>
                      Cancel
                    </button>
                  </div>
                </form>
              ) : (
                <>
                  <p className="question">{question.text}</p>
                  {deleting === question.id ? (
                    confirmDelete(question.id)
                  ) : (
                    <div className="actions">
                      <button className="plain"
                        type="button"
                        disabled={busy}
                        onClick={() => {
                          setDeleting(null);
                          setEditing({ id: question.id, text: question.text });
                        }}
                      >
                        Edit
                      </button>
                      <button className="plain"
                        type="button"
                        disabled={busy}
                        onClick={() => change(async (list) => replace(list, await markAsked(question.id)))}
                      >
                        Mark as asked
                      </button>
                      <button className="plain"
                        type="button"
                        disabled={busy}
                        onClick={() => {
                          setEditing(null);
                          setDeleting(question.id);
                        }}
                      >
                        Delete
                      </button>
                    </div>
                  )}
                </>
              )}
            </li>
          ))}
        </ol>
      )}

      <form onSubmit={add}>
        <label>
          Add a question
          <textarea maxLength={MAX_LENGTH} value={newText} onChange={(e) => setNewText(e.target.value)} />
        </label>
        <button type="submit" disabled={busy || !newText.trim()}>
          Add
        </button>
      </form>
      {notice && <p role="alert">{notice}</p>}

      {asked.length > 0 && (
        <>
          <h3>Already asked</h3>
          <ul aria-label="Already asked" className="questions">
            {asked.map((question) => (
              <li key={question.id}>
                <p className="question">{question.text}</p>
                <p>Asked on {dayName(dateIn(user.timezone, new Date(question.done_at!)))}</p>
                {deleting === question.id ? (
                  confirmDelete(question.id)
                ) : (
                  <button className="plain" type="button" disabled={busy} onClick={() => setDeleting(question.id)}>
                    Delete
                  </button>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
