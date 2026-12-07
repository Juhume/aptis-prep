# Rubrics (not included)

The grader (`server/grader.py`) reads two files from this folder and pastes them, as they are, at the top of
every grading prompt:

| File | Used for |
|------|----------|
| `writing.md` | Writing, parts 1-4, and the Writing calibration runs |
| `speaking.md` | Speaking, parts 1-4, and the Speaking calibration runs |

In the private version they hold the **official Aptis task-specific rating scales**, copied from the
*Aptis General Technical Manual v2.2, Appendix H* (the same descriptors appear in the *Aptis ESOL General Guide
for Teachers* and the official practice answer keys). That text belongs to the British Council, so it is not
redistributed here. If a file is missing, the grader stops with a clear error instead of grading without a scale.

## Format the grader expects

Plain Markdown. Nothing is parsed: the model reads it. The private files follow this layout:

```markdown
Source: <document, edition, appendix>. Bands 3-4 = target level of the task, 1-2 = below target, 5 = above target.
Task 4 is rated 0-6 (5 = C1, 6 = C2).

General principles:
- <how each task is scored, number of raters, control items…>

Gating rules from the specs (useful for an AI grader):
- <minimum content needed to reach band 3, per task>

### Writing Task 1 (A1). Areas: <assessment criteria>
- **3 (above A1)**: <descriptor>
- **2 (A1.2)**: <descriptor>
- …

### Writing Task 4 (B2). Areas: <assessment criteria>
- **6 (C2)**: …
- **5 (C1)**: …
- …

## Extra guidance for this grader
- <exam-specific notes, see below>
```

One detail worth knowing: some task specifications in the manual (Appendices E and F) still describe Task 4 as a
"6-point scale from 0-5". Appendix H, the 2025 guide and the answer keys all use **0-6 (C1 = 5, C2 = 6)**, and that
is what the grader and `www/data/scoring.json` assume.

## Extra guidance (own notes, appended to the official scales)

**Writing**
- Word limits: Part 2 20-30, Part 3 30-40 per answer, Part 4 informal about 50 (the real instruction: "Write about 50 words"), formal 120-150 (an on-screen counter exists in the real test).
  Going well over the limit is not rewarded and usually adds errors; going far under means the task is underdeveloped.
- Part 1: spelling, capitalisation and grammar are NOT considered; only intelligibility/communication.
- Part 4: the two emails must show two clearly different registers (informal to a friend vs formal to an unknown person).
  Both must react to the change/problem in the message: feelings + what the club should do / suggestions.
- Typical B2 vs B1 differentiators to comment on: complex structures used accurately (conditionals, passives, relative
  clauses, modals of speculation), range of cohesive devices (however, whereas, therefore, as a result...), precise
  vocabulary and collocations, register consistency (no contractions/slang in the formal one; opening and closing formulas).

**Speaking**
- Times: Part 1 30 s per question; Parts 2 and 3 45 s per question; Part 4 1 min preparation + 2 min for all three
  questions together. In Part 4 a B2 answer should generally use the full two minutes; in Parts 1-3 using most of
  the time is expected at B1/B2.
- Part 2: Q1 describe the photo, Q2 relate it to own experience, Q3 general opinion with reasons.
- Part 3: Q1 describe both photos, Q2 compare/contrast, Q3 opinion, preference or speculation (speculation needs
  correct modal/conditional structures to score high).
- Part 4: describing the photo is a common error and is NOT rewarded; the questions are abstract (personal experience,
  feelings/opinion, wider societal view) and the answer should be well structured and cover all three.
