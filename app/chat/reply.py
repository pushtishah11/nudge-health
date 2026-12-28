"""Everything chat says back to the user, as fixed text.

The model never writes to the user: it only fills in drafts. So every reply
is written here, where it can be read and checked, and none of them gives
advice or judges what the user said.

The "see a doctor" reply lives with the safety rules, in
app/safety/red_flags.py, next to the rules that send it. A red flag's reply
always starts with it; the endings here only say what happens next.
"""

from app.safety.red_flags import DOCTOR_REPLY

# The evening nudge (app/nudge.py), for those who turned it on. It asks, and
# names what can be said, without asking for anything in particular.
NUDGE = "How was today? Tell me in your own words: what you ate, how you felt, anything else."

# After a reply becomes a draft, waiting for the user to confirm it.
GOT_IT = "Got it. Anything to fix before I save it?"

# When no usable draft came back. The user's message is kept, nothing is logged.
REPHRASE = "Sorry, I couldn't follow that. Could you say it another way?"

# After the user confirms a draft.
SAVED = "Saved. Thank you!"

# A red flag that was still drafted: see a doctor first, then it can be saved.
FLAGGED_DRAFTED = f"{DOCTOR_REPLY} I've still drafted what you said, so you can save it to your log. Anything to fix first?"

# A draft that became a red flag when it was saved, e.g. edited to severe.
FLAGGED_SAVED = f"{DOCTOR_REPLY} I've saved it to your log."

# A red flag with no draft, because drafting failed or isn't set up. The
# doctor reply never waits on the AI.
FLAGGED_NOT_LOGGED = f"{DOCTOR_REPLY} I haven't logged anything from this message."
