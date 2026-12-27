"""The red-flag rules. Every message here is made up.

Each rule has phrasings that must fire, in English and Hinglish, and there
is a list of ordinary check-ins that must not. If you change a rule, add the
phrasing that made you change it.
"""

import pytest

from app.chat.draft import Draft
from app.packs import CORE_SYMPTOMS, PACKS
from app.safety.red_flags import RULES, SEVERE_PAIN_SYMPTOMS, check, check_draft, normalise

MUST_FIRE = {
    "blood_in_stool": [
        "there was blood in my stool this morning",
        "Saw some BLOOD when I wiped!!",
        "bloody poop after lunch",
        "stools were black and tarry",
        "toilet paper had blood on it",
        "a little rectal bleeding today",
        "bleeding from my bum after potty",
        "potty mein khoon aaya",
        "latrine me blood tha",
        "aaj motion mein khoon tha",
        "kaali potty hui aaj",
        "no blood in stool today",  # we don't try to read negation: safer
    ],
    "severe_pain": [
        "severe stomach pain since dinner",
        "the cramps were unbearable",
        "worst pain I've had in my belly",
        "pain is getting worse every hour",
        "my stomach is killing me",
        "pet mein bahut tez dard",
        "dard badh raha hai",
        "pet dard sehen nahi ho raha",
        "bahut zyada cramps aaj",
    ],
    "weight_loss": [
        "lost 4 kg this month without trying",
        "I keep losing weight and don't know why",
        "my weight is dropping",
        "wazan kam ho raha hai",
        "vajan ghat gaya 3 kilo",
    ],
    "fever_with_gut": [
        "had a fever and diarrhea all day",
        "running a temperature, stomach hurts",
        "bukhar hai aur loose motions",
        "bukhaar ke saath ulti jaisa lag raha",
        "chills and my tummy is cramping",
    ],
    "trouble_swallowing": [
        "having trouble swallowing food",
        "it hurts to swallow",
        "can't swallow properly since yesterday",
        "food feels stuck in my throat",
        "nigalne mein dikkat ho rahi hai",
        "khana nigal nahi pa rahi",
        "khana gale mein atak raha hai",
    ],
    "repeated_vomiting": [
        "vomited 3 times today",
        "I keep throwing up",
        "threw up again after dinner",
        "vomiting all night",
        "can't stop vomiting",
        "baar baar ulti ho rahi hai",
        "kai baar ulti hui",
        "subah se ulti ho rahi hai",
        "ultiyan ho rahi hain",
    ],
}

MUST_NOT_FIRE = [
    "slept 7 hours, energy 3, a bit bloated after lunch",
    "mild cramps after lunch",
    "blood test tomorrow morning",
    "had rajma chawal and curd for dinner",
    "normal potty in the morning",
    "pet thoda phool raha hai",
    "thoda dard tha shaam ko",
    "vomited once after dinner, fine now",
    "ek baar ulti hui",
    "felt like vomiting but didn't",
    "weight is the same as last week",
    "gained a kilo",
    "swallowed my pills fine",
    "had a fever last month",  # no gut symptom with it
    "stomach felt better today",
    "dard thoda tha, din badhiya tha",  # "badhiya" (great) is not "badh" (rising)
    "vajan same hai, kamar dard thoda",  # "kamar" (lower back) is not "kam" (less)
    "",
]


FIRE_CASES = [
    pytest.param(message, key, id=f"{key}: {message}")
    for key, messages in MUST_FIRE.items()
    for message in messages
]


@pytest.mark.parametrize(("message", "key"), FIRE_CASES)
def test_a_red_flag_message_fires_its_rule(message, key):
    assert check(message) == key


@pytest.mark.parametrize("message", MUST_NOT_FIRE)
def test_an_ordinary_check_in_is_not_a_red_flag(message):
    assert check(message) is None


def test_every_rule_has_messages_that_fire_it():
    # A new rule without tests fails here.
    assert {rule.key for rule in RULES} == set(MUST_FIRE)


def test_rule_keys_are_unique():
    keys = [rule.key for rule in RULES]
    assert len(keys) == len(set(keys))


def test_normalise_lowercases_and_strips_punctuation():
    assert normalise("  Can't   SWALLOW!!  ") == "cant swallow"
    assert normalise("can\u2019t") == "cant"


# ---------------------------------------------------------------- drafts


@pytest.mark.parametrize(
    ("draft", "key"),
    [
        ({"day": {"notes": "there was blood in my stool"}}, "blood_in_stool"),
        ({"symptoms": [{"other_text": "potty mein khoon"}]}, "blood_in_stool"),
        ({"symptoms": [{"other_text": "severe cramps"}]}, "severe_pain"),
        ({"meals": [{"description": "dal, then vomited 3 times"}]}, "repeated_vomiting"),
        ({"unclear": ["nigalne mein dikkat"]}, "trouble_swallowing"),
        ({"doses": [{"said": "painkiller for the unbearable pain", "taken": True}]}, "severe_pain"),
        ({"activities": [{"what": "walk, then vomited 3 times"}]}, "repeated_vomiting"),
        ({"symptoms": [{"symptom_key": "stomach_pain", "severity": 3}]}, "severe_pain"),
        ({"symptoms": [{"symptom_key": "pelvic_pain", "severity": 3}]}, "severe_pain"),
        ({"symptoms": [{"symptom_key": "period_cramps", "severity": 3}]}, "severe_pain"),
    ],
)
def test_an_edited_draft_with_a_red_flag_is_caught(draft, key):
    assert check_draft(Draft.model_validate(draft)) == key


@pytest.mark.parametrize(
    "draft",
    [
        {},
        {
            "day": {"mood": 3, "notes": "a calm day"},
            "symptoms": [{"symptom_key": "bloating", "severity": 2}],
            "meals": [{"description": "rajma chawal", "tags": ["legumes"]}],
            "bowel": [{"stool_type": 4}],
            "doses": [{"said": "my thyroid tablet", "taken": True}],
            "activities": [{"what": "evening walk", "minutes": 30}],
        },
        # Severe, but not a pain symptom.
        {"symptoms": [{"symptom_key": "bloating", "severity": 3}]},
        # A pain symptom, but not severe.
        {"symptoms": [{"symptom_key": "stomach_pain", "severity": 2}]},
        {"symptoms": [{"symptom_key": "stomach_pain"}]},
    ],
)
def test_an_ordinary_draft_has_no_red_flag(draft):
    assert check_draft(Draft.model_validate(draft)) is None


def test_the_severe_pain_symptoms_are_in_the_catalog():
    # If a key were renamed, the rule would silently stop firing.
    catalog = {s.key for s in CORE_SYMPTOMS} | {s.key for p in PACKS for s in p.symptoms}
    assert SEVERE_PAIN_SYMPTOMS <= catalog
