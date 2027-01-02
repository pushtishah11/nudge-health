# Nudge Health

Nudge (working name) is a health tracker for people with gut issues and hormonal
conditions (PCOS, thyroid), diagnosed or not. It texts you each night, you reply in
plain words or Hinglish, and it logs what you said once you confirm it. A web
dashboard shows trends, labs, possible patterns and a one-page doctor summary.

Conditions are "packs": gut is core and everyone gets it, PCOS and thyroid add their
own symptoms, questions and lab markers. Adding a pack never changes the core app.

## Principles (non-negotiable)

- **Notice, never advise.** Show patterns and suggest questions for a doctor. Never
  say what to eat, take or do. Never diagnose.
- **Never judge.** No good/bad colours, no "normal/abnormal". Lab values are only
  below / within / above the range printed on that report.
- **Show the counts.** Every insight says "8 of 11 days" and is a possible pattern,
  never proof.
- **The user confirms everything** the AI logs or extracts before it is saved.
- **No calories, macros, weight targets, streaks or cycle predictions.**
- **Health data is never sold. No ads.**

## The one rule behind the architecture

The LLM only turns messages and lab PDFs into drafts. Plain code does everything else.

```
message in (in-app / WhatsApp / iMessage)
  -> save the raw message
  -> safety check -> red flag? send the "see a doctor" reply first, then go on
  -> LLM turns it into a draft (messages.parsed), or raises a flag the rules missed
  -> the draft goes through the rules again (a severe pain symptom is a red flag)
  -> "Got it, anything to fix?"
  -> user confirms or edits
  -> write to the real tables
  -> insights (SQL/Python counts, no LLM)
  -> dashboard + doctor summary
```

Lab PDFs follow the same path: extract, draft, confirm, save.

## Safety rules

If a user mentions any of these, the reply says to see a doctor first:
blood in stool, severe or worsening pain, unexplained weight loss, fever with gut
symptoms, trouble swallowing, repeated vomiting.

- The reply starts with the doctor advice (`DOCTOR_REPLY`): this sounds worth
  getting checked by a doctor soon, and urgent care if it feels severe or is
  getting worse quickly.
- Record the red flag on the message. It is still drafted, and once the person
  confirms it, saved like any other log, so it shows on Trends and the doctor
  summary and counts in Patterns. Leaving it out would make a bad day look
  like a missing one.
- If drafting fails, the person still gets the doctor reply, then that nothing
  was logged from the message.
- These rules live only in `app/safety/red_flags.py`, run before the LLM, and every
  rule has tests, including Hinglish phrasings in both scripts. A rule with no
  messages that fire it fails the tests. When a rule changes, add the phrasing
  that prompted it.
- The rules lean towards flagging. They don't read negation ("no blood today"
  still fires): an unneeded "see a doctor" reply is far cheaper than a missed one.
- They cover English, and Hinglish typed in Roman script, in Devanagari, or
  both in one message. Only Hindi: Marathi, though also written in
  Devanagari, and Urdu aren't covered.
- They read the text after `normalise()`, where a word is any run of
  non-spaces, so a Devanagari vowel sign stays part of its word and मलाई is
  never मल. Each Devanagari word is given one spelling (no nukta, ँ becomes
  ं), and the rules' Hindi words are written that way; a test checks it.
- The flag stored on the message is the rule's key, e.g. `blood_in_stool`.
- A draft can be edited before it is confirmed, so confirming checks it again
  (`check_draft`): all its free text, and a catalog pain symptom (stomach pain,
  pelvic pain, period cramps) at severity 3 counts as severe pain.
- The LLM is a backup: while drafting, it can also raise a red flag for wording
  the rules missed. It can only add a flag, never remove or replace one.
- Never loosen a safety rule or delete its test without an explicit OK.

## The drafter

- `make_draft()` in `app/chat/parse.py` sends one reply to Claude and gets back an
  `LlmReply`: a Draft, plus a red flag if the model saw one. The prompt and that
  reply shape live in `app/chat/prompt.py`.
- The model only fills in drafts. Every message a user reads is fixed text in our
  code, so the model has no way to give advice.
- It is sent the reply, the day being logged and the tracked symptom keys, never a
  name, email or id. `user_turn` takes only those three; a test fails if that
  changes.
- The model is a setting (`DRAFTER_MODEL`, default `claude-opus-5-5`). Effort is
  set explicitly, and where the model offers it, a declined request is re-run on
  another model by the API (`fallbacks: "default"`).
- What both AI features must do the same way lives in `app/claude.py`, shared
  with the lab reader: finding the key or sign-in, opting into fallbacks, and
  reading only the answering model's text.
- Only a finished reply counts. A refusal, a reply cut off at the token limit, or
  one that fails the Draft checks raises `DraftingFailed`: nothing is logged and
  the person is asked to say it another way. No key or sign-in at all raises
  `DrafterNotConfigured`, a setup problem rather than the person's.
- A symptom key that isn't in the catalog becomes free text, so the person sees
  it on the confirm screen instead of the confirm being refused.
- A dose is the person's words and taken or not. The model never says which
  medicine: it isn't sent the person's medicines, and any id it returns is
  wiped. `match_medicine` in `app/medications.py` then matches the words to
  one medicine taken that day, by its whole name, only when exactly one
  fits. Otherwise the person chooses it.
- An activity is the person's words, with minutes only when they gave a
  number ("aadha ghanta" is 30, "a long walk" has none). The model never
  estimates, and never adds steps, distance, calories or how hard it was.
- In the prompt's severity table, 3 uses only the words the safety rules already
  treat as severe, so "bahut dard" doesn't become a doctor reply the rules
  deliberately let through. A test checks each word in the table against the
  rules, in both scripts. Words the person typed are copied in their script.
- Tests never call the API. They use a fake client that returns the SDK's real
  response types, so CI needs no key.
- Errors and logs never hold message text or drafts. Pydantic errors quote the
  values they reject, so only their count is logged.
- After changing the prompt, try it on made-up messages with `app.chat.try_draft`.

## Chat

- Every channel's messages take the same path, in `app/chat/inbox.py`.
  `save_inbound` stores the message and the caller commits straight away, so it
  is kept even if drafting crashes and no transaction stays open during the AI
  call. `draft_message` then runs the rules, the drafter and `check_draft`, and
  the caller commits again. A channel is only an adapter around these two.
- Every reply we send is fixed text in `app/chat/reply.py` (the doctor reply
  lives with the safety rules). Replies are saved as outbound messages on the
  same channel and day as the message they answer.
- In-app chat is `/messages`: send, list, confirm, discard. A pending draft
  comes with `not_mentioned`, the tracked symptoms confirming will count as not
  present, so the person sees that before agreeing to it.
- Several drafts can be pending at once; each is confirmed on its own and merged
  into its day. Fixing a draft by chatting isn't built: the draft is edited.
- Each message is a paid AI call, so a user can send 20 in 24 hours. After that
  the answer is 429 and nothing is saved. If the drafter isn't set up, the
  answer is 503 and the message is kept, unless it was a red flag: then the
  doctor reply is still sent.

## Evening nudge

- A person can ask Nudge to ask how their day was each evening: on or off,
  and a time in their own time zone (`users.nudge_on`, `checkin_time`). It's
  off until they turn it on: setup must be told, and starts unticked at 9pm.
  Turning it off keeps the time.
- `python -m app.nudge` (`app/nudge.py`) asks everyone due, once; a scheduler
  runs it every few minutes, and `--every 300` keeps it running locally. The
  question is fixed text (`NUDGE` in `app/chat/reply.py`), saved as Nudge's
  message in their conversation for the day it asks about, and the reply
  goes the usual way. No AI call, nothing paid.
- It's due from their time until their check-in day ends at 4am
  (`due_day`), the stretch in which a reply counts for that day. A time
  before 4am, like 1am, asks about the day just ending.
- Not sent before setup or with it off, on a day already checked in or
  written to Nudge about, or twice for one day: `users.nudged_on` is the last
  day asked about, read and set with the person's row locked, so two runs
  at once can't both send. One person's failure doesn't stop the rest.
- Logs say how many were sent, never who or what.
- Only in the app for now: it waits on Today. A phone channel would send it
  as an adapter, and people on another channel aren't asked until one exists.

## Insights

- Plain counting over the last 90 days of check-ins, never an LLM. Each sentence
  gives both sides ("8 of the 11 days you logged dairy, and 3 of the 14 days you
  logged meals without it") and ends "A possible pattern, not proof."
- `app/insights/days.py` is where the missing-data rules live: only confirmed
  check-ins exist, a symptom is True/False only on days it was tracked, a meal tag
  only on days with meals logged, the stress rating and sleep only on days
  they were given. Otherwise the answer is None and insights leave the day
  out. Being inside a recorded period is True or False (`period_days` in
  `app/periods.py`, shared with trends): False only means none was
  recorded. A new insight builds on `Day` and never re-reads the tables.
- One file per insight type, each a pure function from days to `Finding`s, listed
  in `INSIGHTS` in `app/insights/refresh.py`:
  - symptom x meal tag (`meal_tags.py`): days with the tag against days with
    meals logged but none with it.
  - symptom x stress (`stress.py`): days rated 4 or 5 against days rated 1 to
    3, the person's own scale split down the middle. The sentence gives the
    numbers and never says "high stress". Energy and mood aren't compared:
    each would add another pair per symptom, another chance for a pattern
    that's only chance.
  - symptom x sleep (`sleep.py`): days after a night under the person's own
    middle night against days after one of the middle or longer. A day's
    sleep is the night before it. The middle is worked out as the summary's
    "middle night" is (the lower middle), over the pattern's 90 days, and
    stored in tenths of an hour (`middle_tenths`), so the split is theirs
    and the sentence names it: "after you slept under 6.5 hours". A night
    of the middle is on the longer side. Never "poor", "short" or "enough".
  - symptom x period (`period.py`): check-in days inside a period the
    person recorded against their other check-in days: "6 of the 8 days
    in a period you recorded, and on 9 of the 52 other days". A period
    not recorded puts its days on the other side, which can hide a
    pattern but never make one up. Period cramps are left out, since they
    come with periods by definition. It never predicts a period or says
    anything about a cycle.
- Every two-sided insight counts and judges through `app/insights/compare.py`,
  so they share one set of thresholds, kept as named constants: at least 5 days
  on each side, the symptom on at least 3 days of the first kind, and at least
  25 points more often on them. Each tracked symptom is compared with the 8
  meal tags, with stress, with sleep and with periods, 11 pairs each
  (about 130 for a dozen symptoms), so some patterns will be chance; the thresholds reduce
  that but can't remove it.
- Only "more often" is shown. "Less often with dairy" reads like a reason to eat
  dairy, which is advice. Sentences never say cause or trigger, the stress
  one never says anything about lowering stress, and the sleep one never
  says anything about sleeping more.
- Insights are recounted when read (`GET /insights`), so every place that changes
  a check-in doesn't need to remember to. A row is kept per type and subject; one
  that stops passing is deleted unless dismissed, so a dismissal sticks.
- An insight can become a question for the doctor (`POST /insights/{id}/question`).
  Each type has a question template beside its sentence, listed in `QUESTIONS`
  in `refresh.py`. It asks, never concludes: "Bloating on 8 of the 11 days I
  logged dairy, and on 3 of the 14 days without it. Could they be related?"
- Each type also has its sentence in the person's own voice ("days I logged
  dairy"), for the summary, listed in `IN_MY_WORDS`. Both voices come from
  one function, so they differ only in "you" and "I". A test fails if a type
  is missing its question or its sentence in their voice.
- Each type names its two kinds of day (`SIDES` in `refresh.py`), as labels
  for the bars on Patterns: "Days you logged dairy", "Days you logged meals
  without it". The sentence is built from the same two phrases, so a label
  is always its own words, and a test checks each one appears in the
  sentence after its count. `GET /insights` sends them as `side_with` and
  `side_without`, worked out when read, never stored. A test fails if a
  type is missing them.

## Doctor summary

- One page the person brings to an appointment, for a date range (default the
  last 90 days, at most 366, never past today). `GET /summary` is JSON for the
  dashboard; `GET /summary/print` is a plain HTML page to print or save as a PDF.
  Both build it with `build_summary` in `app/summary/build.py`, so they can't
  disagree.
- Plain counting with the same missing-data rules as insights (`Day`): symptoms
  as days present out of days tracked and checked in, with the worst severity
  of each day; energy, mood and stress as days per score, never averages; sleep
  as the middle night and the range. Free text and untracked symptoms show only
  the days they were logged, with nothing to count against.
- The header says "Check-ins on X of Y days", so missing days show as missing,
  and "Made from what I logged in Nudge. Not a diagnosis."
- Red flags are shown as day and kind only, never the message text. What a
  flagged message logged is counted like any other day. Every
  safety rule needs a name in `RED_FLAG_NAMES` (`app/summary/sections.py`);
  a test fails if one is missing.
- Insights appear in the person's voice (`IN_MY_WORDS`), with the counts
  Patterns shows and their own 90-day window, which their sentence names.
  Open doctor questions appear whatever their date.
- Lab reports whose sample was taken in the range appear oldest first, each
  result with its report's own range and where it sits against it, read with
  `confirmed_reports` like the Labs page. The section is left out when empty.
- Medicines and supplements taken on at least one day in the range appear
  as the Medicines page lists them, read with the same
  `recorded_medications`: the name and dose as typed, and the days as far as
  they're known. One with no start day can't be ruled out, so it's shown.
  Left out when empty.
- Activities logged on check-in days in the range appear after bowel
  movements, most days first, each in the person's words, grouped as
  free-text symptoms are (trimmed and lowercased, so "walk" and "evening
  walk" stay apart): "logged on N days", with nothing to count against.
  Minutes appear only as said: the shortest and longest for one time, and
  how many days that range comes from. They're never added up, there's no
  count of days with any activity, and the section is left out when empty.
- Periods that started in the range appear oldest first: how long each
  lasted (one still going, so far, up to today), the days since the start of
  the one before, and the shortest and longest of those gaps. "Only the
  periods I recorded", since a missed one makes a gap look longer. Left out
  when empty.
- The page is in the person's voice and has no colours or judging words. Every
  piece of text is escaped, and it is sent with `Cache-Control: no-store` and a
  Content-Security-Policy that allows no scripts. Standard library only.
- Building it recounts insights, so the route commits.
- Questions live at `/doctor-questions`: list, add, edit, mark as asked, delete.
  Making one from an insight whose question is still open returns that one
  instead of a second copy.
- The doctor page can make it "since my last visit": from the day of the
  last visit had, so what was logged after the appointment that day is in,
  up to today. It starts at most 366 days back, and says so when that's
  later than the visit. The page itself is unchanged and never shows notes.

## Trends

- `GET /trends` (`app/trends.py`) lists every date in a range, checked in or
  not, so the dashboard never fills gaps itself. The default is the last 30
  days; the range rules are the summary's, shared in `app/api/ranges.py`.
- Built on `Day`, with the same missing-data rules: only check-in days carry
  values, and a symptom is present, absent or unknown (None) exactly as in
  insights. Its worst severity comes from `worst_severity`, which the summary
  uses too, so "worst that day" is counted once. Free text has no key to line
  up across days, so it isn't charted.
- Every day also says whether it's inside a recorded period, check-in or
  not, since periods aren't part of check-ins, worked out by `period_days`
  as for insights. False only means none was recorded.
- Each medicine with a dose said on a check-in day in the range has a row,
  in the Medicines page's order: for each day, how many doses were said
  taken and how many not taken. Both 0 means not mentioned, never "not
  taken". There's no count of days taken, since that would read as a score.
- Every day lists the activities logged on it, as said, on check-in days
  only. An empty list means none was logged, not that there wasn't any.
  Nothing is totalled, for the same reason.
- Facts per day only: no averages, trend lines or predictions. It only reads,
  so the route doesn't commit.

## Periods

- A period is a start date and, once it ends, an end date. One with no end
  is still going and counts up to today. It's only a record: nothing
  predicts a period, says one is late, or says how regular they are.
- `/periods` (`app/api/periods.py`): list, add, edit, delete. Everyone can
  record them, since a condition can be undiagnosed; nothing asks who gets
  periods.
- Chat can say a period started or ended, only on the draft's own day
  (`Draft.period`). Anything about another day ("day 3", "started
  yesterday") goes in unclear, since working out its date would be a guess.
  Cramps stay a symptom and never imply a period.
- Confirming writes it (`app/chat/confirm.py`): a start begins a period
  still going, from chat and linked to its message; an end ends the one
  still going, which keeps where it came from. A start or end already
  recorded that day changes nothing. One that doesn't fit, or an end with
  none going, refuses the whole confirm, so nothing is saved.
- `check_fits` in `app/periods.py` refuses a period that starts or ends after
  today, or overlaps another, so only the latest can still be going. The
  page and chat both use it, and a refusal is a 422 with fixed text. Every
  change takes `lock` on the person's row first, so two at once can't both
  pass and then overlap.
- Read with `recorded_periods`, which the Periods page, the summary and trends
  share, so they can't count one differently: newest first, how many days it
  lasted (both ends counted), and the days since the start of the one
  recorded before it. Only recorded periods count, so a missed one makes
  that gap longer, and every place showing it says so.
- Patterns compares symptoms on days inside recorded periods with other
  days (see Insights). That's a count of what happened, never a prediction.

## Medicines

- A medicine or supplement is a name and a dose exactly as typed, an
  optional start day (people often don't remember it) and a stop day, empty
  while it's still taken. Neither is checked against a list of drugs or read
  as a number, so nothing can suggest a medicine or a dose. There are no
  reminders.
- `/medications` (`app/api/medications.py`): list, add, edit, delete. No day
  can be after today, and a stop can't come before a start. Stopping is an
  edit that gives it a stop day, so the history stays; deleting is for one
  added by mistake, and takes its logged doses with it.
- Read with `recorded_medications` in `app/medications.py`, which the
  Medicines page and the summary share: still taken first, by name, then
  stopped, most recently stopped first.
- Doses (`med_doses`, taken or not taken) come only through chat, drafted
  and confirmed like everything else, on the draft's own day. Each names one
  of the person's own medicines: a dose with none, or with someone else's,
  refuses the whole confirm, so nothing is saved. The words are neutral:
  "not taken", never "missed".

## Activity

- An activity is something the person did on purpose (a walk, yoga, the
  gym), in their own words, with minutes only when they said them, and
  when, as exactly as they said it. It's only a record: no goals, totals,
  streaks, steps or calories, and nothing says how much is enough.
- It comes only through chat (`Draft.activities`), drafted and confirmed
  like everything else, on the draft's own day, and is saved in `workouts`:
  the words as `type`, the minutes as `duration_min`. Chat never sets
  `intensity`, since "how hard" is a judgement.
- The safety rules read its words when a draft is confirmed, like all of a
  draft's free text.
- It's on the doctor summary (see there), and isn't in Patterns yet.

## Doctor visits

- A visit is a day, one already had or one booked up to a year ahead (366
  days, so a leap year fits), and optional notes exactly as typed. Nothing
  reads the notes and they're never on the summary, since the summary is
  handed to a doctor. Nothing reminds anyone of a visit.
- `/doctor-visits` (`app/api/doctor_visits.py`): list, add, edit, delete.
  Two on one day are fine.
- Read with `recorded_visits` in `app/doctor_visits.py`, split at the
  person's own today: still to come, soonest first, and had, most recent
  first. A visit today is still to come, so on the day of an appointment
  "since my last visit" runs from the one before.
- Questions aren't linked to a visit: "mark as asked" is enough for now.

## Settings

- What a person chose at setup (name, time zone, evening nudge, packs and
  tracked symptoms) is changed at `/settings` (`app/api/settings.py`): GET, and PUT,
  which replaces the whole set. Setup and settings check choices with the
  same `check_choices` (`app/users/choices.py`), so they can't accept
  different things.
- Tracking keeps its history: `change_tracking` in `app/tracking.py` starts
  and ends stretches in `user_symptoms`, and never moves one that has
  already covered a day. A symptom added starts today, or tomorrow if today
  already has a check-in, since that check-in never asked about it and
  mustn't count it as not there. One taken off stops from tomorrow, so an
  answer given today is kept. Changing either back before it takes effect
  undoes it.
- "Today" is worked out in the time zone being saved. Days already logged
  keep their dates; a new time zone only changes which day comes next.
- Taking off a pack deletes its row, since nothing reads a pack's history.
  The symptoms it ticked are separate choices.
- A change takes `lock` on the person's row first, so two saves at once
  can't both start the same symptom.

## Your data

- A person can download everything stored about them, and delete their
  account with everything in it (`app/api/account.py`). Anyone signed in
  can download it or ask to delete it, set up or not.
- `GET /account/export` (`app/users/export.py`) copies every table with a
  `user_id`, row by row and column by column as stored, minus the
  `user_id`. The tables are read from the schema, so a new one is in the
  copy without being added anywhere. Only the link and session secrets
  (`sign_in_tokens`, `auth_sessions`, `delete_tokens`) are left out
  (`LEFT_OUT`). Ids are
  kept so rows can be followed to each other, and the shared symptoms and
  packs the rows point at are added with their names. Lab numbers stay
  text, so every digit is kept. PDFs aren't in it: each downloads from
  Labs. It's sent as a file named `nudge-data.json`, no-store, nosniff.
- Deleting takes an emailed link, so a computer left signed in (a session
  lasts 30 days) isn't enough to delete someone's account.
  `POST /account/delete-link` needs `{"confirm": "delete my account"}`,
  exactly, and only emails a link (`app/users/delete_links.py`). The link
  opens the dashboard's delete page, whose button sends its token to
  `POST /account/delete`; a button, because email scanners open links.
  The link alone is enough, signed in or not, since whoever has the email
  could sign in with it anyway. It works like a sign-in link (hash only,
  15 minutes, once), but is kept in `delete_tokens`, so neither kind can
  stand in for the other. Each person gets 5 an hour of their own, so
  asking for them can't use up their sign-in links; past that the answer
  is 429 with fixed text, since only someone signed in can ask.
- `delete_account` (`app/users/accounts.py`) deletes the user row, and every
  table holding their data deletes with it on cascade, in one statement:
  there's no list of tables to forget one in. The lab PDFs are removed only
  after the commit, so a failed delete never leaves a report without its
  PDF; one that can't be removed is logged by its name. The browser is
  signed out, and the email is free to sign up with again.
- `tests/everything.py` gives a made-up person a row in every table with a
  `user_id`, and a test fails if one is missing, so the delete and export
  tests cover a new table as soon as it exists.
- It deletes what Nudge stores, and the page says so: what was already sent
  to Anthropic is kept, if at all, under Anthropic's terms.

## Labs

- A report is typed in by hand, or uploaded as a PDF and read into a draft.
  A typed-in report is saved as confirmed straight away, since the values are
  the person's own. An upload is checked by the person in the same form, and
  saved through the same `save_report`, so both get the same checks.
- `/lab-reports` (`app/api/lab_reports.py`): list, add, edit, delete. An edit
  replaces the whole report. Only confirmed reports are listed or edited, so
  an unchecked draft never reaches the dashboard or the summary. Deleting
  works on any report, a draft included, and removes its PDF once the report
  is gone.
- Uploads (`app/api/lab_uploads.py`): `POST /lab-reports/upload` takes the PDF
  as the whole request body (`application/pdf`, so no form library), up to
  10 MB, and only if it starts `%PDF-`. It's saved and committed before it's
  read, so the PDF is kept whatever happens next and no transaction stays open
  during the AI call. Reading gives a draft (`extracted`) or `failed`, to be
  typed in from the PDF; with no reader set up the answer is 503 and the PDF
  is kept (`uploaded`). `GET /lab-reports/drafts` lists what's waiting,
  `GET /lab-reports/{id}/file` serves a PDF (no-store, nosniff, a neutral
  name), and `POST /lab-reports/{id}/confirm` saves a checked one (409 if
  it's already saved).
- Each upload is a paid and slow AI call, so a person can upload 10 in 24
  hours; after that the answer is 429 and nothing is saved. The limit
  counts `lab_uploads`, one row per PDF sent to be read (who and when,
  nothing from the PDF), saved with the report before it's read. Nothing
  links it to the report, so deleting a report doesn't give its place
  back; it goes only with the account.
- The database keeps the states honest: a report holds a draft only while
  it's `extracted`, and one that isn't confirmed always has its PDF.
- PDFs are kept in `LAB_FILES_DIR` (`app/labs/files.py`), named by report id
  so the name says nothing about whose it is, readable only by the app, and
  out of git. Tests point it at their own empty folder.
- The reader (`read_report` in `app/labs/extract.py`, prompt and draft shape
  in `app/labs/prompt.py`) sends the whole PDF and one fixed sentence,
  nothing of ours about the person. It copies what's printed and never
  interprets: a value as printed, a flag like "H" left out, a range only as
  printed on the report (several ranges, by age or cycle phase, are left
  empty for the person), and the page each result is on. It's told never to
  copy the patient's name, IDs or doctor. A test key we don't have, or a
  range end that isn't a plain number, is emptied for the person to fill in.
- The model is a setting (`LAB_MODEL`), at high effort with a 3-minute
  timeout. As with the drafter, only a finished reply that passes the checks
  counts; anything else raises `ExtractionFailed`. Logs hold only the outcome,
  the model and token counts, never a value. Try it on a made-up PDF with
  `app.labs.try_extract`.
- A result is compared only with the range printed on its own report, never
  with reference values of ours, and only as below, within or above it
  (`app/labs/ranges.py`). That is worked out each time, never stored. Both
  ends count as within, since a stored range can't tell "< 5" from "<= 5".
- Only a plain number ("4.31", "-0.5") is compared. "<0.01", "Negative" or
  "1,200" is shown as typed and not compared: guessing what a symbol or a
  comma means is how a comparison goes wrong. The number is worked out by the
  server from the typed value, and range ends go in and out as text, so every
  printed digit is kept. Units are stored as typed and never converted.
- Each pack lists its markers in code (`MarkerDef`); tests that fit gut and
  more than one pack are core. They're not a table: `lab_results.marker_key`
  is plain text, so there's nothing to sync. The catalog lists them for the
  form. A released key never changes.
- Results keep their place on the report (`lab_results.line`), so a panel
  printed together stays together.
- Reports are read with `confirmed_reports` in `app/labs/reports.py`, which
  the Labs page and the summary share, so they can't show a result
  differently.
- Each test across reports (`GET /lab-reports/by-test`, `marker_histories`
  in `app/labs/history.py`) is built on `confirmed_reports` too: every
  catalog test on at least 2 reports (`MIN_REPORTS`), in the catalog's
  order, its results oldest first, each against its own report's range.
  Tests are lined up only by their catalog key, never by a printed name,
  since guessing two names are one test is how a history goes wrong; a test
  typed in without one stays on its report. Two results on one report are
  still one report. Nothing is averaged, charted or called better or worse,
  and it isn't on the summary, which already lists each report.

## Dashboard

- React + TypeScript, built with Vite, in `web/`. Plain CSS, no chart or data
  libraries: charts are drawn as SVG so every mark can be explained.
- Locally it runs on port 3000 (where sign-in links point) and Vite forwards
  `/api/...` to the API on 8001, so the browser sees one site: the session
  cookie works as is and the API needs no CORS.
- Types come from the API: `python -m app.export_openapi` writes
  `web/openapi.json`, `npm run types` turns it into `src/api/schema.d.ts`. Both
  are committed; a Python test and the web CI job fail if either is stale.
- All requests go through `web/src/api/client.ts` (`request()`, or `sendFile`
  for a PDF), and every failure is an `ApiError`. A person only ever reads fixed text from the
  dashboard's code (`errors.ts`), never a raw error.
- `SignedIn.tsx` is the one gate for pages that need a person: signed out goes
  to sign-in, not set up goes to setup (and only setup), set up goes anywhere
  else. Pages read the person with `useSignedIn()` and never redirect on
  their own; setup and settings hand the gate the updated person instead.
- Today (`/`) is the home page: the in-app chat. A sent message shows at once,
  with three dots on Nudge's side until the answer comes, which move only
  for people who haven't asked for less motion; screen readers hear
  "Reading your message…". Every send outcome has its own fixed text: at
  the daily limit the words stay in the box; when drafting isn't available
  the message is kept and the box cleared; after a failure that may or may
  not have saved it, the conversation is reloaded rather than guessed at.
  A line with the day starts each day's messages, the day they count for,
  so a 12:30am reply sits under the day before. Messages from one side on
  the same day, at most 5 minutes apart (`RUN_MINUTES`), are a run: only
  the first shows who and when, and screen readers still hear it for
  each. The box is one rounded bar with Send in it, growing with what's
  typed; Enter makes a new line, so a long message isn't sent halfway.
- A pending draft is a card in the conversation: what will be saved, the
  tracked symptoms that will count as not there, and what couldn't be placed.
  Each part is a row, its name and then what will be saved; the symptoms
  not mentioned and what couldn't be placed are set apart by a line, so
  they're read. Save, Edit or Discard. Edit can change anything, add what
  was missed and move the draft to another day, up to the person's own
  today; the API checks the edited draft again, safety rules included. A
  red-flagged draft is a
  card like any other, under the doctor reply, and one that turns out to be
  a red flag on Save is still saved, with the doctor reply. A period started or ended
  is shown and can be changed there too; when a draft with one can't be
  saved, the card points to the Periods page, since that's what it can't see.
  A dose shows as its medicine's name, taken or not taken. One not matched
  to the person's medicines shows in their words, and Save asks for Edit
  first; Edit chooses the medicine from their list, taken or not, and when.
  An activity shows in the person's words, with its minutes and when if
  said; Edit can change, add or remove one, minutes left empty when none
  was said.
- Patterns (`/patterns`) shows each insight's sentence word for word, so its
  counts and "not proof" are written in one place. Under it, two bars
  (`web/src/charts/PatternBars.tsx`) show its sides: the API's labels, each
  side's "30 of 49", and a bar of how many of that side's days had the
  symptom, on its own 0-to-all scale. Both are the one mark colour, both
  are drawn the same length so they share a scale, there's never a
  percentage, and screen readers skip them, since the sentence says it all.
  Counts that can't be drawn leave just the sentence. A pattern can be added to
  the doctor questions (201 added, 200 already there, told apart with
  `requestWithStatus`) or hidden for good, which asks first since nothing
  undoes it. The empty state names no thresholds, so it can't drift from the
  Python constants.
- For my doctor (`/doctor`) holds the visits, the questions and the summary.
  Visits are listed "Coming up" and "Had", notes as typed; one form records
  or edits, checked in the page's own words, and deleting asks first. The
  summary's "Since my last visit" takes the last visit from that list
  rather than asking again, so the two can't disagree. The summary
  is the printable page itself in a frame, so it is worded only in
  `app/summary/page.py`. `GET /summary` is asked for first, to check the range
  and give "Check-ins on X of Y days", and the frame loads only once that
  works, so the API's own error text is never shown. The range is checked in
  the page's own words, with the browser's checks off. A question change
  reloads the frame. Once loaded, the frame is made as tall as the page in
  it, so the summary has no scrollbar of its own.
- Trends (`/trends`) shows the last 30 or 90 days, charted in `web/src/charts/`.
  Every chart has the same columns and left gutter, so a day lines up down the
  page, and its dates underneath: the first day, then each Monday with room.
  A symptom bar's height is how bad it was at its worst (never shading,
  which reads as "worse"); a ring means the person said there was no bowel
  movement; blank means not known. Scores and sleep are joined by a straight
  line only between back-to-back days that both have one, so a missing day
  breaks it and nothing is drawn for a day that wasn't logged; `DayChart`
  draws it, so no chart can bridge a gap. Nothing is smoothed, averaged or
  carried forward. Pointing at a day shows a guide line and a card with
  what it was, in the words of the chart's "Show the days as a list", which
  `DayChart` draws too, so the two can't disagree. A mark has no tooltip of
  its own, since the browser's would show over the card. The scales are
  worded once, in `scales.ts`, ends included ("1 exhausted"). On a screen
  narrower than a chart, it's drawn as wide as it is rather than shrunk, so
  its words keep their size and the days get narrower.
- Labs (`/labs`) lists the reports newest first, each result in a plain table:
  value, the range on its report, and where it sits, in words, with
  "not compared" when there's nothing to compare. One form adds or edits a
  whole report: a listed test fills in its name, which can then be changed to
  what the report prints, or a test not in the list is typed. Problems are
  checked in the page's own words before sending, and a fully empty result
  row is skipped. After a save or a delete the lists are loaded again, so
  their order is always the API's. Deleting asks first. A value with its
  unit, a range and a day each stay on one line.
- Below the reports, "Each test over time" has a plain table for each test
  the API lines up: the day taken, the name on that report, then the same
  cells as a report's table (`ResultCells`), so a result can't read
  differently in the two places. It says each range is that report's own.
  With nothing to show, it isn't there.
- A PDF can be uploaded on Labs, with a line saying it's sent to Claude,
  Anthropic's AI, and checked by the person before anything is saved. The
  page refuses a file that isn't a PDF or is over 10 MB in its own words,
  shows "Reading your report…" while it's read, and gives each API answer
  its own fixed text. Whatever happens the lists are loaded again, since a
  failed upload may still be saved. Uploads wait under "To check", each
  saying what was read, with its PDF and Discard. Checking one opens the
  same form filled in from the draft, each result with its page, and says
  the draft may have mistakes.
- Periods (`/periods`) lists them newest first: "Started" a day, how many
  days or "Still going: N days so far", and the days after the one recorded
  before it. A period still going has "It ended today". One form adds or
  edits: the first day, and the last day left empty while it's still going,
  checked in the page's own words. An overlap the API refuses has its own
  text. Deleting asks first.
- Medicines (`/medicines`) lists "Taking now" and "Stopped" apart, each as
  typed, with its days as far as they're known ("Start day not recorded").
  One still taken has "I stopped it today". One form adds or edits, checked in
  the page's own words. Deleting asks first and says it's for mistakes.
- Trends has a Periods chart, a mark on each day inside a recorded period,
  shown only when the range has one, since not everyone gets periods. It
  has a chart for each medicine with a dose said in the range, too: a dot
  where taken, a ring where not taken, blank where not mentioned. An
  Activity chart, shown only when the range has one, has a dot on each day
  an activity was logged; pointing at it says what, in the person's words.
  There's no count of active days.
- Settings (`/settings`) uses the same fields as setup
  (`TrackingChoices.tsx`), filled in with what's tracked now, and says when
  a change starts counting. Both have the evening check-in: "Ask me how my
  day was each evening" and a time, which must be filled in, and say it's
  asked on Today, not sent to a phone yet. Saving shows what the API
  saved, and hands the gate the new name and time zone, so every page's
  today follows at once.
  Below it, Your data: "Download my data" is a plain link to the export,
  so the browser saves the file and no script holds the data. Deleting
  says what it deletes, what it can't reach and that it takes an emailed
  link, waits until "delete my account" is typed, then asks for the link
  and says to check email. The link opens `/delete-account`, outside the
  gate, which says the same and deletes only when its button is pressed,
  then replaces the page with sign-in, which says the account was deleted
  (only when it was). A used or expired link points to Settings for a new
  one.
- A failure that means the page is out of date (a question, pattern, lab
  report, period, medicine or visit that's gone, a draft or upload dealt
  with elsewhere) reloads it rather than showing an error.
- The same principles as the API: no colour that reads as good or bad,
  missing shown as missing, counts always shown, no streaks.
- One calm palette, where no colour carries meaning: a warm off-white page,
  white cards, near-black text and one deep teal accent. The accent marks
  only what can be used (buttons, links, focus, the page you're on), and
  the two sides of the chat are shaded only to tell them apart. Chart marks
  have one lighter teal of their own (`--mark`), the same for every mark
  whatever it shows. Nothing that says how a day, a symptom, a dose or a
  lab result was is ever shown by its colour, and there's no red, not even
  on Delete: asking first does that job. Every colour, size and space is a
  named variable at the top of `styles.css`, so the look changes in one
  place. The printable summary stays black on white, for paper.
- Every button is outlined, and the one that sends a form (or Save on a
  draft) is filled. The small actions on a saved thing (Edit, Delete, Mark
  as asked, Hide, "It ended today") are `plain`: words in the accent,
  underlined when pointed at, so a list isn't a wall of outlines and the
  button that starts something stands out. The "are you sure" step keeps
  its outlines. A problem is set apart by a line and its words, never a
  warning colour. The menu marks the page you're on with NavLink's
  `aria-current="page"`. On a phone it wraps onto rows of its own rather
  than scrolling sideways, so no page is hidden past the edge. Saved
  things sit on white cards of one kind, and the forms that change them
  on cards with a firmer edge.
- Tests render the real routes at an address inside StrictMode, against a
  fake API that records each call (`web/src/test/helpers.tsx`). They find
  things the way a person does: by role, label and text.

## Demo account

- `python -m app.demo.make` makes Kiara (made-up-demo@example.com), set up
  with the gut, PCOS and thyroid packs and 90 days of made-up history
  ending yesterday, so every page has something to show and today is free
  to check in during a demo. `--replace` deletes the account first,
  through the real account delete. Development only, and no AI call.
- Everything goes through the code a real person's data goes through, so
  the demo can't hold anything the app would refuse. Each check-in is a
  chat message with a hand-written draft (`app/demo/days.py`), sent
  through `save_inbound`, `draft_message` and `confirm_draft`, so the
  safety rules read every message, doses are matched by name and periods
  pass their overlap checks. Lab reports go through `save_report`, a
  question is made from a pattern as Patterns makes one, and medicines and
  visits are checked by the API's own input shapes (`app/demo/records.py`).
  A day the app refuses stops the whole demo (`DemoRefused`), naming only
  the day and why.
- It's the same every time (one random seed), with about 1 day in 6
  missing, half the messages in Hinglish, and three patterns built in:
  bloating more often with dairy and on stressful days, and fatigue more
  often during her periods (every day of one, read from the same
  `PERIOD_STARTS` her periods are recorded from). Others turn up by
  chance, as they would for a real person, and every one still says it's
  a possible pattern, not proof.
- Messages are stamped with the evening they're about, since the
  conversation is in time order and the database would stamp them all
  with now.

## Working rules

- Plan first: agree on the approach before writing code for a feature.
- One step at a time, one feature per branch of work, each with its own plan.
- Every file should be easy to explain out loud: what it does, why it's built that
  way and how it connects to the rest. If it can't be explained, it isn't merged.
- Ask before adding any dependency. If something is unclear, ask, don't guess.
- Small commits with clear messages, one idea each.
- Do not copy code from the old Thyma repo without an explicit OK.

## Data model

Postgres. Three kinds of data: once per day, at a moment, and lasts a while.

| Group | Tables |
|---|---|
| People + setup | users, packs*, user_packs, symptoms*, user_symptoms |
| Once per day | daily_logs |
| At a moment | symptom_entries, meals, bowel_entries, workouts (activity), med_doses |
| Lasts a while | medications, periods, lab_reports, lab_results, lab_uploads |
| Chat + output | messages, insights, doctor_questions, doctor_visits |
| Sign-in | sign_in_tokens, auth_sessions, link_requests, delete_tokens |

\* Global tables, shared by everyone. Every other table except `users` has a
`user_id`, and every query on those tables filters by it. The one
exception is `link_requests`, which belongs to no one on purpose (see Code
conventions); `tests/test_schema.py` names it.

Rules that are easy to get wrong:

- **Nothing is stored before consent.** A new account has no `consent_at` until
  onboarding, and until then no health data can be saved or shown.
- **Drafts stay out of the real tables.** An unconfirmed reply lives only in
  `messages.parsed` (jsonb). Entries are written after the user confirms
  (`app/chat/confirm.py`, the only place chat writes to them). A draft belongs
  to one day, which the user can change before confirming. A lab report's
  draft lives only in `lab_reports.parsed` until it's confirmed; only then
  are `lab_results` written.
- **Any confirmed draft is a check-in,** even an empty "all fine today". It is
  merged into the day: values it gives replace the old ones, values it leaves
  out are kept, and notes are added to the end.
- **"No bowel movement" is a real answer.** `daily_logs.no_bowel_movement` is
  true only when the user said so. False with no bowel entries means we don't
  know. It can't be true on a day with bowel entries; code keeps that true.
- **Times can be fuzzy.** Moment entries store only what was said: `log_date`
  always, then `part_of_day` ("after lunch" is afternoon) or an exact
  `occurred_at`, never both. Never invent a clock time.
- **Missing is not the same as fine.** Insights only count days with a confirmed
  check-in. A day with only watch data is not a check-in. A check-in with no
  meals logged says nothing about what was eaten.
- **A symptom's absence only counts on days it was tracked.** On a checked-in
  day, not mentioning a tracked symptom means "not present". Before or after
  tracking (`user_symptoms`), its absence means nothing and the day is left out.
- **Late replies count for the day we asked about,** not the day they arrived. A
  12:30am reply belongs to the previous day. An in-app message isn't tied to
  the nudge it may answer, so one sent before 4am local time counts for the
  day before (`check_in_day` in `app/dates.py`), and the nudge is only sent
  until then.
- **Severity is 1-3** (mild, moderate, severe). Energy, mood and stress are 1-5.
- **Symptoms come from the catalog,** with free text for anything else. A symptom
  with no pack is core.
- **Meal tags are neutral labels** (`MealTag` in `app/packs/gut.py`): what was in
  a meal, never whether it was good. A released tag's value never changes.
- **Lab ranges come from the report itself,** never from our own reference values.

## Repo layout

```
app/
  auth.py     sign-in link tokens and sessions (hashing, expiry, revoking)
  sign_in_limit.py how many sign-in links one network may ask for
  email.py    sending emails (sign-in and delete links); EMAIL_BACKEND decides how
  dates.py    the user's local day (never use UTC's date for a "day")
  nudge.py    the evening nudge: who's due, and asking them
  doctor_visits.py reading doctor visits, split into still to come and had
  medications.py reading medicines, and which were taken during a range
  periods.py  reading recorded periods, and the rules a new one must fit
  tracking.py which symptoms each user tracks, on which days
  trends.py   day-by-day facts for the trends charts
  users/      accounts, the choices setup and settings share, onboarding,
              settings, links that delete an account, deleting unfinished
              sign-ups, and the local create-user command
  demo/       the made-up demo account: her days, her records, making it
  models/     tables, one file per group
  api/        routes, plus deps.py (database session, current user)
  channels/   one adapter per channel, all feeding the same chat brain
  claude.py   the Claude client both drafters share
  chat/       receiving (inbox), the drafter (prompt, parse), draft shape, confirm, replies
  safety/     red flag rules
  packs/      gut, pcos, thyroid: their symptoms and lab markers
  labs/       below/within/above, reading confirmed reports, each test across
              them, reading PDFs, keeping them
  insights/   check-in days as facts, one file per insight, recounting
  summary/    the doctor summary: sections, putting them together, the printable page
migrations/   Alembic
web/          the dashboard (React + TypeScript); its API types in src/api/
tests/
```

Create a folder when its first real file arrives, not before.

## Code conventions

- FastAPI, SQLAlchemy 2 (sync, typed `Mapped[...]` models), Alembic, pytest.
- UUID primary keys. Timestamps are timezone-aware and stored in UTC; a user's "day"
  is worked out in their own timezone.
- Every schema change is an Alembic migration. Never edit a migration that is on main.
  Read every generated migration: autogenerate misses CHECK constraints added to an
  existing table, so add those by hand (and `alembic check` won't catch them either).
- Every endpoint that touches user data has a test proving user A can't see user B's.
  Another user's data is answered with 404, never 403, so its existence isn't revealed.
- Sign-in is by emailed link. Routes get the user from `app/api/deps.py`, which
  reads the session cookie. Tokens are stored only as
  SHA-256 hashes; links last 15 minutes and work once, sessions last 30 days.
- Links are limited twice. Each email gets 5 an hour (`app/auth.py`): past
  that nothing is sent, with the same answer. Each network gets 20 sign-in
  and sign-up requests an hour (`app/sign_in_limit.py`), checked before the
  email is looked at, so every request counts whether or not the email has
  an account; past that the answer is 429 with fixed text, and the sign-in
  and sign-up pages say "Too many sign-in requests from this network.
  Please try again in an hour." A network is an IPv4 address, or an IPv6
  /64. It's generous because many phones can share one address. A refused
  request isn't counted, so waiting is enough.
- A network is stored only as an HMAC with `NETWORK_KEY`, never as the
  address: a plain hash of every IPv4 address takes minutes to match. The
  app won't start outside development without the key. Rows go after an
  hour, in `link_requests`, which has no `user_id`, since linking a request
  to an account would say which emails have one.
- Sign-up creates a bare account and sends a link; consent is recorded at onboarding,
  after the link proves the person owns the email. Data routes use `CurrentUser`,
  which also requires consent (403 until then). Only routes that must work before
  setup (`/auth/me`, `/onboarding`) use `SignedInUser`.
- An account that hasn't finished setup 7 days after it was made is deleted
  (`python -m app.users.cleanup`, `app/users/cleanup.py`, run daily by a
  scheduler), since anyone can type someone else's email into sign-up and
  that address was never given to Nudge. It holds no health data, and the
  person can sign up again. It uses `delete_account`, so its links and
  sessions go with it. Each row is locked while it's deleted, and one being
  set up at that moment is skipped until the next run. Logs say how many,
  never which emails.
- Anything meant only for a developer's machine (printing sign-in links, the
  create-user, demo and try-the-drafter commands) refuses to run unless
  `ENVIRONMENT=development`, which is never the default.
- Helpers that receive a session never commit; the caller (usually a route) does.
- A jsonb column that can be empty uses `JSONB(none_as_null=True)`, or Python's
  `None` is stored as the JSON value `null` and CHECKs see a value.
- Tests run against `nudge_test`, rebuilt from the migrations on every run, inside a
  transaction that is rolled back. They never touch the dev database.
- Clear names and short functions over clever code. Comments say why, not what.
- Secrets live in `.env`, never in git. `.env.example` lists the names only.
- Never log message bodies or lab values.
- Tests use made-up messages, never real people's replies or lab reports.

## Commands

```
docker compose up -d                              # start Postgres (port 5433)
alembic upgrade head                              # apply migrations
python -m app.packs.sync                          # copy pack definitions into the database
alembic revision --autogenerate -m "message"      # new migration, then read it
python -m app.users.create --email EMAIL          # local user to sign in with
python -m app.demo.make [--replace]               # made-up demo account with 90 days of history
python -m app.nudge [--every 300]                 # ask everyone due how their day was
python -m app.users.cleanup                       # delete sign-ups not finished in 7 days
python -m app.chat.try_draft "TEXT"               # draft a made-up reply (real, billed call)
python -m app.labs.try_extract FILE.pdf           # read a made-up lab PDF (real, billed call)
uvicorn app.main:app --reload --port 8001         # run the API (docs at /docs)
pytest                                            # run the tests (needs Postgres running)
python -m app.export_openapi                      # after an API change: refresh web/openapi.json

cd web
npm install                                       # once
npm run dev                                       # the dashboard at localhost:3000 (API on 8001)
npm test                                          # its tests
npm run types                                     # regenerate src/api/schema.d.ts from openapi.json
```

## Before launch

Known gaps, deliberately left until there is somewhere real to launch:

- A real privacy policy (health data has legal requirements in India and the US),
  and a `consent_version` column recording which text each person agreed to.
  It must say that message text, and the whole of every uploaded lab report
  PDF, is sent to an AI provider (Anthropic) to be drafted. Check the data
  retention terms of the API account first, including whether zero data
  retention is needed, before any real person's message or report is sent.
- Lab report PDFs encrypted at rest, and backed up, wherever they're kept.
  For now they're plain files readable only by the app.
- An API key for the server. The `ant auth login` sign-in is for developer machines.
- A real email provider (new dependency), sending from a background job so
  response times don't hint at which emails have accounts.
- The real address behind the host's proxy. The sign-in limit reads the
  address the request came from, so behind a proxy everyone would share
  one limit: run uvicorn with `--forwarded-allow-ips` set to the proxy, and
  set `NETWORK_KEY`.
