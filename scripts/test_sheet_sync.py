"""Test sheet_sync.py on a copy of minimal records. Run: py -3.11 -I test_sheet_sync.py"""
import csv, json, os, subprocess, sys, tempfile

here = os.path.dirname(os.path.abspath(__file__))
t = tempfile.mkdtemp()
def w(fn, rows):
    with open(os.path.join(t, fn), "w", newline="", encoding="utf-8") as f:
        x = csv.DictWriter(f, fieldnames=list(rows[0])); x.writeheader(); x.writerows(rows)
w("publications.csv", [dict(paper_id="P1", human_status="pending")])
w("claims_issues.csv", [dict(issue_id=i, human_status="pending") for i in ("I1", "I2", "I3")])
w("contributions.csv", [dict(contribution_id="C1")])
w("change_log.csv", [dict(record_id="x", old_value="", new_value="", reason="", evidence="", date="", reviewer="")])
H = ["ID", "Paper", "Human status", "Verified by", "Reviewer note"]
dump = {"Publications": {"rows": {"1": H, "2": ["P1", "", "pending", None, None]}},
        "Issues": {"rows": {"1": H, "2": ["I1", "", "verified", "F. Stadler", "checked p.9"],
                            "3": ["I2", "", "disputed", None, None], "4": ["I3", "", "maybe", "X", None]}},
        "Contributions": {"rows": {"1": ["Contribution", "Human status"], "2": ["C1", "resolved"]}}}
json.dump(dump, open(os.path.join(t, "dump.json"), "w"))
r = subprocess.run([sys.executable, "-I", os.path.join(here, "sheet_sync.py"), t, os.path.join(t, "dump.json")], capture_output=True, text=True)
out = r.stdout
iss = {x["issue_id"]: x["human_status"] for x in csv.DictReader(open(os.path.join(t, "claims_issues.csv"), encoding="utf-8"))}
con = list(csv.DictReader(open(os.path.join(t, "contributions.csv"), encoding="utf-8")))[0]
log = list(csv.DictReader(open(os.path.join(t, "change_log.csv"), encoding="utf-8")))
checks = [("verified imported", iss["I1"] == "verified"), ("disputed without name refused", iss["I2"] == "pending"),
          ("bad status refused", iss["I3"] == "pending"), ("contribution column added", con["human_status"] == "resolved"),
          ("logged with reviewer", any(l["reviewer"] == "F. Stadler" and l["evidence"] == "checked p.9" for l in log)),
          ("nonzero exit on skips", r.returncode == 1), ("unchanged pending not logged", not any("P1" in l["record_id"] for l in log))]
bad = [n for n, ok in checks if not ok]
print("FAILED: " + ", ".join(bad) + "\n" + out + r.stderr if bad else "all passed")
sys.exit(1 if bad else 0)
