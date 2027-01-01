// Patterns: the possible patterns counted from a person's check-ins. Each
// sentence comes from the API word for word, counts and "not proof"
// included, with its two sides drawn as bars under it. A pattern can become
// a question for the doctor, or be hidden.
import { useEffect, useState } from "react";
import { Link } from "react-router";

import { ApiError } from "../api/client";
import { askDoctor, hideInsight, listInsights, type Insight } from "../api/insights";
import { PatternBars } from "../charts/PatternBars";
import { errorText } from "../errors";

export const ABOUT =
  "Counted from your check-ins in the last 90 days, by plain counting, no AI. Each is a possible pattern, " +
  "not proof: with this many comparisons, some will be chance.";
export const NONE_YET =
  "No possible patterns yet. Nudge compares days with and without each food tag, so it needs a few weeks " +
  "of check-ins with meals before there's enough to count.";
export const ADDED = "Added to your questions for the doctor.";
export const ALREADY_THERE = "This is already on your questions for the doctor.";

export function Patterns() {
  const [insights, setInsights] = useState<Insight[] | null>(null);
  const [loadFailed, setLoadFailed] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // What happened when a pattern was added to the questions, by its id.
  const [asked, setAsked] = useState<Record<string, string>>({});
  const [hiding, setHiding] = useState<string | null>(null);
  const [problem, setProblem] = useState<{ id: string; message: string } | null>(null);

  async function load() {
    setLoadFailed(null);
    try {
      setInsights(await listInsights());
    } catch (failure) {
      setLoadFailed(errorText(failure));
    }
  }
  useEffect(() => {
    void load();
  }, []);

  // One at a time. A pattern that's gone (it stopped passing when the
  // check-ins were recounted) means the list is out of date: load it again.
  async function act(id: string, action: () => Promise<void>) {
    setBusy(true);
    setProblem(null);
    try {
      await action();
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 404) {
        await load();
      } else {
        setProblem({ id, message: errorText(failure) });
      }
    } finally {
      setBusy(false);
    }
  }

  function addToQuestions(id: string) {
    void act(id, async () => {
      const { added } = await askDoctor(id);
      setAsked((now) => ({ ...now, [id]: added ? ADDED : ALREADY_THERE }));
    });
  }

  function hide(id: string) {
    void act(id, async () => {
      await hideInsight(id);
      setInsights((now) => now && now.filter((insight) => insight.id !== id));
    });
  }

  let body;
  if (loadFailed) {
    body = (
      <>
        <p role="alert">{loadFailed}</p>
        <button type="button" onClick={load}>
          Try again
        </button>
      </>
    );
  } else if (!insights) {
    body = <p role="status">Loading…</p>;
  } else if (insights.length === 0) {
    body = <p>{NONE_YET}</p>;
  } else {
    body = (
      <ul aria-label="Possible patterns" className="patterns">
        {insights.map((insight) => (
          <li key={insight.id}>
            <p>{insight.text}</p>
            <PatternBars insight={insight} />
            {hiding === insight.id ? (
              <>
                <p>Hide this pattern? It won't be shown again, even if it comes back.</p>
                <div className="actions">
                  <button type="button" disabled={busy} onClick={() => hide(insight.id)}>
                    Hide
                  </button>
                  <button type="button" disabled={busy} onClick={() => setHiding(null)}>
                    Keep
                  </button>
                </div>
              </>
            ) : (
              <div className="actions">
                {!asked[insight.id] && (
                  <button type="button" disabled={busy} onClick={() => addToQuestions(insight.id)}>
                    Add to my doctor questions
                  </button>
                )}
                <button className="plain" type="button" disabled={busy} onClick={() => setHiding(insight.id)}>
                  Hide
                </button>
              </div>
            )}
            {asked[insight.id] && (
              <p role="status">
                {asked[insight.id]} <Link to="/doctor">See your questions</Link>
              </p>
            )}
            {problem?.id === insight.id && <p role="alert">{problem.message}</p>}
          </li>
        ))}
      </ul>
    );
  }

  return (
    <main>
      <h1>Possible patterns</h1>
      <p>{ABOUT}</p>
      {body}
    </main>
  );
}
