"""Everything chat says back to the user, as fixed text.

The model never writes to the user: it only fills in drafts. So every reply
is written here, where it can be read and checked, and none of them gives
advice or judges what the user said.

The "see a doctor" reply lives with the safety rules, in
app/safety/red_flags.py, next to the rules that send it.
"""

# After a reply becomes a draft, waiting for the user to confirm it.
GOT_IT = "Got it. Anything to fix before I save it?"

# When no usable draft came back. The user's message is kept, nothing is logged.
REPHRASE = "Sorry, I couldn't follow that. Could you say it another way?"

# After the user confirms a draft.
SAVED = "Saved. Thank you!"
