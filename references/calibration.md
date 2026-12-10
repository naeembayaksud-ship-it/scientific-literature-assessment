# Blind calibration of this skill

## Method (repeatable)
1. Pick experimental papers not yet assessed. Extract main-text with PyMuPDF (`fitz`), normalise whitespace, keep `[page N]` markers.
2. Seed 1-3 errors per paper by exact string replacement (script asserts each target occurs; answer key written to a folder the assessor never reads, never inside this skill folder, which assessors are allowed to read). Mix types: arithmetic, units, equation form, chemistry/stoichiometry, physical reasoning, text-vs-text contradiction, overstatement.
3. One fresh agent per paper (no shared context), told only: read SKILL.md, assess the file offline, write issues JSON. It is NOT told errors were seeded. No web access, so it cannot fetch the original.
4. After all reports are frozen, the evaluator maps issues to the key (`matches.csv`), checks corrections against the unaltered original, and adjudicates a sample of extra findings against the unaltered original text.
5. `calibration_score.py ground_truth.csv matches.csv`; `quote_check.py` per paper; `validate.py --compact` per summary.

## Round 1 (2026-12-10, skill v2 before fixes; 10 vitrimer papers, 19 seeded errors)
Papers: Engelen 2024, Reisinger 2021, Nabipour 2023, Mondal 2024, Ma 2023, Cuminet 2022, Edera 2024, Debsharma 2025, Van Lijsebetten 2024, Van Lijsebetten 2022.
Seed types: 9 internal contradiction, 5 calculation, 2 chemistry, 2 physical reasoning, 1 overstatement.

| Metric | Result |
|---|---|
| Seeded errors detected | 19/19 (100%), no duplicates |
| Located to page + sentence | 19/19 |
| Proposed correction restores the original | 13/19 (6 were vague "check/re-read" or a wrong guess) |
| Extra findings adjudicated against the unaltered original | 10: 9 genuine errors in the published papers (e.g. 10x mole error, 160 vs 150 C claim, E' 0.9 vs 0.5 MPa, extra factor in a spectrum equation), 1 unresolved, 0 false positives; 100 not adjudicated (mostly evidence-strength critiques) |
| Quotes verbatim | 127/129 after encoding repair; 9 records mojibake-damaged |
| COMPACT length | 90-154 words before the fix; 76 words on the first run after the fix |

Fixes made from round 1: hard length gate in validate.py (>100 words = error) + writing rules (SKILL step 10); specific-correction rule and UTF-8 rule (SKILL step 8); `quote_check.py` gate.

## Round 2 (2026-12-10, skill after round-1 fixes; 3 new papers, 6 seeds without text-contradiction cues)
Papers: Korotkov 2024, Impact of cross-linking on TTS of creep rupture (Soft Matter 2025), Gravgaard 2024. Seed types: Arrhenius axis (physics), swapped Tv (needs reading the mechanism), epoxy:amine stoichiometry (chemistry), inverted crosslink-density equation, impossible concentration unit, yield violating a stated bound.
| Metric | Result |
|---|---|
| Seeded errors detected | 6/6 (100%) |
| Located to page + sentence | 6/6 |
| Proposed correction restores the original | 6/6 (each derived from the paper's own evidence, e.g. Table 2 value, functionality count, magnitude check of Table 1 nu) |
| Extra findings | 28: 1 adjudicated true (reversed 1460/1380 cm-1 band assignment in the published original), 0 false positives found, 27 not adjudicated |
| Quotes verbatim / mojibake | 34/34, none |
| COMPACT length | 62, 67, 76 words (all pass the gate; two above the 65-word target) |

Combined rounds 1+2: 25/25 seeded errors detected and located across 13 papers; corrections 13/19 before the fix, 6/6 after.

Incident in round 2: the round-2 answer key and this file were briefly (~2 min) inside `references/` while the agents ran. Transcript search of all three agents found no read of either file, so results stand. Rule: keep keys and this file outside the skill folder while a calibration runs.

## Limits (state these whenever quoting the numbers)
- Seeded errors are cleaner than real ones; real subtle errors (wrong model assumption, bad fit, figure-only errors) are harder.
- Text-only, offline: figure/SI errors, integrity checks and priority searches were not exercised.
- One evaluator (the AI that seeded the errors) adjudicated corrections and extra findings; a human check of `matches.csv` is the next step.
- Still required by the protocol: Florian's real known-error paper, run blind in a fresh session.
