# Scientific Literature Assessment

<p align="center">
  <strong>Systematic paper evaluation, corpus triage, two-level topic organization, and manuscript citation auditing.</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/Dependencies-Stdlib%20Only-16A34A" alt="Stdlib Only">
  <img src="https://img.shields.io/badge/API%20Keys-None%20Required-0F172A" alt="No API Keys Required">
  <img src="https://img.shields.io/badge/Protocol-Stadler%20v1.3-1D4ED8" alt="Protocol v1.3">
  <img src="https://img.shields.io/badge/Platforms-Claude%20%7C%20Antigravity%20%7C%20ChatGPT%20%7C%20Codex-6D28D9" alt="Cross-Platform">
</p>

A cross-platform AI agent skill and tested Python 3.11+ standard-library toolchain built on **Florian J. Stadler's Scientific Literature Assessment Protocol v1.3**. It helps researchers:

1. **Critically evaluate individual papers** before citing them (visual page/figure inspection, equation/unit/stoichiometry checks, cited-reference retraction audit, novelty & priority checks, and HTML/PDF reports).
2. **Organize and categorize large PDF collections** into a clean two-level hierarchy (**Broad Topic → Subsection**) with SHA-256 duplicate detection, filename normalization, retraction checks, and reversible file operations.
3. **Download new or missing papers** directly into their target `Broad_Topic/Subsection/` folders via legal open-access and institutional routes.
4. **Screen thousands of corpus records** transparently and **audit every citation in a `.docx` review manuscript**.

> **New here?** Read the [**Complete User Guide (`docs/USER_GUIDE.md`)**](docs/USER_GUIDE.md) for step-by-step walkthroughs, Windows & macOS/Linux commands, and instructions on creating a custom taxonomy for your own research field.

---

## Architecture & Workflows

```mermaid
flowchart LR
    A["Local PDFs / RIS / BibTeX / DOIs"] --> B["Collection Organizer<br/>categorize_collection.py<br/>fetch_to_sections.py"]
    A --> C["Mode 2: Corpus Intake<br/>corpus_pipeline.py<br/>relevance_screen.py"]
    B --> D["Broad_Topic / Subsection/<br/>+ Interactive HTML Report"]
    C --> E["Mode 1: Deep Paper Audit<br/>Visual + Math + reference_audit.py<br/>+ priority_candidates.py"]
    E --> F["Validated CSVs +<br/>assessment_report.html & .pdf"]
    G["Review Manuscript (.docx)"] --> H["Mode 4: Citation Audit<br/>cite_audit.py"]
```

---

## Quickstart

### Option 1: Use as an AI Agent Skill (Recommended)

Clone this repository into your agent's skills folder:

| Platform | Installation Command / Steps |
|---|---|
| **Antigravity** | `git clone https://github.com/naeembayaksud-ship-it/scientific-literature-assessment.git ~/.gemini/antigravity/skills/scientific-literature-assessment` |
| **Claude Code** | `git clone https://github.com/naeembayaksud-ship-it/scientific-literature-assessment.git ~/.claude/skills/scientific-literature-assessment` |
| **OpenAI Codex CLI** | `git clone https://github.com/naeembayaksud-ship-it/scientific-literature-assessment.git ~/.codex/skills/scientific-literature-assessment` |
| **Hermes / Universal** | `git clone https://github.com/naeembayaksud-ship-it/scientific-literature-assessment.git ~/.agents/skills/scientific-literature-assessment` |
| **ChatGPT (GPT / Project)** | Paste [`chatgpt/SYSTEM_INSTRUCTIONS.md`](chatgpt/SYSTEM_INSTRUCTIONS.md) into Instructions, enable Code Interpreter, and upload `SKILL.md` + `scripts/*.py` as Knowledge. |

Once installed, prompt your agent naturally:
- **Assess a paper:** *"Assess `paper.pdf` using `scientific-literature-assessment`."*
- **Categorize a folder of PDFs:** *"Categorize all PDFs in `./my_papers` into broad topics and subsections (dry-run first, with duplicate and retraction checks)."*
- **Audit a manuscript:** *"Audit the citations in `manuscript.docx` with `cite_audit.py`."*

---

### Option 2: Use Directly from the Command Line

**Requirements:** Python 3.11+ (standard library only; zero API keys required).  
*(Optional: `pip install pymupdf` enables direct PDF text/DOI extraction and page rendering.)*

```bash
git clone https://github.com/naeembayaksud-ship-it/scientific-literature-assessment.git
cd scientific-literature-assessment
```

#### Categorize a PDF collection into `Broad_Topic / Subsection` (Safe Dry-Run First)

```bash
# Step 1: Dry-run audit (no files moved or renamed)
python3 scripts/categorize_collection.py \
  --pdf-dir /path/to/pdfs \
  --taxonomy references/taxonomy_vitrimer.json \
  --out ./categorization_out \
  --enrich --integrity --normalize-names

# Step 2: Inspect categorization_out/categorization_report.html
#         (and optionally edit categorization_out/categorization_manifest.csv)

# Step 3: Copy into organized Broad_Topic/Subsection/ folders (originals untouched)
python3 scripts/categorize_collection.py \
  --manifest ./categorization_out/categorization_manifest.csv \
  --apply copy --dest /path/to/Organized_Papers
```
*(Use `--apply move` to move in-place, `--apply rename` for flat prefix renaming, and `--undo ./categorization_out/applied_log.csv` to reverse any move/rename. On Windows, replace `python3` with `py -3.11`.)*

#### Download missing papers directly into sectionized folders

```bash
python3 scripts/fetch_to_sections.py \
  --dois missing_dois.txt \
  --taxonomy references/taxonomy_vitrimer.json \
  --dest /path/to/Organized_Papers \
  --existing-manifest ./categorization_out/categorization_manifest.csv
```

---

## Toolchain Reference

### 1. Collection Organization & Section-Aware Downloading
| Script | Purpose |
|---|---|
| [`scripts/categorize_collection.py`](scripts/categorize_collection.py) | Audits a PDF folder, detects SHA-256 exact duplicates & cryptic filenames, enriches metadata via OpenAlex, checks retractions via Crossref/OpenAlex, assigns `Broad Topic -> Subsection` from a JSON taxonomy, outputs an interactive HTML dashboard + editable CSV manifest, and supports reversible `--apply copy\|move\|rename` + `--undo`. |
| [`scripts/fetch_to_sections.py`](scripts/fetch_to_sections.py) | Classifies a list of DOIs (or RIS/BibTeX) using the same taxonomy and downloads legally accessible PDFs (OpenAlex OA, Elsevier/Wiley APIs, Springer, Crossref links) directly into `<dest>/<Broad_Topic>/<Subsection>/`, plus `missing_by_section.html` for manual downloads. |

### 2. Single-Paper Assessment (Mode 1) & Integrity
| Script | Purpose |
|---|---|
| [`scripts/integrity_check.py`](scripts/integrity_check.py) | Checks Crossref `updated-by` (includes Retraction Watch) + OpenAlex `is_retracted` for a single DOI or 50-DOI batches. |
| [`scripts/reference_audit.py`](scripts/reference_audit.py) | Audits every reference cited *inside* a paper for retractions, expressions of concern, corrections, missing DOIs, preprints, and unindexed/questionable venues. |
| [`scripts/priority_candidates.py`](scripts/priority_candidates.py) | Mode 3 earlier-candidate retrieval from a paper's reference list + OpenAlex works published up to its publication date. |
| [`scripts/quote_check.py`](scripts/quote_check.py) | Verifies every recorded issue quote appears verbatim in the source paper (normalizes typographic punctuation, flags UTF-8/cp1252 mojibake). |
| [`scripts/validate.py`](scripts/validate.py) | Fail-closed validator for the 4-line COMPACT verdict and all 8 protocol CSV tables. |
| [`scripts/render_report.py`](scripts/render_report.py) | Renders all protocol CSVs and `cited_references.csv` into a self-contained `assessment_report.html` (and `--pdf` via headless Edge/Chrome/Chromium). |

### 3. Large Corpus Screening, Review Audit & Team Sync (Modes 2 & 4)
| Script | Purpose |
|---|---|
| [`scripts/corpus_pipeline.py`](scripts/corpus_pipeline.py) | Mode 2 deduplication of RIS/BibTeX exports, local PDF matching, and resumable integrity caching. |
| [`scripts/relevance_screen.py`](scripts/relevance_screen.py) | Transparent weighted term-profile screening (`include`/`maybe`/`exclude`) with OpenAlex/Semantic Scholar abstracts and holdout recall reporting. |
| [`scripts/cite_audit.py`](scripts/cite_audit.py) | Mode 4 manuscript claim-to-reference audit for `.docx` files (handles APA `a/b` suffixes and `and`/`et al.` author-count disambiguation). |
| [`scripts/sheet_rows.py`](scripts/sheet_rows.py) / [`scripts/sheet_sync.py`](scripts/sheet_sync.py) | Export/import human-verification columns for team spreadsheets with audit logging. |
| [`scripts/calibration_score.py`](scripts/calibration_score.py) | Blind-calibration scorer comparing evaluator `ground_truth.csv` against `matches.csv`. |

---

## Repository Structure

```text
scientific-literature-assessment/
├── README.md                          # Project overview and quickstart
├── SKILL.md                           # Cross-platform AI agent skill + Protocol v1.3
├── docs/
│   ├── USER_GUIDE.md                  # Full step-by-step user guide (all modes + custom taxonomies)
│   └── index.html                     # Static documentation page (GitHub Pages ready)
├── chatgpt/
│   └── SYSTEM_INSTRUCTIONS.md         # Instructions for ChatGPT Custom GPT / Projects
├── references/
│   ├── florian_protocol_v1.3_original.md
│   ├── taxonomy_vitrimer.json         # Example two-level Broad Topic -> Subsection taxonomy
│   ├── profile_vitrimer.json          # Example Mode 2 relevance screening profile
│   └── calibration.md                 # Blind calibration methodology and results
└── scripts/                           # Tested Python 3.11+ stdlib scripts & unit tests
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

See [`references/calibration.md`](references/calibration.md) for full methodology, seed design, and open milestones.

| Round | Papers | Seeded Errors Detected | Exact Location | Exact Correction | Verbatim Quotes |
|---|---|---|---|---|---|
| Round 1 (before fixes) | 10 vitrimer papers | 19/19 (100%) | 19/19 | 13/19 | 127/129 (9 mojibake) |
| Round 2 (after fixes) | 3 vitrimer papers | 6/6 (100%) | 6/6 | 6/6 | 34/34 (0 mojibake) |
| Barnett 2024 blind test | 1 composite paper | 3/3 (100%) + 8 real issues | 3/3 | 3/3 | 11/11 (0 mojibake) |

*Note: All blind rounds above were offline text-only tests; visual/figure-only and SI-only error calibration remain open milestones.*

---

## Attribution & Protocol

Built on **Scientific Literature Assessment Protocol v1.3**, authored by **Florian J. Stadler** ([`references/florian_protocol_v1.3_original.md`](references/florian_protocol_v1.3_original.md)).
