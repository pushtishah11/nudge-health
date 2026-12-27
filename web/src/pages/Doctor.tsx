// For my doctor: what a person brings to an appointment. Their visits, the
// questions they want to ask, and the summary to print with them on it.
import { useState } from "react";

import { Questions } from "./Questions";
import { Summary } from "./Summary";
import { Visits } from "./Visits";

export function Doctor() {
  // Counts changes to the questions, so the summary shows the new ones.
  const [version, setVersion] = useState(0);
  // The day of the last visit had, as the API splits them, if there is one.
  const [lastVisit, setLastVisit] = useState<string | null>(null);
  return (
    <main>
      <h1>For my doctor</h1>
      <Visits onLoaded={(visits) => setLastVisit(visits.past[0]?.visit_date ?? null)} />
      <Questions onChanged={() => setVersion((n) => n + 1)} />
      <Summary version={version} lastVisit={lastVisit} />
    </main>
  );
}
