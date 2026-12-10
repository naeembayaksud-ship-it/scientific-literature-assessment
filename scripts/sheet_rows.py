"""Print Claude Sheet row arrays (JSON) built from the assessment CSVs, for writeCells payloads.
Usage: py -3.11 -I sheet_rows.py <assessment_dir> [publications|issues|contributions] [--from-row N]
Team columns (human_status, verified_by, reviewer_note) are emitted only as pending/blank: humans fill them in the Sheet.
"""
import csv, json, os, sys

D, which = sys.argv[1], sys.argv[2]
R = ["materials_synthesis", "experimental_characterization", "data_processing", "experimental_design",
     "scientific_originality", "quantitative_reasoning", "physical_mechanistic_understanding",
     "mathematical_modelling", "scientific_rigor", "scientific_judgment", "scientific_correctness", "reproducibility"]
load = lambda n: list(csv.DictReader(open(os.path.join(D, n + ".csv"), encoding="utf-8")))
issues = load("claims_issues")

HEAD = {
    "publications": ["ID", "Paper", "Title", "Citation recommendation", "Integrity", "Major/critical issues", "Human status",
                     "Verified by", "Reviewer note", "Quality", "Citation purpose", "Novelty", "Recommendation",
                     "DOI", "Chemical system", "Exchange mechanism", "SI status", "Version"] + [r.replace("_", " ").capitalize() for r in R]
                    + ["Integrity checked", "Assessment version"],
    "issues": ["Issue", "Paper", "Severity", "Claim", "Location", "Evidence status", "Human task", "Human status", "Verified by",
               "Reviewer note", "Observation", "Reasoning", "Alternatives", "Consequence"],
    "contributions": ["Contribution", "Paper", "Precise contribution", "Novelty class", "Relationship", "Location", "Evidence",
                      "Limitations", "Reliability", "Earliest verified", "Priority scope", "Unresolved questions", "Human status"],
}
rows = []
if which == "publications":
    for p in load("publications"):
        comp = {k.strip(): v.strip() for k, _, v in (l.partition(":") for l in p["summary"].split("\n"))}
        nmaj = sum(i["paper_id"] == p["paper_id"] and i["severity"] in ("major", "critical") for i in issues)
        first = p["authors"].split(";")[0].split()[0] + " et al. " + p["dates"].split()[1][:4] if p["dates"].startswith("online") else p["authors"].split(";")[0]
        rows.append([p["paper_id"], first, p["title"], p["citation_recommendation"], p["integrity_status"], nmaj, "pending", None, None,
                     comp.get("Quality"), comp.get("Citation"), comp.get("Novelty"), comp.get("Recommendation"),
                     p["DOI"], p["chemical_system"], p["exchange_mechanism"], p["SI_status"], p["version"]]
                    + [int(p[r].split("/")[0]) if p[r].split("/")[0].strip().isdigit() else p[r] for r in R]
                    + [p["check_date"], p["assessment_version"]])
elif which == "issues":
    for i in issues:
        rows.append([i["issue_id"], i["paper_id"], i["severity"], i["claim"], i["location"], i["evidence_status"], i["human_task"],
                     "pending", None, None, i["observation"], i["reasoning"], i["alternatives"], i["consequence"]])
else:
    cm = {c["contribution_id"]: c for c in load("contributions")}
    for x in load("contribution_evidence"):
        c = cm[x["contribution_id"]]
        rows.append([x["contribution_id"], x["paper_id"], c["precise_contribution"], c["novelty_class"], x["relationship"], x["location"],
                     x["evidence"], x["limitations"], c["reliability"], c["earliest_verified_paper_id"], c["priority_scope"],
                     c["unresolved_questions"], "pending"])
start = int(sys.argv[sys.argv.index("--from-row") + 1]) if "--from-row" in sys.argv else 0
out = rows[start:] if start else [HEAD[which]] + rows
print(json.dumps(out, ensure_ascii=False))
