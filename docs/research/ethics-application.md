# Ethics application: HeatShield interviews, usability tests and pilot

**Status: DRAFT for the guide and Bhagya to complete.** Version 0.1, 1 December 2026.

If the institute ethics committee has its own form, copy these answers into it;
the headings below follow the usual sections of such forms and the ICMR
*National Ethical Guidelines for Biomedical and Health Research Involving Human
Participants* (2017). Text in [square brackets] must be filled in by Bhagya or
the guide. Nothing here has been submitted (roadmap H11).

## 1. Title

HeatShield: a heat-risk alert service for outdoor workers in Mumbai, with
interviews, usability testing and a small pilot.

## 2. Investigators

| Role | Name | Department | Contact |
|---|---|---|---|
| Student investigator | [Bhagya Shah] | [Department, Institute] | [institute email, phone] |
| Guide (principal investigator) | [Name] | [Department] | [contact] |
| Medical reviewer of safety text | [Name, qualification] | [Hospital or department] | [contact] |

## 3. Background and aims

Heat illness at work is preventable. Outdoor workers in Mumbai (construction,
delivery, street vending, security, sanitation) work through hot, humid days
with little specific warning. HeatShield turns free weather forecasts into a
work-specific heat-risk level (WBGT, using NIOSH limits) and sends a morning
message with work and rest times on Telegram, WhatsApp or a website.

Aims:
1. Understand how outdoor workers and supervisors cope with heat today, and
   whether and how they would use such a message (interviews).
2. Test whether people can use the app and understand the messages
   (usability tests).
3. In a small pilot, measure whether messages arrive on time, are understood,
   and lead to any change on hot days (pilot).

This is a student engineering project. It is **not** a clinical trial: no
treatment is given, no body measurements are taken, and no health records of
participants are collected.

## 4. Study design and activities

| Activity | Who | How many | What happens | Time per person |
|---|---|---|---|---|
| A. Interviews | Outdoor workers and supervisors, 18 years or older | About 10 workers and 2 or 3 supervisors | A conversation at or near the workplace, using `docs/research/interview-guide.md`; audio recorded only if the person agrees | 20 to 30 minutes |
| B. Usability test | Students, staff and workers, 18 or older | At least 8 | Do set tasks on the app; fill a 10-question form (System Usability Scale) | About 20 minutes |
| C. Pilot | Outdoor workers, 18 or older, with a phone | 15 to 30 | Receive HeatShield messages for [6 to 8] weeks from [March 2027]; answer two one-tap questions after the 3rd and 10th message; a 10-question survey at the end | A few seconds a day; 10 minutes at the end |

Places: [campus (security, gardening, canteen and construction staff), named
construction site(s), market(s), delivery hubs: fill in], all in Mumbai.

## 5. Participants

- **Include:** 18 years or older; works outdoors at least part of the day (A, C);
  able to give consent in English, Hindi or Marathi; has a phone that can
  receive Telegram or WhatsApp messages, or a browser (C).
- **Exclude:** under 18; unable to give consent; anyone who says they feel
  pressured to take part.
- **Vulnerability:** many participants are daily-wage or informal workers, some
  with limited reading. Supervisors or employers may be present. See section 8.

## 6. Recruitment

- Approached in person by Bhagya, at a time that does not take them away from
  paid work (for example a lunch break), or through a partner organisation
  (roadmap H10) that already works with them.
- If an employer or supervisor helps with access, the worker is asked **away
  from the supervisor** whether they want to take part, and is told the
  employer will not be told who said yes or no.
- No one is paid to sign up to the pilot. [Interview thank-you: decide, for
  example tea and a snack, or a small amount for the time, and state it here.]

## 7. Consent

- The information sheet (`docs/research/consent-information-sheet.md`) is given
  in English, Hindi or Marathi, and **read aloud** to anyone who prefers it.
- Written consent by signature or thumbprint. If a person cannot read, an
  impartial witness who can read signs that the sheet was read to them and
  they agreed.
- Separate tick boxes for: taking part, audio recording (interviews only), and
  use of anonymous quotes.
- Pilot users also see a consent step in the app before sign-up (it already
  states what is stored and that it can all be deleted).
- Participants can stop at any time, without giving a reason and without any
  effect on their work. Pilot users can pause alerts or delete everything in
  the app, and (once the Telegram bot is built) with a chat command.

## 8. Risks and how they are reduced

| Risk | How it is reduced |
|---|---|
| **A message is wrong**, and someone works harder in heat than is safe, or stops work when they did not need to | Limits follow NIOSH 2016; the calculation is tested against independent reference code; work time is always rounded **down**; every message says it is guidance, not medical advice, with 108 and 112; all first-aid and "stop work" wording is reviewed and signed by a doctor before the pilot (`docs/research/doctor-review-pack.md`); stale forecasts are marked as such |
| **Lost income** if a worker rests or stops because of a message | Messages offer safer hours and lighter tasks, not only "stop"; participants are told the message is advice and the decision is theirs |
| **Pressure from employers** to take part, or to ignore messages | Consent asked away from supervisors; no employer sees who takes part or any individual data |
| **Privacy** | See section 9: no exact location, no names in research files, phone numbers only where WhatsApp needs one |
| **Time taken from work** | Interviews at breaks, kept under 30 minutes |
| **Heat exposure during interviews** | Held in shade, water offered; the interviewer stops if anyone shows signs of heat illness and follows the first-aid steps |
| **Distress** when talking about past heat illness or a colleague's death | Questions are optional; the person can skip or stop; [contact for support, if the institute has one] |

## 9. Data collected, storage and retention

| Data | Activity | Where kept | Who sees it | Kept until |
|---|---|---|---|---|
| Interview audio | A, if agreed | Encrypted laptop of the student investigator; never uploaded to a cloud service | Student, guide | Deleted after transcription, at most [30] days after the interview |
| Transcripts (Hindi/Marathi and English) | A | Same laptop; names, places of work and other identifying details removed when transcribed | Student, guide | [31 July 2027] |
| Usability scores and notes | B | Project repository, without names | Project team | End of project |
| App account: area to about 1 km (never the exact location), type of work, working hours, "new to the heat" date, alert settings | C | HeatShield server | Student (as administrator) | Until the user deletes it, or [31 July 2027], whichever is first |
| Telegram chat number or WhatsApp phone number | C, if the person connects that channel | HeatShield server | Student (as administrator) | Same as above |
| Messages sent and delivery status | C | HeatShield server | Student | Same as above |
| Feedback answers and end survey | C | HeatShield server, linked to the account only by an internal number | Student, guide | Same as above; only totals appear in reports |
| Consent forms (paper) | All | Locked [cabinet or room] at the institute | Student, guide | [As the committee requires] |

- Speech is transcribed **on the investigator's laptop** with open-source
  software (Whisper), so recordings are not sent to any outside company.
- Reports, the thesis and any paper contain only totals and anonymous quotes.
- Tokens, phone numbers and locations are never written to server logs.
- A participant can ask for all of their data to be deleted at any time; in
  the app this is the "Delete my data" button on the Alerts page.
- The project follows the Digital Personal Data Protection Act, 2023: data is
  collected for a stated purpose, with consent, kept only as long as needed,
  and deleted on request. [Guide to confirm whether the institute has its own
  data protection officer or policy.]

## 10. Benefits

- Participants get free heat-risk messages and first-aid guidance during the
  pilot, and can keep using the service afterwards if it stays online.
- The findings may help make heat warnings more useful for outdoor workers.

## 11. Safety monitoring during the pilot

- If any participant reports heat illness during the pilot, Bhagya records it
  (date, what happened, whether a message was received that day) without names,
  and tells the guide within 24 hours.
- The pilot is paused if a message is found to have given less safe advice than
  intended (for example a wrong level), until the cause is fixed and checked.
- [Guide to confirm the committee's reporting rules for adverse events.]

## 12. Results and sharing

- A summary of the findings is shared back with participants and partner
  organisations in plain language, in their language.
- The pre-registered evaluation plan (`docs/research/evaluation-plan.md`) is
  public on OSF before the pilot starts; all targets are reported, including
  ones that were missed.

## 13. Funding and conflicts of interest

No funding. No commercial interest. All services used are free tiers.

## 14. Attachments

1. Information sheet and consent form, English, Hindi, Marathi
   (`consent-information-sheet.md`)
2. Interview guide (`interview-guide.md`)
3. Doctor review pack and signed review (`doctor-review-pack.md`,
   `safety-review.md` once signed)
4. Evaluation plan (`evaluation-plan.md`)
5. [Letter of support from the partner organisation, if any (H10)]
6. [Guide's signature page, as the committee requires]
