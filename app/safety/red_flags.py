"""Red flags: things a user might tell us that are not a normal log.

If a message mentions one of these, we don't log anything from it. We reply
that it sounds worth getting checked by a doctor soon, record which rule
fired on the message, and stop. This runs on the raw text before the LLM
sees it, so a flag never depends on the LLM. The LLM is only a backup that
can add a flag for wording these rules miss, never remove one.

The rules are plain regex patterns over English, and Hinglish typed in
Roman script or in Devanagari.
They read the text after normalise(), which leaves only words and single
spaces, so a word is any run of non-spaces: that works the same for English
and for Devanagari, whose vowel signs Python's own word rules don't count
as part of a word.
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

# Always the first thing said about a red flag. What follows it (whether a
# draft is waiting) is in app/chat/reply.py.
DOCTOR_REPLY = (
    "This sounds worth getting checked by a doctor soon. If it feels severe "
    "or is getting worse quickly, please get urgent care."
)


# Where a word starts and ends in normalised text: next to a space, or at
# either end of it.
START = r"(?<!\S)"
END = r"(?!\S)"


def _near(a: str, b: str, gap: int) -> str:
    """A pattern for words from `a` and `b` with at most `gap` words between
    them, in either order. Works on normalised text (single spaces)."""
    between = rf"(?: \S+){{0,{gap}}} "
    return rf"{START}(?:{a}){between}(?:{b}){END}|{START}(?:{b}){between}(?:{a}){END}"


def _both(a: str, b: str) -> str:
    """A pattern for a word from `a` and a word from `b` anywhere in the
    message. Each lookahead scans the whole text for its group."""
    return rf"^(?=.*{START}(?:{a}){END})(?=.*{START}(?:{b}){END})"


# Word groups. Each is a regex alternation matched as whole words; \S*
# is the rest of a word, whatever its script. Each group starts with
# English and Roman-script Hinglish and ends with Hindi in Devanagari,
# written as normalise() leaves it: no nukta (ज not ज़), anusvara not
# chandrabindu (ं not ँ). A test checks that. नहीं? is नहीं or नही, which
# is often typed without its dot.
# khooni, khuni and खूनी are "bloody", as in "khooni dast".
BLOOD = (
    r"blood\S*|khoon|khun|khooni|khuni|lahu|"
    r"खून|खूनी|लहू|रक्त|ब्लड"
)
STOOL = (
    r"stools?|poo|poop\S*|potty|potti|latrine|toilet|motions?|bowel\S*|mal|dast|"
    r"shit|wip\S*|"
    r"मल|पॉटी|पोटी|टट्टी|पाखान\S*|पखान\S*|लैट्रिन|लेट्रिन|शौच|संडास|मोशन|"
    r"टॉयलेट|स्टूल|दस्त"
)
DARK = (
    r"black|tarry|kala|kaala|kali|kaali|"
    r"काला|काली|काले"
)
# "ache" is a whole word, so the aches written as one word are listed too.
PAIN = (
    r"pain\S*|ache\S*|(?:head|stomach|tummy|belly|back)ache\S*|migraine\S*|"
    r"cramp\S*|dard|dukh\S*|"
    r"दर्द|पीडा|दुख\S*|ऐंठन|मरोड\S*"
)
SEVERE = (
    r"severe\S*|unbearable|excruciating|worst|terrible|intense|extreme|"
    r"agony|agoni\S*|tez|bahut zyada|bohot zyada|bahut jyada|bohot jyada|"
    r"sehen nahi|sahan nahi|bardasht nahi|"
    r"तेज|असहनीय|भयंकर|भयानक|बहुत ज्यादा|बहुत जादा|बहोत ज्यादा|"
    r"सहन नहीं?|सहा नहीं?|बर्दाश्त नहीं?"
)
WORSENING = (
    r"worse|worsening|increasing|badh(?:ta|ti|te|a|i)?|badh gaya|"
    r"badh gayi|zyada ho|jyada ho|"
    r"बढ(?:ता|ती|ते|ा|ी)?|ज्यादा हो|जादा हो"
)
WEIGHT = (
    r"weight|wazan|wajan|vajan|vazan|kgs?|kilos?|pounds|lbs|"
    r"वजन|किलो|केजी"
)
LOSING = (
    r"los\S*|lost|drop\S*|kam|ghat\S*|down|"
    r"कम|घट\S*|गिर\S*"
)
FEVER = (
    r"fever\S*|bukhar|bukhaar|temperature|temp|chills|"
    r"बुखार|ज्वर|फीवर|तापमान|कंपकंपी"
)
GUT = (
    r"diarrh\S*|loose motions?|dast|vomit\S*|ulti\S*|nause\S*|stomach|tummy|"
    r"pet|abdomen|abdominal|belly|gut|cramp\S*|bloat\S*|motions?|potty|"
    r"stools?|constipat\S*|kabz|qabz|"
    r"दस्त|उल्टी\S*|उल्टि\S*|उलटी\S*|उलटि\S*|मतली|मितली|जी मिचल\S*|पेट|आंत\S*|"
    r"कब्ज\S*|मरोड\S*|ऐंठन|मोशन|पॉटी|पोटी|टट्टी"
)
SWALLOW = (
    r"swallow\S*|nigal\S*|"
    r"निगल\S*"
)
STRUGGLE = (
    r"trouble|difficult\S*|hard|hurts?|painful|pain|cant|cannot|unable|"
    r"struggl\S*|problem\S*|stuck|dikkat|takleef|taklif|mushkil|pareshani|preshani|"
    r"dard|nahi|"
    r"दिक्कत|तकलीफ|मुश्किल|परेशानी|दर्द|नहीं?"
)
VOMIT = (
    r"vomit\S*|throw\S* up|threw up|puk\S*|ulti\S*|"
    r"उल्टी\S*|उलटी\S*"
)
AGAIN = (
    r"(?:\d+|two|three|four|five|six|many|several|multiple) times|twice|"
    r"thrice|again|repeated\S*|keep|keeps|kept|constant\S*|non ?stop|"
    r"all day|all night|whole day|since morning|wont stop|cant stop|"
    r"baar baar|bar bar|kai baar|kai bar|"
    r"(?:\d+|do|teen|char|chaar|paanch) (?:baar|bar)|lagatar|subah se|"
    r"बार बार|कई बार|(?:\d+|दो|तीन|चार|पांच) बार|लगातार|सुबह से|"
    r"रुक\S* (?:ही )?नहीं?"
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
        rf"{START}rectal bleed\S*",
        rf"{START}bleed\S* from (?:my )?(?:bum|butt|behind|rectum|anus){END}",
    ),
    _rule(
        "severe_pain",
        _near(SEVERE, PAIN, 2),
        _near(PAIN, WORSENING, 4),
        rf"{START}(?:stomach|tummy|pet|gut|belly) is killing me{END}",
    ),
    _rule("weight_loss", _near(WEIGHT, LOSING, 3)),
    _rule("fever_with_gut", _both(FEVER, GUT)),
    _rule(
        "trouble_swallowing",
        _near(SWALLOW, STRUGGLE, 3),
        rf"{START}food (?:\S+ ){{0,2}}stuck in (?:my )?(?:throat|chest){END}",
        _near(r"atak\S*|अटक\S*", r"gale|gala|gal[ae] mein|khana|गले|गला|खाना", 3),
    ),
    _rule(
        "repeated_vomiting",
        _near(VOMIT, AGAIN, 3),
        # The plural, more than one bout: ultiyan, उल्टियां and उल्टियों,
        # each also spelled उलट-, and उल्टीयां, a common misspelling.
        rf"{START}(?:ultiy(?:a|aa)n|(?:उल्टि|उल्टी|उलटि|उलटी)(?:यां|यों)){END}",
    ),
)


# Devanagari's vowel signs, virama, nasal marks and the rest are part of a
# word, though Python doesn't count them as word characters. Its full stops
# (danda, double danda) and abbreviation sign aren't.
_DEVANAGARI = "\u0900-\u0963\u0966-\u096f\u0971-\u097f"
_NOT_A_WORD = re.compile(rf"[^\w\s{_DEVANAGARI}]")
# The same word is typed more than one way, so each is made one: a letter
# with a nukta (the dot in ज़) becomes the letter, typed as one character or
# as two, and chandrabindu (ँ) becomes anusvara (ं). Merging sounds this way
# can only make a rule match more.
_ONE_SPELLING = str.maketrans({
    "\u0958": "\u0915", "\u0959": "\u0916", "\u095a": "\u0917", "\u095b": "\u091c",
    "\u095c": "\u0921", "\u095d": "\u0922", "\u095e": "\u092b", "\u095f": "\u092f",
    "\u093c": None, "\u0901": "\u0902",
})


def normalise(text: str) -> str:
    """Lowercase, drop apostrophes ("can't" -> "cant"), give Devanagari one
    spelling, turn other punctuation into spaces, and collapse runs of
    spaces. What's left is words, whole, and single spaces."""
    text = text.lower().replace("'", "").replace("\u2019", "").translate(_ONE_SPELLING)
    text = _NOT_A_WORD.sub(" ", text)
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
