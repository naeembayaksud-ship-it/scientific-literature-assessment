"""Fail-closed checks on assessment records and compact output (protocol v1.3 + user rules).
Usage: py -3.11 -I validate.py <assessment_dir>          -> checks all CSV tables
       py -3.11 -I validate.py --compact <file.txt>      -> checks one or more 4-line records (blank line between papers)
Exit 1 on any ERROR. WARN does not fail (compact text 66-100 words, allowed for consequential limitations; over 100 is an ERROR).
"""
import csv, os, re, sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

RUBRIC = ["materials_synthesis", "experimental_characterization", "data_processing", "experimental_design",
          "scientific_originality", "quantitative_reasoning", "physical_mechanistic_understanding",
          "mathematical_modelling", "scientific_rigor", "scientific_judgment", "scientific_correctness", "reproducibility"]
SCHEMA = {
    "publications": ["paper_id", "DOI", "title", "authors", "dates", "version", "source", "full_text_status", "SI_status",
                     "visual_status", "classification", "chemical_system", "exchange_mechanism", "catalyst", "assessment_status",
                     *RUBRIC, "summary", "integrity_status", "integrity_sources", "check_date", "citation_recommendation",
                     "human_status", "assessment_version"],
    "contributions": ["contribution_id", "precise_contribution", "type", "novelty_class", "reliability",
                      "earliest_verified_paper_id", "priority_scope", "unresolved_questions"],
    "contribution_evidence": ["contribution_id", "paper_id", "relationship", "location", "evidence", "limitations", "verification_status"],
    "claims_issues": ["issue_id", "paper_id", "claim", "location", "observation", "reasoning", "alternatives", "evidence_status",
                      "severity", "consequence", "human_task", "human_status"],
    "review_citations": ["review_location", "exact_claim", "paper_id", "source_location", "claim_support_status",
                         "recommended_action", "human_status"],
    "permissions": ["paper_id", "figure_or_table", "source", "license", "permission_status", "action"],
    "batch_ledger": ["batch_id", "paper_ids", "counts_received", "screened", "full_assessed", "excluded", "missing_full_text",
                     "pending_human", "checkpoint", "rubric_version"],
    "change_log": ["record_id", "old_value", "new_value", "reason", "evidence", "date", "reviewer"],
}
HUMAN = {"pending", "verified", "disputed", "resolved"}
SEVERITY = {"critical", "major", "moderate", "minor"}
EVIDENCE = ["demonstrated error", "strongly supported concern", "plausible unverified concern", "ambiguous reporting",
            "alternative interpretation"]
RELATION = {"proposes", "demonstrates", "confirms", "extends", "contradicts", "repeats"}
NOVELTY = ["foundational", "major advance", "significant mechanistic/experimental advance",
           "useful methodological/engineering advance", "meaningful incremental contribution", "routine variation",
           "redundant repetition", "novelty not established"]
INTEGRITY = ["no adverse notice found in sources checked", "correction", "expression of concern", "retracted", "not verified"]
CITREC = ["essential foundational", "essential major advance", "supporting", "specific technical detail", "redundant",
          "further verification", "insufficient contribution", "significant scientific problems", "excluded as valid evidence"]
VERDICT = ["cite with limitations", "cite", "verify first", "do not cite"]
GRADES = {0: "failure", 1: "very weak", 2: "very weak", 3: "weak", 4: "weak", 5: "moderate", 6: "moderate", 7: "good",
          8: "very good", 9: "strong", 10: "outstanding"}
_extra_names = [re.escape(x.strip()) for x in os.environ.get("SLA_BLOCKED_NAMES", "").split(",") if x.strip()]
_parts = [r"\b(?:Dr|Prof|Mr|Ms|Mrs)\.", r"\b(?:assigned to|route to)\b"]
if _extra_names:
    _parts.append(r"\b(?:" + "|".join(_extra_names) + r")\b")
PEOPLE = re.compile("|".join(_parts), re.I)
AI_REVIEWER = re.compile(r"\b(AI|claude|gemini|antigravity|gpt|codex|hermes|llm|assistant|agent)\b", re.I)
MOJIBAKE = re.compile(r"Â[°±µ·²³]|â€[“”‘’–—•]|Ã[—×±¤¶¼©]|Î[±²³´µ]|Ï[„€]")
LABELS = ["Quality", "Citation", "Novelty", "Recommendation"]

errors, warns = [], []
err = lambda m: errors.append(m)
warn = lambda m: warns.append(m)


def check_compact(text, where):
    lines = [l for l in text.strip().split("\n") if l.strip()]
    labels = [re.sub(r"\*", "", l).split(":", 1)[0].strip() for l in lines]
    if labels != LABELS:
        err(f"{where}: compact record must be exactly 4 lines labelled {LABELS}, got {labels}")
        return
    body = {k: re.sub(r"\*", "", l).split(":", 1)[1].strip() for k, l in zip(LABELS, lines)}
    for k, v in body.items():
        if not v:
            err(f"{where}: {k} line empty")
    rec = body["Recommendation"].lower()
    if not any(rec.startswith(v) for v in VERDICT):
        err(f"{where}: Recommendation must start with one of {VERDICT}")
    if PEOPLE.search(body["Recommendation"]) or PEOPLE.search(body["Quality"]) or PEOPLE.search(body["Novelty"]):
        err(f"{where}: people named in Quality/Novelty/Recommendation (user rule: pure evaluation)")
    if MOJIBAKE.search(" ".join(body.values())):
        err(f"{where}: mojibake detected (UTF-8 read as cp1252); write files with encoding='utf-8'")
    nov = body["Novelty"].lower()
    if re.search(r"\bfirst\b", nov) and not re.search(r"not established|earliest verified|unverified|provisional", nov):
        err(f"{where}: Novelty claims 'first' without 'earliest verified within [scope]' or 'not established'")
    n = len(re.findall(r"\S+", " ".join(body.values())))
    if n > 100:  # local rule from blind calibration 2026-12-10: unchecked drafts ran 90-154 words; protocol targets 35-65
        err(f"{where}: compact text {n} words (>100): keep the single most consequential error per line, move the rest to claims_issues")
    elif n > 65:
        warn(f"{where}: compact text {n} words (>65): allowed only for consequential limitations")


def load(d, name):
    p = os.path.join(d, name + ".csv")
    if not os.path.exists(p):
        err(f"{name}.csv missing"); return []
    with open(p, encoding="utf-8", newline="") as f:
        r = csv.DictReader(f)
        if r.fieldnames != SCHEMA[name]:
            err(f"{name}.csv header differs from schema: extra={set(r.fieldnames) - set(SCHEMA[name])} missing={set(SCHEMA[name]) - set(r.fieldnames)}")
        return list(r)


def unique(rows, key, name):
    seen = set()
    for r in rows:
        if r[key] in seen:
            err(f"{name}: duplicate {key} {r[key]}")
        seen.add(r[key])
    return seen


def check_dir(d):
    t = {n: load(d, n) for n in SCHEMA}
    pids = unique(t["publications"], "paper_id", "publications")
    cids = unique(t["contributions"], "contribution_id", "contributions")
    unique(t["claims_issues"], "issue_id", "claims_issues")
    for p in t["publications"]:
        w = f"publications {p['paper_id']}"
        for r in RUBRIC:
            v = p[r].strip()
            if v.startswith("N/A /"):
                continue
            m = re.fullmatch(r"(\d{1,2}) / (.+)", v)
            if not m or not 0 <= int(m.group(1)) <= 10:
                err(f"{w}: rubric {r} '{v}' not 'N / Grade — explanation' or 'N/A / reason'"); continue
            rest = m.group(2).strip()
            # Split grade from explanation on '—', '–', ' - ', ':', ';', '|', or parenthetical '(...)'
            sm = re.match(r"^([^—–:;|(]+?)(?:\s*(?:—|–|-|:|;|\|)\s*(.+)|\s*\((.+)\))$", rest)
            grade_part = (sm.group(1) if sm else rest).strip()
            expl_part = ((sm.group(2) or sm.group(3)) if sm else "").strip()
            if GRADES[int(m.group(1))] not in grade_part.lower():
                warn(f"{w}: rubric {r} '{v}' grade word does not match anchor '{GRADES[int(m.group(1))]}'")
            if not expl_part:
                err(f"{w}: rubric {r} '{v}' is missing a per-score explanation; use 'N / Grade — brief plain-language reason'")
        if p["integrity_status"] not in INTEGRITY:
            err(f"{w}: integrity_status '{p['integrity_status']}' not in {INTEGRITY}")
        if p["integrity_status"] != "not verified" and (not p["integrity_sources"] or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", p["check_date"])):
            err(f"{w}: integrity status needs integrity_sources and ISO check_date")
        if not any(c in p["citation_recommendation"].lower() for c in CITREC):
            err(f"{w}: citation_recommendation uses no protocol category")
        if PEOPLE.search(p["citation_recommendation"]):
            err(f"{w}: people named in citation_recommendation")
        if p["human_status"] not in HUMAN:
            err(f"{w}: human_status '{p['human_status']}'")
        if "retract" in p["integrity_status"] and "excluded" not in p["citation_recommendation"]:
            err(f"{w}: retracted paper must be 'excluded as valid evidence'")
        if "missing" in p["SI_status"].lower() or "not available" in p["SI_status"].lower():
            if "partial" not in p["assessment_status"].lower() and "incomplete" not in p["assessment_status"].lower():
                err(f"{w}: SI missing but assessment_status not marked partial/incomplete")
        check_compact(p["summary"], w)
    for c in t["contributions"]:
        w = f"contributions {c['contribution_id']}"
        if c["novelty_class"] not in NOVELTY:
            err(f"{w}: novelty_class '{c['novelty_class']}' not in protocol list")
        if c["earliest_verified_paper_id"] not in ("not established", "null") and not c["priority_scope"].strip():
            err(f"{w}: earliest verified source given without priority_scope")
    for x in t["contribution_evidence"]:
        if x["contribution_id"] not in cids:
            err(f"evidence {x['contribution_id']}: unknown contribution")
        if x["paper_id"] not in pids:
            err(f"evidence {x['contribution_id']}: unknown paper {x['paper_id']}")
        if x["relationship"] not in RELATION:
            err(f"evidence {x['contribution_id']}: relationship '{x['relationship']}'")
        if not x["location"].strip():
            err(f"evidence {x['contribution_id']}: no location")
    for i in t["claims_issues"]:
        w = f"issue {i['issue_id']}"
        if i["paper_id"] not in pids:
            err(f"{w}: unknown paper {i['paper_id']}")
        if i["severity"] not in SEVERITY:
            err(f"{w}: severity '{i['severity']}'")
        if not any(i["evidence_status"].startswith(e) for e in EVIDENCE):
            err(f"{w}: evidence_status '{i['evidence_status']}'")
        if i["human_status"] not in HUMAN:
            err(f"{w}: human_status '{i['human_status']}'")
        for f in ("location", "observation", "reasoning", "consequence"):
            if not i[f].strip() or i[f] == "null":
                err(f"{w}: {f} empty (every significant criticism needs evidence)")
        if i["severity"] in ("critical", "major") and i["human_task"] in ("", "none", "null"):
            err(f"{w}: {i['severity']} issue needs a human verification task")
        if PEOPLE.search(i["human_task"]):
            err(f"{w}: people named in human_task (user rule: state only what to do, no names)")
    for c in t["review_citations"]:
        if c["human_status"] not in HUMAN:
            err(f"review citation {c['review_location']}: human_status '{c['human_status']}'")
    for name, rows in t.items():
        for idx, row in enumerate(rows, 1):
            if any(MOJIBAKE.search(str(v or "")) for v in row.values()):
                err(f"{name}.csv row {idx}: mojibake detected (write with encoding='utf-8')")
    for c in t["change_log"]:
        if c["new_value"].strip().lower() == "verified" and AI_REVIEWER.search(c["reviewer"]):
            err(f"change_log {c['record_id']}: AI set 'verified' (never self-certify)")
    return t


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "--compact":
        for f in a[1:]:
            for k, rec in enumerate(re.split(r"\n\s*\n", open(f, encoding="utf-8").read().strip())):
                check_compact(rec, f"{os.path.basename(f)}#{k + 1}")
    else:
        t = check_dir(a[0])
        print("records:", {k: len(v) for k, v in t.items()})
    for w in warns:
        print("WARN ", w)
    for e in errors:
        print("ERROR", e)
    print(f"{len(errors)} error(s), {len(warns)} warning(s)")
    sys.exit(1 if errors else 0)
