"""Mode 3 helper: list candidate EARLIER sources for one contribution of a paper, so priority is checked on evidence, not dates alone.
Combines the installed skills scholar-citations (the paper's own references) and scholar-search (OpenAlex keyword search up to the
paper's year), keeps only works published before the paper, and flags which are in the local corpus.
Usage: py -3.11 -I priority_candidates.py <DOI> "<search terms>" ["<more terms>" ...] [--corpus corpus_index.csv] [--out file.csv]
Output rows are CANDIDATES to read, not verified precedents. Record the printed scope line in contributions.priority_scope.
"""
import sys as _s; _s.stdout.reconfigure(encoding="utf-8", errors="replace")
import csv, datetime, json, os, subprocess, sys, urllib.parse, urllib.request

SK = os.path.expanduser("~/.claude/skills")
CIT = os.path.join(SK, "scholar-citations", "scripts", "scholar_citations.py")
SRCH = os.path.join(SK, "scholar-search", "scripts", "scholar_search.py")
a = sys.argv[1:]
opt = lambda k: (a.pop(a.index(k) + 1), a.remove(k))[0] if k in a else None
corpus_p, out_p = opt("--corpus"), opt("--out")
doi, terms = a[0].lower(), a[1:]


def run(script, *args):
    r = subprocess.run([sys.executable, "-I", script, *args], capture_output=True, text=True, encoding="utf-8")
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        print(f"WARN {os.path.basename(script)} failed: {r.stderr[-300:]}", file=sys.stderr)
        return {}


w = json.load(urllib.request.urlopen(urllib.request.Request(
    "https://api.openalex.org/works/doi:" + urllib.parse.quote(doi), headers={"User-Agent": "priority-candidates/1.0"}), timeout=40))
pub_date, year = w.get("publication_date") or "", w.get("publication_year")
corpus = {}
if corpus_p and os.path.exists(corpus_p):
    corpus = {r["doi"]: r["corpus_id"] for r in csv.DictReader(open(corpus_p, encoding="utf-8"))}

rows = {}
refs = run(CIT, "references", doi, "--limit", "200")
for p in refs.get("results", refs.get("references", [])):
    rows.setdefault(p.get("doi") or p.get("paper_id"), dict(p, via="cited by paper"))
for t in terms:
    res = run(SRCH, t, "--limit", "40", "--year", f"1950-{year}")
    for p in res.get("results", []):
        k = p.get("doi") or p.get("paper_id")
        if k in rows:
            rows[k]["via"] += f"; search '{t}'"
        else:
            rows[k] = dict(p, via=f"search '{t}'")

out = []
for k, p in rows.items():
    d = p.get("publication_date") or str(p.get("year") or "")
    if not d or d >= pub_date or (p.get("doi") or "").lower() == doi:
        continue
    out.append(dict(date=d, doi=p.get("doi") or "", title=(p.get("title") or "")[:160], venue=p.get("venue") or "",
                    via=p["via"], in_corpus=corpus.get((p.get("doi") or "").lower(), ""),
                    abstract=(p.get("abstract") or "")[:400]))
out.sort(key=lambda r: r["date"])
scope = (f"OpenAlex: references of {doi} + search {terms} up to {year}, before {pub_date}; run {datetime.date.today()}; "
         f"{len(out)} candidates; corpus {'checked' if corpus else 'not checked'}")
print(scope)
for r in out:
    print(f"{r['date']} | {r['doi']} | {r['via']} | {'IN CORPUS ' + r['in_corpus'] if r['in_corpus'] else ''} | {r['title']}")
if out_p:
    with open(out_p, "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=list(out[0]) if out else ["date"]); wr.writeheader(); wr.writerows(out)
