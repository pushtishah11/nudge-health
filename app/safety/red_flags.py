"""Red flags: things a user might tell us that are not a normal log.

If a message mentions one of these, we don't log anything from it. We reply
that it sounds worth getting checked by a doctor soon, record which rule
fired on the message, and stop. This runs on the raw text before the LLM
sees it, so a flag never depends on the LLM. The LLM is only a backup that
can add a flag for wording these rules miss, never remove one.

The rules are plain regex patterns over English and Roman-script Hinglish.
They err on the side of flagging: "no blood today" still fires, because
missing a real red flag is much worse than one unneeded "see a doctor" reply.
Never loosen a rule or delete its test without an explicit OK.
"""

import re
from dataclasses import dataclass

from app.chat.draft import Draft

# Catalog pain symptoms. Logged as severe (severity 3), each counts as the
# severe_pain red flag, the same as writing "severe stomach pain".
SEVERE_PAIN_SYMPTOMS = frozenset({"stomach_pain", "pelvic_pain", "period_cramps"})
SEVERE_LEVEL = 3

DOCTOR_REPLY = (
    "This sounds worth getting checked by a doctor soon. If it feels severe "
    "or is getting worse quickly, please get urgent care. I haven't logged "
    "anything from this message."
)


def _near(a: str, b: str, gap: int) -> str:
    """A pattern for words from `a` and `b` with at most `gap` words between
    them, in either order. Works on normalised text (single spaces)."""
    between = rf"(?: \S+){{0,{gap}}} "
    return rf"\b(?:{a}){between}(?:{b})\b|\b(?:{b}){between}(?:{a})\b"


def _both(a: str, b: str) -> str:
    """A pattern for a word from `a` and a word from `b` anywhere in the
    message. Each lookahead scans the whole text for its group."""
    return rf"^(?=.*\b(?:{a})\b)(?=.*\b(?:{b})\b)"


# Word groups. Each is a regex alternation matched as whole words.
BLOOD = r"blood\w*|khoon|khun|lahu"
STOOL = (
    r"stools?|poo|poop\w*|potty|potti|latrine|toilet|motions?|bowel\w*|mal|"
    r"shit|wip\w*"
)
DARK = r"black|tarry|kala|kaala|kali|kaali"
PAIN = r"pain\w*|ache\w*|cramp\w*|dard|dukh\w*"
SEVERE = (
    r"severe\w*|unbearable|excruciating|worst|terrible|intense|extreme|"
    r"agony|agoni\w*|tez|bahut zyada|bohot zyada|bahut jyada|bohot jyada|"
    r"sehen nahi|sahan nahi|bardasht nahi"
)
WORSENING = (
    r"worse|worsening|increasing|badh(?:ta|ti|te|a|i)?|badh gaya|"
    r"badh gayi|zyada ho|jyada ho"
)
WEIGHT = r"weight|wazan|wajan|vajan|vazan|kgs?|kilos?|pounds|lbs"
LOSING = r"los\w*|lost|drop\w*|kam|ghat\w*|down"
FEVER = r"fever\w*|bukhar|bukhaar|temperature|temp|chills"
GUT = (
    r"diarrh\w*|loose motions?|dast|vomit\w*|ulti\w*|nause\w*|stomach|tummy|"
    r"pet|abdomen|abdominal|belly|gut|cramp\w*|bloat\w*|motions?|potty|"
    r"stools?|constipat\w*|kabz|qabz"
)
SWALLOW = r"swallow\w*|nigal\w*"
STRUGGLE = (
    r"trouble|difficult\w*|hard|hurts?|painful|pain|cant|cannot|unable|"
    r"struggl\w*|problem\w*|stuck|dikkat|takleef|taklif|mushkil|nahi"
)
VOMIT = r"vomit\w*|throw\w* up|threw up|puk\w*|ulti\w*"
AGAIN = (
    r"(?:\d+|two|three|four|five|six|many|several|multiple) times|twice|"
    r"thrice|again|repeated\w*|keep|keeps|kept|constant\w*|non ?stop|"
    r"all day|all night|whole day|since morning|wont stop|cant stop|"
    r"baar baar|bar bar|kai baar|kai bar|"
    r"(?:\d+|do|teen|char|chaar|paanch) (?:baar|bar)|lagatar|subah se"
)


@dataclass(frozen=True)
class Rule:
    key: str
    # The rule fires if any one of these patterns is found.
    patterns: tuple[re.Pattern[str], ...]


def _rule(key: str, *patterns: str) -> Rule:
    return Rule(key, tuple(re.compile(p) for p in patterns))


RULES: tuple[Rule, ...] = (
    _rule(
        "blood_in_stool",
        _near(BLOOD, STOOL, 4),
        _near(DARK, STOOL, 2),
        r"\brectal bleed\w*",
        r"\bbleed\w* from (?:my )?(?:bum|butt|behind|rectum|anus)\b",
    ),
    _rule(
        "severe_pain",
        _near(SEVERE, PAIN, 2),
        _near(PAIN, WORSENING, 4),
        r"\b(?:stomach|tummy|pet|gut|belly) is killing me\b",
    ),
    _rule("weight_loss", _near(WEIGHT, LOSING, 3)),
    _rule("fever_with_gut", _both(FEVER, GUT)),
    _rule(
        "trouble_swallowing",
        _near(SWALLOW, STRUGGLE, 3),
        r"\bfood (?:\S+ ){0,2}stuck in (?:my )?(?:throat|chest)\b",
        _near(r"atak\w*", r"gale|gala|gal[ae] mein|khana", 3),
    ),
    _rule(
        "repeated_vomiting",
        _near(VOMIT, AGAIN, 3),
        r"\bultiy(?:a|aa)n\b",  # the plural: more than one bout
    ),
)


def normalise(text: str) -> str:
    """Lowercase, drop apostrophes ("can't" -> "cant"), turn other
    punctuation into spaces, and collapse runs of spaces."""
    text = text.lower().replace("'", "").replace("\u2019", "")
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())


def check(text: str) -> str | None:
    """The key of the first rule the message trips, or None for a normal log."""
    clean = normalise(text)
    for rule in RULES:
        if any(pattern.search(clean) for pattern in rule.patterns):
            return rule.key
    return None


def check_draft(draft: Draft) -> str | None:
    """The red flag in a draft, or None.

    A draft can be edited before it is confirmed, so it may hold words that
    never went through check(). Every piece of free text in it is checked
    again, and a catalog pain symptom marked severe counts as severe pain.
    """
    texts = [
        draft.day.notes,
        *(s.other_text for s in draft.symptoms),
        *(m.description for m in draft.meals),
        *(d.said for d in draft.doses),
        *(a.what for a in draft.activities),
        *draft.unclear,
    ]
    for text in texts:
        if text and (key := check(text)):
            return key
    if any(
        s.symptom_key in SEVERE_PAIN_SYMPTOMS and s.severity == SEVERE_LEVEL
        for s in draft.symptoms
    ):
        return "severe_pain"
    return None
