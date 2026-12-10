"""Blind-calibration scorer (protocol 'Blind calibration'). The human evaluator writes both input files AFTER the first-pass
report is frozen; this script only counts. It never decides whether a finding is correct.
Usage: py -3.11 -I calibration_score.py <ground_truth.csv> <matches.csv>
ground_truth.csv: gt_id, paper_id, location, description, severity            (known errors, written before the run)
matches.csv:      issue_id, paper_id, gt_id, verdict, location_exact, correction_correct
  gt_id = id of the known error the AI finding corresponds to, or blank for a new finding
  verdict (new findings only) = true / false / unresolved, as judged by the evaluator
  location_exact = yes / no ; correction_correct = yes / no / na
Several AI findings mapped to one gt_id count as ONE detection (duplicates are not independent discoveries).
"""
import csv, sys
from collections import defaultdict

gt = list(csv.DictReader(open(sys.argv[1], encoding="utf-8")))
mt = list(csv.DictReader(open(sys.argv[2], encoding="utf-8")))
hit = defaultdict(list)
for m in mt:
    if m["gt_id"].strip():
        hit[m["gt_id"].strip()].append(m)
known = {g["gt_id"] for g in gt}
unknown_ref = set(hit) - known
detected = [g for g in gt if g["gt_id"] in hit]
missed = [g for g in gt if g["gt_id"] not in hit]
new = [m for m in mt if not m["gt_id"].strip()]
v = lambda k: sum(m["verdict"].strip().lower() == k for m in new)
first = [hit[g["gt_id"]][0] for g in detected]
loc = sum(m["location_exact"].strip().lower() == "yes" for m in first)
corr_n = [m for m in first if m["correction_correct"].strip().lower() in ("yes", "no")]
corr = sum(m["correction_correct"].strip().lower() == "yes" for m in corr_n)
print(f"known errors: {len(gt)} | detected: {len(detected)} ({len(detected) / max(len(gt), 1):.0%}) | missed: {len(missed)}")
print(f"duplicate reports collapsed: {sum(len(h) - 1 for h in hit.values())}")
print(f"new findings: {len(new)} -> true {v('true')}, false positive {v('false')}, unresolved {v('unresolved')}")
print(f"exact location on detected: {loc}/{len(detected)} | correct proposed correction: {corr}/{len(corr_n)}")
for g in missed:
    print(f"MISSED {g['gt_id']} ({g['severity']}, {g['location']}): {g['description']}")
if unknown_ref:
    print("ERROR matches.csv names gt_id not in ground truth:", sorted(unknown_ref)); sys.exit(1)
print("One paper does not establish general reliability: aggregate over 10-15 diverse papers.")
