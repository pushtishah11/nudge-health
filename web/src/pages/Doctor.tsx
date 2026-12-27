// For my doctor: what a person brings to an appointment. Their visits, the
// questions they want to ask, and the summary to print with them on it.
import { useState } from "react";

import { Questions } from "./Questions";
import { Summary } from "./Summary";
import { Visits } from "./Visits";

export function Doctor() {
  // Counts changes to the questions, so the summary shows the new ones.
  const [version, setVersion] = useState(0);
  return (
    <main>
      <h1>For my doctor</h1>
      <Visits />
      <Questions onChanged={() => setVersion((n) => n + 1)} />
      <Summary version={version} />
    </main>
  );
}
