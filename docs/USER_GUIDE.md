# Complete User Guide — Scientific Literature Assessment

This guide walks you step by step through every workflow in **Scientific Literature Assessment**:
1. [Installation & Setup](#1-installation--setup)
2. [Categorizing & Organizing a PDF Collection (Broad Topic → Subsection)](#2-categorizing--organizing-a-pdf-collection)
3. [Creating a Custom Taxonomy for Your Own Field](#3-creating-a-custom-taxonomy-for-your-own-field)
4. [Downloading New or Missing Papers Directly Into Sections](#4-downloading-new-or-missing-papers-directly-into-sections)
5. [Mode 1 — Assessing a Single Scientific Paper](#5-mode-1--assessing-a-single-scientific-paper)
6. [Mode 2 — Deduplicating & Screening a Large Corpus](#6-mode-2--deduplicating--screening-a-large-corpus)
7. [Mode 3 — Checking Novelty & Earlier Priority](#7-mode-3--checking-novelty--earlier-priority)
8. [Mode 4 — Auditing Citations in a Review Manuscript (.docx)](#8-mode-4--auditing-citations-in-a-review-manuscript-docx)
9. [Troubleshooting & Best Practices](#9-troubleshooting--best-practices)

---

## 1. Installation & Setup

### Requirements
- **Python 3.11 or newer** — all scripts use only the Python standard library (zero API keys required).
- **Optional (recommended for PDF collections & Mode 1):**
  ```bash
  pip install pymupdf
  ```
  `pymupdf` allows `categorize_collection.py` to extract DOIs and first-page text directly from cryptically named PDFs (e.g., `1-s2.0-S1359835X26004951-main.pdf`), and allows Mode 1 to render PDF pages for visual figure inspection.

### Clone the Repository
```bash
git clone https://github.com/naeembayaksud-ship-it/scientific-literature-assessment.git
cd scientific-literature-assessment
```

### Verify Your Setup
Run the built-in unit tests (takes ~3 seconds):
```bash
# macOS / Linux
python3 scripts/test_validate.py
python3 scripts/test_sheet_sync.py
python3 scripts/test_categorize_collection.py

# Windows (PowerShell)
py -3.11 -I scripts/test_validate.py
py -3.11 -I scripts/test_sheet_sync.py
py -3.11 -I scripts/test_categorize_collection.py
```

---

## 2. Categorizing & Organizing a PDF Collection

`scripts/categorize_collection.py` systematically audits a folder of PDFs and sorts them into a two-level folder structure:
```text
Organized_Papers/
├── 01_Broad_Topic/
│   ├── 01a_Subsection_One/
│   └── 01b_Subsection_Two/
├── 02_Broad_Topic/
│   └── ...
└── _Duplicates/
```

### Step 1: Run a Safe Dry-Run
A dry-run **never moves, copies, or renames any file**. It scans all PDFs, hashes them (SHA-256) to find exact duplicates, extracts DOIs/text (cached locally), optionally fetches abstracts from OpenAlex (`--enrich`) and retraction/correction status from Crossref + OpenAlex (`--integrity`), and scores every paper against your taxonomy.

**macOS / Linux:**
```bash
python3 scripts/categorize_collection.py \
  --pdf-dir ./my_pdfs \
  --taxonomy references/taxonomy_vitrimer.json \
  --out ./categorization_out \
  --enrich --integrity --normalize-names
```

**Windows (PowerShell):**
```powershell
py -3.11 scripts/categorize_collection.py `
  --pdf-dir "K:\Papers\MyCollection" `
  --taxonomy references/taxonomy_vitrimer.json `
  --out "K:\Papers\categorization_out" `
  --enrich --integrity --normalize-names
```

**Useful optional flags:**
- `--export refs.ris` or `--export library.bib` — attach metadata from Zotero/EndNote/Mendeley (repeatable).
- `--corpus corpus_index.csv` — attach metadata from `corpus_pipeline.py`.
- `--recursive` — scan nested folders (skips `Exported Items` and `_Duplicates` by default).
- `--normalize-names` — proposes clean `Author - Year - Title.pdf` names for cryptic filenames (e.g., `1-s2.0-...pdf`, `smith2022.pdf`).

### Step 2: Review the Dry-Run Output
Open `categorization_out/categorization_report.html` in any browser:
- Filter by **Broad Topic**, **Confidence** (`high` / `medium` / `low` / `unassigned`), **Duplicates**, or **Cryptic Filenames**.
- Inspect the `Matched Terms` column to see *why* each paper was placed in its folder.
- To override any assignment, open `categorization_out/categorization_manifest.csv` in Excel/LibreOffice and edit the `broad_topic`, `subsection`, or `proposed_filename` columns (or set `status` to `skip` to ignore a file).

### Step 3: Apply the Organization (Reversible)

Choose whichever mode fits your workflow:

1. **Copy into a new organized tree** *(safest — keeps original folder intact for Zotero)*:
   ```bash
   python3 scripts/categorize_collection.py \
     --manifest ./categorization_out/categorization_manifest.csv \
     --apply copy --dest ./Organized_Papers
   ```
2. **Move into `Broad_Topic/Subsection/` folders:**
   ```bash
   python3 scripts/categorize_collection.py \
     --manifest ./categorization_out/categorization_manifest.csv \
     --apply move --dest ./Organized_Papers
   ```
3. **Rename in-place with topic/subsection prefixes** *(keeps a flat folder, e.g., `02_02b__Montarnal et al. - 2011 - ...pdf`)*:
   ```bash
   python3 scripts/categorize_collection.py \
     --manifest ./categorization_out/categorization_manifest.csv \
     --apply rename
   ```

### Step 4: Undo (If Needed)
Every `move` or `rename` writes `applied_log.csv`. To reverse it completely:
```bash
python3 scripts/categorize_collection.py --undo ./categorization_out/applied_log.csv
```

---

## 3. Creating a Custom Taxonomy for Your Own Field

To organize papers in any other field (e.g., membranes, CO2 capture, batteries, catalysis), copy [`references/taxonomy_vitrimer.json`](../references/taxonomy_vitrimer.json) and edit its structure:

```json
{
  "name": "my-research-taxonomy",
  "min_topic_score": 4,
  "high_confidence_score": 10,
  "medium_confidence_score": 6,
  "unassigned_topic": "99_Uncategorized_Needs_Review",
  "unassigned_subsection": "99a_Unassigned",
  "topics": [
    {
      "id": "01_Membrane_Materials",
      "label": "Membrane Materials & Synthesis",
      "terms": {
        "membrane|hollow fiber|mixed matrix|MMM": 3
      },
      "negative_terms": {
        "biological cell membrane|lipid bilayer": -6
      },
      "subsections": [
        {
          "id": "01a_Polymeric_Membranes",
          "label": "Polymeric Membranes",
          "terms": {
            "polyimide|polysulfone|PIM-1|cellulose acetate": 6
          }
        },
        {
          "id": "01b_MOF_and_Zeolite_MMMs",
          "label": "MOF & Zeolite Mixed-Matrix Membranes",
          "terms": {
            "ZIF-8|UiO-66|MOF|zeolite|mixed-matrix": 6
          }
        }
      ]
    }
  ]
}
```

**How scoring works:**
- Matches in the **title** receive **3× weight** (`1.5×` for negative terms); matches in the **abstract or first 2 pages** receive **1× weight**.
- Each Broad Topic's score = `topic terms + negative terms + best subsection score`.
- Cross-cutting papers that also score strongly in a second Broad Topic automatically record `secondary_topic` in the manifest so nothing is hidden.
- Rerunning `categorize_collection.py` after tuning your JSON takes only a couple of seconds because PDF text, OpenAlex abstracts, and integrity checks are cached in `--out`.

---

## 4. Downloading New or Missing Papers Directly Into Sections

`scripts/fetch_to_sections.py` lets you download papers from a DOI list (`--dois`) or RIS/BibTeX export (`--export`) directly into `<dest>/<Broad_Topic>/<Subsection>/`.

### Preview First (`--plan-only`)
```bash
python3 scripts/fetch_to_sections.py \
  --dois missing_dois.txt \
  --taxonomy references/taxonomy_vitrimer.json \
  --dest ./Organized_Papers \
  --existing-manifest ./categorization_out/categorization_manifest.csv \
  --plan-only
```
This maps every DOI to its target folder and generates `download_plan.csv` and `missing_by_section.html` without downloading yet.

### Run the Legal Download
Remove `--plan-only` to fetch PDFs via sanctioned routes (OpenAlex OA, optional `ELSEVIER_API_KEY`, optional `WILEY_TDM_TOKEN`, Springer direct on campus IP, and Crossref PDF links):
```bash
python3 scripts/fetch_to_sections.py \
  --dois missing_dois.txt \
  --taxonomy references/taxonomy_vitrimer.json \
  --dest ./Organized_Papers \
  --existing-manifest ./categorization_out/categorization_manifest.csv \
  --delay 3
```
Any paywalled paper that requires manual download is listed in `Organized_Papers/_download_logs/missing_by_section.html` with a clickable DOI link and its exact target folder/filename.

---

## 5. Mode 1 — Assessing a Single Scientific Paper

When using an AI agent with `SKILL.md` installed, simply supply a PDF and ask to assess it. The protocol automatically:
1. Checks publication integrity (`integrity_check.py`) and audits **every cited reference inside the paper** (`reference_audit.py`).
2. Visually inspects rendered pages, figures, axes, tables, and equations.
3. Independently recalculates reported stoichiometry, units, equations, and statistics in Python.
4. Searches earlier priority candidates (`priority_candidates.py`).
5. Verifies all issue quotes verbatim (`quote_check.py`) and validates all 8 CSV tables (`validate.py`).
6. Generates `assessment_report.html` and `assessment_report.pdf` (`render_report.py <dir> --pdf`) while keeping the chat reply to a strict 4-line COMPACT verdict (`Quality`, `Citation`, `Novelty`, `Recommendation`).

**Standalone integrity & cited-reference check from the terminal:**
```bash
# Check a single paper's retraction/correction status
python3 scripts/integrity_check.py 10.1126/science.1212648

# Audit every reference cited INSIDE a paper
python3 scripts/reference_audit.py 10.1016/j.compositesa.2024.108090 --out ./cited_references.csv
```

---

## 6. Mode 2 — Deduplicating & Screening a Large Corpus

For literature searches with hundreds or thousands of RIS/BibTeX records:
```bash
# 1. Deduplicate exports, match local PDFs, and run resumable integrity checks
python3 scripts/corpus_pipeline.py ./corpus_out search1.ris search2.bib \
  --pdf-dir ./my_pdfs --integrity

# 2. Screen relevance transparently using a term profile
python3 scripts/relevance_screen.py ./corpus_out/corpus_index.csv \
  references/profile_vitrimer.json
```
*(Remember: indexing and screening are triage steps only — never a substitute for Mode 1 full assessment.)*

---

## 7. Mode 3 — Checking Novelty & Earlier Priority

Retrieve earlier candidate papers from both the target paper's own references and OpenAlex works published on or before its publication date:
```bash
python3 scripts/priority_candidates.py 10.1016/j.compositesa.2024.108090 \
  "epoxy vitrimer" "carbon fiber composite" "thermoforming"
```

---

## 8. Mode 4 — Auditing Citations in a Review Manuscript (`.docx`)

Map every in-text citation in a Word manuscript to its reference list and flag missing entries, ambiguous matches, or uncited references:
```bash
python3 scripts/cite_audit.py manuscript.docx ./cite_audit_out
```

---

## 9. Troubleshooting & Best Practices

- **Windows encoding:** Always run scripts directly with `py -3.11` (all scripts force UTF-8 output). Avoid piping CSV text through PowerShell `>` or `Set-Content`, which can mangle symbols like `°C`.
- **Zotero libraries:** Use `--apply copy --dest <NewFolder>` rather than `--apply move` if Zotero links directly to your original PDF folder.
- **Fast reruns:** `categorize_collection.py` caches PDF text (`pdf_text_cache.jsonl`), OpenAlex abstracts (`abstracts_cache.jsonl`), and integrity results (`integrity_cache.jsonl`) inside `--out`. Edit your taxonomy JSON and rerun as many times as needed — cached runs finish in seconds.
- **Offline mode:** Omit `--enrich` and `--integrity` to run `categorize_collection.py` 100% offline using filenames, RIS/BibTeX metadata, and local PDF text.
