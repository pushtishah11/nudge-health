"""The red-flag rules. Every message here is made up.

Each rule has phrasings that must fire, in English and in Hinglish typed in
Roman script, in Devanagari and in both at once, and there is a list of
ordinary check-ins that must not. If you change a rule, add the
phrasing that made you change it.
"""

import re

import pytest

from app.chat.draft import Draft
from app.packs import CORE_SYMPTOMS, PACKS
from app.safety.red_flags import RULES, SEVERE_PAIN_SYMPTOMS, _near, check, check_draft, normalise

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
        "मल में खून आया",
        "पॉटी में ख़ून था",  # with a nukta
        "टट्टी के साथ लहू",
        "शौच में रक्त दिखा",
        "पाखाने में खून",
        "दस्त में खून था",
        "स्टूल में ब्लड",
        "पोटी में खून",
        "पखाने में खून",
        "लैट्रिन में खून था",
        "लेट्रिन में ब्लड",
        "संडास में खून",
        "मोशन में खून आया",
        "टॉयलेट में खून दिखा",
        "मल काला था",
        "काली पॉटी हुई आज",
        "काले रंग की पॉटी",
        "मल में खून नहीं था",  # negation, as above
        "potty में खून",
        "पॉटी mein blood tha",
        "dast mein khoon aa raha hai",
        "dast me blood tha",
        "khooni dast ho rahe hain",
        "khuni potty hui",
        "khooni motions since morning",
        "खूनी दस्त हो रहे हैं",
        "खूनी पॉटी हुई",
        "khooni दस्त",
    ],
    "severe_pain": [
        "severe stomach pain since dinner",
        "the cramps were unbearable",
        "worst pain I've had in my belly",
        "pain is getting worse every hour",
        "my stomach is killing me",
        "unbearable headache since morning",
        "worst headache of my life",
        "headache getting worse all day",
        "severe stomachache after dinner",
        "terrible tummyache since lunch",
        "the bellyache is unbearable",
        "severe backache",
        "severe migraine today",
        "migraines are getting worse",
        "bahut tez headache",
        "migraine badh raha hai",
        "pet mein bahut tez dard",
        "dard badh raha hai",
        "pet dard sehen nahi ho raha",
        "bahut zyada cramps aaj",
        "पेट में बहुत तेज़ दर्द",
        "असहनीय पीड़ा",
        "भयंकर मरोड़ उठ रही है",
        "बहुत ज़्यादा ऐंठन",
        "दर्द बर्दाश्त नहीं हो रहा",
        "दर्द सहन नही हो रहा",  # नहीं typed without its dot
        "दर्द सहा नहीं जा रहा",
        "दर्द सहा नही जा रहा",
        "दर्द बर्दाश्त नही हो रहा",
        "भयानक दर्द",
        "बहुत जादा दर्द",
        "बहोत ज्यादा दर्द",
        "तेज़ दुख रहा है",
        "दर्द जादा हो रहा है",
        "दर्द बढ़ता जा रहा है",
        "ऐंठन बढ़ती जा रही है",
        "मरोड़ बढ़ते जा रहे हैं",
        "दर्द बढ़ा है",
        "ऐंठन बढ़ी है",
        "पेट दर्द बढ़ गया है",
        "पेट दर्द ज़्यादा हो रहा है",
        "dard बढ़ रहा है",
    ],
    "weight_loss": [
        "lost 4 kg this month without trying",
        "I keep losing weight and don't know why",
        "my weight is dropping",
        "wazan kam ho raha hai",
        "vajan ghat gaya 3 kilo",
        "वज़न कम हो रहा है",
        "बिना कोशिश के वजन घट गया",
        "3 किलो कम हो गया",
        "वजन गिर रहा है",
        "वजन घटता जा रहा है",
        "वजन गिरता जा रहा है",
        "2 केजी कम हुआ",
        "वजन kam ho raha hai",
    ],
    "fever_with_gut": [
        "had a fever and diarrhea all day",
        "running a temperature, stomach hurts",
        "bukhar hai aur loose motions",
        "bukhaar ke saath ulti jaisa lag raha",
        "chills and my tummy is cramping",
        "बुख़ार है और दस्त",
        "बुखार के साथ उल्टी",
        "बुखार और उल्टियाँ",
        "ज्वर और मतली",
        "फीवर है, पेट खराब है",
        "बुखार है, जी मिचला रहा है",
        "कँपकँपी और पेट में मरोड़",  # chandrabindu
        "तापमान 101 है, दस्त भी",
        "बुखार और उलटी",
        "बुखार और उलटियां",
        "बुखार और मितली",
        "बुखार, आंतों में दर्द",
        "बुखार और कब्ज़",
        "बुखार और मरोड़",
        "बुखार के साथ ऐंठन",
        "बुखार और लूज़ मोशन",
        "बुखार, पतली पॉटी",
        "बुखार और पतली पोटी",
        "बुखार और पतली टट्टी",
        "bukhar है और पेट दर्द",
    ],
    "trouble_swallowing": [
        "having trouble swallowing food",
        "it hurts to swallow",
        "can't swallow properly since yesterday",
        "food feels stuck in my throat",
        "nigalne mein dikkat ho rahi hai",
        "khana nigal nahi pa rahi",
        "khana gale mein atak raha hai",
        "निगलने में दिक्कत हो रही है",
        "निगलने में तकलीफ़",
        "निगलने में दर्द होता है",
        "निगलने में परेशानी",
        "खाना निगल नहीं पा रही",
        "गोली निगल नही पा रही",
        "निगलना मुश्किल है",
        "गोली गले में अटक गई",
        "गला अटक सा रहा है",
        "खाना अटकता है",
        "खाना गले में अटक रहा है",
        "nigalne में दिक्कत",
        "nigalne mein dard hota hai",
        "khana nigalne me dard",
        "nigalne mein pareshani ho rahi hai",
        "goli nigalne mein preshani",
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
        "बार-बार उल्टी हो रही है",
        "कई बार उल्टी हुई",
        "तीन बार उलटी हुई",
        "दो बार उल्टी हुई",
        "चार बार उलटी हुई",
        "पाँच बार उल्टी हुई",
        "३ बार उल्टी हुई",  # Devanagari digits
        "सुबह से उल्टी हो रही है",
        "लगातार उल्टी",
        "उल्टी रुक नहीं रही",
        "उलटी रुक ही नही रही",
        "उल्टी रुकती नहीं",
        "उल्टियाँ हो रही हैं",
        "उलटियां हुईं",
        "उल्टीयां हो रही हैं",  # a common misspelling
        "उलटीयों से परेशान हूं",
        "3 बार ulti hui",
    ],
}

MUST_NOT_FIRE = [
    "slept 7 hours, energy 3, a bit bloated after lunch",
    "mild cramps after lunch",
    "a mild headache after work",
    "had a migraine last week, fine now",
    "quite a bit of headache",  # the demo's words for moderate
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
    "goli aaram se nigal li",  # swallowed easily, no trouble
    "had a fever last month",  # no gut symptom with it
    "stomach felt better today",
    "dard thoda tha, din badhiya tha",  # "badhiya" (great) is not "badh" (rising)
    "vajan same hai, kamar dard thoda",  # "kamar" (lower back) is not "kam" (less)
    "went to the temple, stomach was fine",  # "temple" is not "temp"
    "aaj do baar dast hue",  # loose motions, with no blood
    "khooni film dekhi raat ko",  # "khooni" (bloody) with no stool
    "खूनी फिल्म देखी",
    "आज पेट ठीक था",
    "दाल चावल खाया",
    "पेट थोड़ा फूला हुआ है",
    "शाम को थोड़ा दर्द था",
    "एक बार उल्टी हुई",
    "कल खून की जांच है",
    "मलाई वाली खीर खाई, कल खून की जांच है",  # मलाई (cream) is not मल
    "सुबह सामान्य पॉटी हुई",
    "कमर में थोड़ा दर्द, वजन वही है",  # कमर (lower back) is not कम
    "दिन बढ़िया था, दर्द थोड़ा था",  # बढ़िया (great) is not बढ़ (rising)
    "एक किलो वज़न बढ़ा",
    "पिछले महीने बुखार था",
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


def test_normalise_keeps_devanagari_words_whole():
    # Vowel signs, virama and nasal marks stay; the danda is a full stop.
    assert normalise("पेट में बहुत दर्द। आज ठीक॥") == "पेट में बहुत दर्द आज ठीक"
    assert normalise("potty में खून, 3 बार!") == "potty में खून 3 बार"


@pytest.mark.parametrize(
    ("ways", "one"),
    [
        # ज़ typed as one character, and as ज with a nukta, and without it.
        (["\u095b\u094d\u092f\u093e\u0926\u093e", "\u091c\u093c\u094d\u092f\u093e\u0926\u093e", "ज्यादा"], "ज्यादा"),
        (["\u0921\u093c", "\u095c", "ड"], "ड"),
        (["\u0916\u093c\u0942\u0928", "\u0959\u0942\u0928", "खून"], "खून"),
        # Chandrabindu and anusvara.
        (["आँत", "आंत"], "आंत"),
    ],
)
def test_normalise_gives_devanagari_one_spelling(ways, one):
    assert {normalise(way) for way in ways} == {one}


def test_the_rules_hold_devanagari_as_normalise_leaves_it():
    # A rule reads normalised text, so a word written with a nukta or a
    # chandrabindu could never match: ज़्यादा in a rule would miss every
    # message. Each run of Devanagari in the patterns must come out of
    # normalise() unchanged.
    runs = {
        run
        for rule in RULES
        for pattern in rule.patterns
        for run in re.findall("[\u0900-\u097f]+", pattern.pattern)
    }
    assert runs, "the rules have no Devanagari"
    assert {run for run in runs if normalise(run) != run} == set()


def test_a_word_is_matched_whole_in_either_script():
    pattern = re.compile(_near("खून", "मल", 4))

    assert pattern.search(normalise("मल में खून आया"))
    assert pattern.search(normalise("खून, मल में"))
    # Inside a longer word it isn't the word: मलाई is cream, कमल a lotus,
    # कोमल soft. Python's own word start would find one after कोमल's vowel sign.
    assert not pattern.search(normalise("मलाई में खून"))
    assert not pattern.search(normalise("कमल में खून"))
    assert not pattern.search(normalise("कोमल में खून"))
    assert not pattern.search(normalise("मल में खूनी"))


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
        ({"symptoms": [{"other_text": "पॉटी में खून"}]}, "blood_in_stool"),
        ({"unclear": ["निगलने में दिक्कत"]}, "trouble_swallowing"),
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
        {
            "day": {"notes": "आज पेट ठीक था"},
            "meals": [{"description": "दाल चावल", "tags": ["legumes"]}],
            "activities": [{"what": "शाम को सैर", "minutes": 30}],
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
