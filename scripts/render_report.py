"""Render the assessment CSV tables into one self-contained HTML report (and PDF via Edge headless).
Usage: py -3.11 -I render_report.py <assessment_dir> [--pdf]
Writes <assessment_dir>/assessment_report.html (+ .pdf). Reads only the CSVs; adds nothing to the records.
"""
import csv, datetime, html, os, shutil, subprocess, sys
from collections import defaultdict

D = sys.argv[1]
TITLE = (
    sys.argv[sys.argv.index("--title") + 1]
    if "--title" in sys.argv and sys.argv.index("--title") + 1 < len(sys.argv)
    else "Scientific Literature Assessment Report"
)
RUBRIC = ["materials_synthesis", "experimental_characterization", "data_processing", "experimental_design",
          "scientific_originality", "quantitative_reasoning", "physical_mechanistic_understanding",
          "mathematical_modelling", "scientific_rigor", "scientific_judgment", "scientific_correctness", "reproducibility"]
SEV = ["critical", "major", "moderate", "minor"]


def load(name):
    p = os.path.join(D, name + ".csv")
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as f:
        return list(csv.DictReader(f))


e = lambda s: html.escape(s or "")
pubs, contrib, ev, issues = load("publications"), load("contributions"), load("contribution_evidence"), load("claims_issues")
cites, perms, ledger = load("review_citations"), load("permissions"), load("batch_ledger")
iss_by, ev_by = defaultdict(list), defaultdict(list)
for i in issues:
    iss_by[i["paper_id"]].append(i)
for x in ev:
    ev_by[x["paper_id"]].append(x)
cmap = {c["contribution_id"]: c for c in contrib}


def score(v):
    n = (v or "").split("/")[0].strip()
    if not n.isdigit():
        return f'<td class="na">{e(v)}</td>'
    n = int(n)
    cls = "s-hi" if n >= 7 else "s-mid" if n >= 5 else "s-lo"
    return f'<td class="{cls}"><b>{n}</b> <span>{e(v.split("/", 1)[1].strip() if "/" in v else "")}</span></td>'


def pill(text, kind):
    return f'<span class="pill {kind}">{e(text)}</span>'


def rec_kind(r):
    r = (r or "").lower()
    if "exclu" in r or "do not" in r or "significant scientific problems" in r:
        return "bad"
    if "verif" in r:
        return "warn"
    return "ok"


def integ_kind(s):
    s = (s or "").lower()
    return "bad" if "retract" in s else "warn" if ("concern" in s or "correction" in s or "not verified" in s) else "ok"


rows = []
for p in pubs:
    sev = defaultdict(int)
    for i in iss_by[p["paper_id"]]:
        sev[i["severity"]] += 1
    sevtxt = " ".join(pill(f"{sev[s]} {s}", "sev-" + s) for s in SEV if sev[s]) or "none"
    first_author = (p["authors"] or "").split(";")[0]
    rows.append(f'<tr><td><a href="#{e(p["paper_id"])}">{e(p["paper_id"])}</a></td><td>{e(first_author)} et al.<br><small>{e(p["DOI"])}</small></td>'
                f'<td>{e(p["title"])}</td><td>{pill(p["integrity_status"], integ_kind(p["integrity_status"]))}</td>'
                f'<td>{pill(p["citation_recommendation"], rec_kind(p["citation_recommendation"]))}</td><td>{sevtxt}</td>'
                f'<td>{pill(p["human_status"], "warn" if p["human_status"] == "pending" else "ok")}</td></tr>')

cards = []
for p in pubs:
    pid = p["paper_id"]
    compact = ""
    for l in (p["summary"] or "").split("\n"):
        k, _, v = l.partition(":")
        compact += f'<div class="cl"><b>{e(k)}</b><span>{e(v.strip())}</span></div>'
    rub = "".join(f"<tr><th>{e(r.replace('_', ' ').capitalize())}</th>{score(p.get(r))}</tr>" for r in RUBRIC)
    meta = "".join(f"<tr><th>{k}</th><td>{e(p.get(f))}</td></tr>" for k, f in [
        ("Authors", "authors"), ("Dates", "dates"), ("Version", "version"), ("Source file", "source"),
        ("Full text", "full_text_status"), ("SI", "SI_status"), ("Visual inspection", "visual_status"),
        ("Classification", "classification"), ("Chemical system", "chemical_system"),
        ("Exchange mechanism", "exchange_mechanism"), ("Catalyst", "catalyst"), ("Assessment status", "assessment_status"),
        ("Integrity", "integrity_status"), ("Integrity sources", "integrity_sources"), ("Checked", "check_date"),
        ("Assessment version", "assessment_version")])
    its = sorted(iss_by[pid], key=lambda i: SEV.index(i["severity"]) if i["severity"] in SEV else 9)
    itab = "".join(
        f'<tr><td>{e(i["issue_id"])}</td><td>{pill(i["severity"], "sev-" + i["severity"])}</td><td>{e(i["location"])}</td>'
        f'<td><b>{e(i["claim"])}</b><br>{e(i["observation"])}<br><i>Reasoning:</i> {e(i["reasoning"])}'
        f'<br><i>Alternatives:</i> {e(i["alternatives"])}</td><td>{e(i["evidence_status"])}</td><td>{e(i["consequence"])}</td>'
        f'<td>{e(i["human_task"])}<br>{pill(i["human_status"], "warn" if i["human_status"] == "pending" else "ok")}</td></tr>' for i in its)
    ctab = ""
    for x in ev_by[pid]:
        c = cmap.get(x["contribution_id"], {})
        ctab += (f'<tr><td>{e(x["contribution_id"])}</td><td>{e(c.get("precise_contribution"))}</td><td>{e(c.get("novelty_class"))}</td>'
                 f'<td>{e(x["relationship"])}</td><td>{e(x["location"])}</td><td>{e(x["evidence"])}<br><small>Limits: {e(x["limitations"])}</small></td>'
                 f'<td>{e(c.get("earliest_verified_paper_id"))}<br><small>{e(c.get("priority_scope"))}<br>{e(c.get("unresolved_questions"))}</small></td></tr>')
    cards.append(f'''<section class="card" id="{e(pid)}">
<h2>{e(pid)} · {e(p["title"])}</h2>
<div class="compact">{compact}</div>
<div class="grid"><div><h3>Scientific Depth Summary</h3><table class="rub">{rub}</table>
<p class="note">No overall score: categories are independent (protocol v1.3).</p></div>
<div><h3>Identity and status</h3><table class="meta">{meta}</table></div></div>
<h3>Claims and issues ({len(its)})</h3><table class="wide"><tr><th>ID</th><th>Severity</th><th>Location</th><th>Claim / observation</th><th>Evidence status</th><th>Consequence</th><th>Human task</th></tr>{itab}</table>
<h3>Contributions, novelty and priority</h3><table class="wide"><tr><th>ID</th><th>Contribution</th><th>Novelty class</th><th>Relation</th><th>Location</th><th>Evidence</th><th>Earliest verified / scope</th></tr>{ctab}</table>
</section>''')

ledg = "".join("<tr>" + "".join(f"<td>{e(v)}</td>" for v in r.values()) + "</tr>" for r in ledger)
ledh = "".join(f"<th>{e(k)}</th>" for k in (ledger[0].keys() if ledger else []))
n_pend = sum(p["human_status"] == "pending" for p in pubs)
n_ret = sum("retract" in (p["integrity_status"] or "").lower() for p in pubs)
n_iss = len(issues); n_major = sum(i["severity"] in ("critical", "major") for i in issues)

CSS = """
:root{--ink:#1d2430;--mut:#5b6575;--line:#d9dee6;--bg:#f6f7f9;--ok:#1f7a4d;--okb:#e3f3ea;--warn:#8a5a00;--warnb:#fdf1d8;--bad:#a12a2a;--badb:#fbe3e3}
*{box-sizing:border-box}body{font:14px/1.5 "Segoe UI",system-ui,sans-serif;color:var(--ink);background:var(--bg);margin:0;padding:28px}
header{max-width:1200px;margin:0 auto 18px}h1{font-size:22px;margin:0 0 4px}header p{color:var(--mut);margin:0}
.kpis{display:flex;gap:12px;margin:16px 0}.kpi{background:#fff;border:1px solid var(--line);border-radius:8px;padding:10px 16px}.kpi b{font-size:22px;display:block}
main{max-width:1200px;margin:0 auto}table{border-collapse:collapse;width:100%;background:#fff}th,td{border:1px solid var(--line);padding:6px 8px;vertical-align:top;text-align:left}
th{background:#eef1f5;font-weight:600}small{color:var(--mut)}.card{background:#fff;border:1px solid var(--line);border-radius:10px;padding:18px 20px;margin:20px 0;break-inside:auto}
.card h2{font-size:17px;margin:0 0 12px}.card h3{font-size:14px;margin:18px 0 6px;color:var(--mut);text-transform:uppercase;letter-spacing:.04em}
.compact{border-left:4px solid #3b5bdb;background:#f3f5fd;padding:10px 14px;border-radius:4px}.cl{display:grid;grid-template-columns:120px 1fr;gap:8px;margin:3px 0}
.grid{display:grid;grid-template-columns:1fr 1.4fr;gap:20px}.rub th{width:58%;font-weight:500}.rub td span{color:var(--mut);font-size:12px}
.s-hi{background:var(--okb)}.s-mid{background:#f4f6f9}.s-lo{background:var(--badb)}.na{color:var(--mut)}.meta th{width:30%;font-weight:500}
.pill{display:inline-block;padding:1px 8px;border-radius:10px;font-size:12px;margin:1px 0}.ov td:nth-child(3){min-width:240px}.ok{background:var(--okb);color:var(--ok)}
.warn{background:var(--warnb);color:var(--warn)}.bad{background:var(--badb);color:var(--bad)}.sev-critical{background:#a12a2a;color:#fff}
.sev-major{background:var(--badb);color:var(--bad)}.sev-moderate{background:var(--warnb);color:var(--warn)}.sev-minor{background:#eef1f5;color:var(--mut)}
.wide td{font-size:13px}.note{color:var(--mut);font-size:12px}footer{max-width:1200px;margin:24px auto;color:var(--mut);font-size:12px}
@media print{body{background:#fff;padding:0}.card{border:none;padding:0;page-break-before:always}.kpi{border:1px solid #999}}
"""
doc = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{e(TITLE)}</title><style>{CSS}</style></head><body>
<header><h1>{e(TITLE)}</h1>
<p>Protocol: Scientific Literature Assessment v1.3 (F. J. Stadler). Generated {datetime.datetime.now():%Y-%m-%d %H:%M} from <code>{e(D)}</code>. AI assessment; human verification status shown per record.</p>
<div class="kpis"><div class="kpi"><b>{len(pubs)}</b>papers assessed</div><div class="kpi"><b>{n_ret}</b>retracted</div>
<div class="kpi"><b>{n_iss}</b>issues ({n_major} major/critical)</div><div class="kpi"><b>{n_pend}</b>pending human check</div></div></header>
<main><table class="ov"><tr><th>ID</th><th>Paper</th><th>Title</th><th>Integrity</th><th>Citation recommendation</th><th>Issues</th><th>Human status</th></tr>{''.join(rows)}</table>
{''.join(cards)}
<section class="card"><h2>Batch ledger</h2><table><tr>{ledh}</tr>{ledg}</table></section></main>
<footer>Absence of detected errors is not proof of correctness. Retracted work is never valid evidence. Final scientific interpretation and citation decisions belong to human domain reviewers.</footer>
</body></html>"""
out = os.path.join(D, "assessment_report.html")
open(out, "w", encoding="utf-8").write(doc)
print(out)
if "--pdf" in sys.argv:
    candidates = [
        shutil.which("msedge"),
        shutil.which("google-chrome"),
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    ]
    browser = next((b for b in candidates if b and os.path.exists(b)), None)
    if not browser:
        print("WARN: no headless Chromium/Edge browser found; skipped PDF export (HTML report written).", file=sys.stderr)
    else:
        pdf = out[:-5] + ".pdf"
        uri = "file:///" + os.path.abspath(out).replace("\\", "/").lstrip("/")
        subprocess.run([browser, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={pdf}", uri],
                       check=True, timeout=120)
        print(pdf)
