# Scientific Literature Assessment Skill (Protocol v1.3)

Cross-platform agent skill and Python standard-library toolchain for critically assessing scientific papers before citing them — quality, quantitative/equation errors, novelty & priority, retraction/correction status, and citation fitness — built on **Florian J. Stadler's Scientific Literature Assessment Protocol v1.3**.

Works natively across:
- **Claude Code** (`~/.claude/skills/scientific-literature-assessment/`)
- **Antigravity** (`~/.gemini/antigravity/skills/scientific-literature-assessment/`)
- **ChatGPT** (Custom GPT / Projects via `chatgpt/SYSTEM_INSTRUCTIONS.md` + Code Interpreter, or **Codex CLI** at `~/.codex/skills/scientific-literature-assessment/`)
- **Hermes / Universal Agent Skills** (`~/.agents/skills/scientific-literature-assessment/`)

---

## Key Features

- **Full visual + quantitative assessment by default:** Renders and visually inspects every PDF page and figure (never text-only), audits every cited reference inside the paper (`reference_audit.py`), runs novelty/priority search (`priority_candidates.py`), validates all quotes and schemas (`quote_check.py`, `validate.py`), and always outputs a scannable `assessment_report.html` + `assessment_report.pdf` alongside the 4-line COMPACT chat verdict.
- **Strict 4-line COMPACT output gate** (`Quality`, `Citation`, `Novelty`, `Recommendation`; target 35–65 words, hard cap 100 words), with full 7-part Detailed Mode + 12-category Scientific Depth Summary on explicit request.
- **Pure evaluation & pure action:** No journal IF/citation-count prestige proxies; no person names in verdicts or `human_task` (state only what to verify or do); AI can never self-certify `human_status = verified`.
- **Tested Python 3.11+ stdlib toolchain (`scripts/`, zero API keys required):**
  - `integrity_check.py` — Crossref `updated-by` (includes Retraction Watch) + OpenAlex `is_retracted` (single DOI or 50-DOI batches).
  - `reference_audit.py` — Audits every reference cited *inside* a paper for retractions, expressions of concern, corrections, missing DOIs, preprints, and unindexed/questionable venues (auto-rendered into `assessment_report.html` + `.pdf`).
  - `corpus_pipeline.py` — Mode 2 deduplication (RIS/BibTeX), local PDF matching, resumable integrity cache.
  - `categorize_collection.py` — Systematic paper-collection audit & two-level categorization (`Broad Topic` -> `Subsection`) with SHA-256 duplicate detection, cryptic-filename normalization, OpenAlex enrichment, Crossref/OpenAlex integrity checks, interactive HTML report, editable CSV manifest, and reversible `--apply copy|move|rename` + `--undo`.
  - `fetch_to_sections.py` — Downloads legally accessible PDFs (OpenAlex OA, Elsevier/Wiley APIs, Springer, Crossref PDF links) directly into `<dest>/<Broad_Topic>/<Subsection>/` folders using the same taxonomy JSON, and generates `missing_by_section.html` for any remaining manual downloads.
  - `relevance_screen.py` — Transparent term-profile screening (`include`/`maybe`/`exclude`) with holdout recall reporting.
  - `priority_candidates.py` — Mode 3 earlier-candidate retrieval from paper references + OpenAlex up to publication date.
  - `cite_audit.py` — Mode 4 manuscript claim-to-reference audit (`.docx` APA a/b + author-count disambiguation).
  - `quote_check.py` — Verifies every issue quote appears verbatim in the paper (typographic punctuation normalized, flags UTF-8/cp1252 mojibake).
  - `validate.py` — Fail-closed validator for `--compact` 4-line outputs and all 8 protocol CSV tables.
  - `render_report.py` — Renders all 8 protocol CSVs into a self-contained `assessment_report.html` (and optional `--pdf` via headless Edge/Chrome/Chromium).
  - `sheet_rows.py` / `sheet_sync.py` — Export/import team human-verification columns with audit logging.
  - `calibration_score.py` — Blind-calibration scorer (`ground_truth.csv` vs `matches.csv`).

---

## Installation by Platform

### 1. Claude Code
```bash
git clone https://github.com/naeembayaksud-ship-it/scientific-literature-assessment.git ~/.claude/skills/scientific-literature-assessment
```

### 2. Antigravity
```bash
git clone https://github.com/naeembayaksud-ship-it/scientific-literature-assessment.git ~/.gemini/antigravity/skills/scientific-literature-assessment
```

### 3. ChatGPT (Custom GPT or ChatGPT Projects)
1. Open **ChatGPT → Explore GPTs → Create** (or create a **Project**).
2. Paste [`chatgpt/SYSTEM_INSTRUCTIONS.md`](chatgpt/SYSTEM_INSTRUCTIONS.md) into **Instructions**.
3. Enable **Code Interpreter & Data Analysis** (and **Web Search** if you want live retraction/priority checks).
4. Upload `SKILL.md` and `scripts/*.py` under **Knowledge**.

### 4. OpenAI Codex CLI / Universal Agent Skills
```bash
git clone https://github.com/naeembayaksud-ship-it/scientific-literature-assessment.git ~/.codex/skills/scientific-literature-assessment
```

---

## Running Unit Tests

```bash
# macOS / Linux
python3 scripts/test_validate.py
python3 scripts/test_sheet_sync.py
python3 scripts/test_categorize_collection.py

# Windows
py -3.11 -I scripts/test_validate.py
py -3.11 -I scripts/test_sheet_sync.py
py -3.11 -I scripts/test_categorize_collection.py
```

---

## Blind Calibration Summary

See [`references/calibration.md`](references/calibration.md) for full methodology, seed design, and limitations.

| Round | Papers | Seeded Errors Detected | Exact Location | Exact Correction | Verbatim Quotes |
|---|---|---|---|---|---|
| Round 1 (before fixes) | 10 vitrimer papers | 19/19 (100%) | 19/19 | 13/19 | 127/129 (9 mojibake) |
| Round 2 (after fixes) | 3 vitrimer papers | 6/6 (100%) | 6/6 | 6/6 | 34/34 (0 mojibake) |
| Barnett 2024 blind test | 1 composite paper | 3/3 (100%) + 8 real issues | 3/3 | 3/3 | 11/11 (0 mojibake) |

*Note: All blind rounds above were offline text-only tests; visual/figure-only and SI-only error calibration remain open milestones.*

## License

MIT — see [`LICENSE`](LICENSE). Protocol v1.3 text authored by Florian J. Stadler (`references/florian_protocol_v1.3_original.md`).
