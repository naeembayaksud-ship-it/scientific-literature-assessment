"""Pull human verification from the shared Claude Sheet back into the CSV records (Sheet -> CSV, human columns only).
The Sheet is read with the Claude Docs connector (read, engine workbook, payload {"kind":"readCells","sheet":S,"range":"A1:N<last>"});
save each tool result's "value" object into one JSON file: {"Publications": {...}, "Issues": {...}, "Contributions": {...}}.
Usage: py -3.11 -I sheet_sync.py <assessment_dir> <sheet_dump.json> [--dry-run]
Only Human status / Verified by / Reviewer note are read. Every change becomes a change_log row whose reviewer is the
'Verified by' cell (or 'Sheet user (name not given)'). The AI never writes these values itself; the script only copies them.
"""
import sys as _s; _s.stdout.reconfigure(encoding="utf-8", errors="replace")
import csv, datetime, json, os, sys

d, dump_p = sys.argv[1], sys.argv[2]
dry = "--dry-run" in sys.argv
dump = json.load(open(dump_p, encoding="utf-8"))
TABS = {"Publications": ("publications.csv", "paper_id"), "Issues": ("claims_issues.csv", "issue_id"),
        "Contributions": ("contributions.csv", "contribution_id")}
ALLOWED = {"pending", "verified", "disputed", "resolved"}
today = datetime.date.today().isoformat()
log, errors = [], []
for tab, (fn, key) in TABS.items():
    if tab not in dump:
        continue
    rows = dump[tab]["rows"]
    head = rows["1"]
    col = {h: head.index(h) for h in ("Human status", "Verified by", "Reviewer note") if h in head}
    p = os.path.join(d, fn)
    recs = list(csv.DictReader(open(p, encoding="utf-8")))
    fields = list(recs[0]) if recs else []
    if "human_status" not in fields:
        fields.append("human_status")
    by_id = {r[key]: r for r in recs}
    for n, cells in rows.items():
        if n == "1" or not cells or not cells[0]:
            continue
        get = lambda h: (str(cells[col[h]]).strip() if h in col and col[h] < len(cells) and cells[col[h]] is not None else "")
        rid, status, who, note = cells[0], get("Human status").lower(), get("Verified by"), get("Reviewer note")
        if rid not in by_id:
            errors.append(f"{tab} row {n}: id {rid} not in {fn}"); continue
        if status and status not in ALLOWED:
            errors.append(f"{tab} row {n}: status '{status}' not allowed"); continue
        if status in ("verified", "disputed", "resolved") and not who and "Verified by" in col:
            errors.append(f"{tab} {rid}: '{status}' without Verified by - not imported"); continue
        old = by_id[rid].get("human_status") or "pending"
        if status and status != old:
            by_id[rid]["human_status"] = status
            log.append(dict(record_id=f"{rid}.human_status", old_value=old, new_value=status, reason="human verification in shared Sheet",
                            evidence=note or "null", date=today, reviewer=who or "Sheet user (name not given)"))
    if not dry:
        with open(p, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields, restval="pending"); w.writeheader(); w.writerows(recs)
if log and not dry:
    with open(os.path.join(d, "change_log.csv"), "a", newline="", encoding="utf-8") as f:
        csv.DictWriter(f, fieldnames=list(log[0])).writerows(log)
for l in log:
    print(f"{'WOULD SET' if dry else 'SET'} {l['record_id']}: {l['old_value']} -> {l['new_value']} by {l['reviewer']}")
for e in errors:
    print("SKIPPED", e)
print(f"{len(log)} change(s), {len(errors)} skipped{' (dry run)' if dry else ''}")
sys.exit(1 if errors else 0)
