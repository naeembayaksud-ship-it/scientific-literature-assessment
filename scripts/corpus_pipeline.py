"""Corpus intake for Mode 2: parse RIS/BibTeX exports, deduplicate by DOI (else normalized title), keep version links,
match local PDFs, and run resumable integrity checks (Crossref incl. Retraction Watch + OpenAlex).
Usage: py -3.11 -I corpus_pipeline.py <out_dir> <export.ris|.bib> [more files] [--pdf-dir DIR ...] [--integrity] [--limit N]
Writes <out_dir>/corpus_index.csv and <out_dir>/integrity_cache.jsonl (append-only cache: rerun resumes where it stopped).
Indexing is not assessment: corpus_index rows are 'indexed' until screened/assessed under the protocol.
"""
import sys as _s; _s.stdout.reconfigure(encoding="utf-8", errors="replace")
import csv, json, os, re, sys, time, unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from integrity_check import check_many  # noqa: E402

args = sys.argv[1:]
flags = {"--integrity": False}
pdf_dirs, limit = [], None
while "--pdf-dir" in args:
    i = args.index("--pdf-dir"); pdf_dirs.append(args[i + 1]); del args[i:i + 2]
if "--limit" in args:
    i = args.index("--limit"); limit = int(args[i + 1]); del args[i:i + 2]
if "--integrity" in args:
    flags["--integrity"] = True; args.remove("--integrity")
out, files = args[0], args[1:]
os.makedirs(out, exist_ok=True)


def norm_title(t):
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def norm_doi(d):
    d = (d or "").strip().lower()
    return re.sub(r"^(https?://(dx\.)?doi\.org/|doi:)", "", d).strip().rstrip(".")


def parse_ris(path):
    rec, recs = {}, []
    for line in open(path, encoding="utf-8-sig", errors="replace"):
        m = re.match(r"^([A-Z][A-Z0-9])  - ?(.*)$", line.rstrip("\n"))
        if not m:
            continue
        k, v = m.groups()
        if k == "ER":
            recs.append(rec); rec = {}
        elif k == "AU":
            rec.setdefault("authors", []).append(v)
        else:
            rec.setdefault(k, v)
    return [dict(doi=r.get("DO", ""), title=r.get("TI", r.get("T1", "")), year=r.get("PY", r.get("Y1", ""))[:4],
                 first_author=(r.get("authors") or [""])[0], venue=r.get("T2", r.get("JO", "")), file="") for r in recs]


def parse_bib(path):
    s = open(path, encoding="utf-8", errors="replace").read()
    recs = []
    for e in re.split(r"\n(?=@\w+\s*\{)", s):
        if not e.lstrip().startswith("@"):
            continue
        f = {k.lower(): v for k, v in re.findall(r"(\w+)\s*=\s*[{\"](.*?)[}\"],?\s*\n", e, re.S)}
        clean = lambda x: re.sub(r"[{}\\]", "", x or "").strip()
        recs.append(dict(doi=clean(f.get("doi")), title=clean(f.get("title")), year=clean(f.get("year"))[:4],
                         first_author=clean((f.get("author") or "").split(" and ")[0]), venue=clean(f.get("journal") or f.get("booktitle")),
                         file=clean(f.get("file"))))
    return recs


pdfs = {}
for d in pdf_dirs:
    for root, _, names in os.walk(d):
        for n in names:
            if n.lower().endswith(".pdf"):
                pdfs.setdefault(norm_title(re.sub(r"^.*? - \d{4} - ", "", n[:-4]))[:60], os.path.join(root, n))

index, by_key = [], {}
for f in files:
    recs = parse_ris(f) if f.lower().endswith(".ris") else parse_bib(f)
    for r in recs:
        doi, nt = norm_doi(r["doi"]), norm_title(r["title"])
        key = "doi:" + doi if doi else "title:" + nt
        if not doi and not nt:
            continue
        if key in by_key:
            by_key[key]["sources"] += ";" + os.path.basename(f)
            continue
        pdf = r["file"] if r["file"].lower().endswith(".pdf") and os.path.exists(r["file"]) else ""
        if not pdf and nt:
            pdf = next((p for k, p in pdfs.items() if k and (k.startswith(nt[:60]) or nt.startswith(k))), "")
        row = dict(corpus_id=f"K{len(index) + 1:05d}", doi=doi or "null", title=r["title"], year=r["year"], first_author=r["first_author"],
                   venue=r["venue"], sources=os.path.basename(f), pdf_path=pdf or "null",
                   full_text_status="local pdf" if pdf else "missing", stage="indexed",
                   integrity_status="not verified", integrity_sources="", notices="", check_date="")
        by_key[key] = row; index.append(row)

cache_p = os.path.join(out, "integrity_cache.jsonl")
cache = {}
if os.path.exists(cache_p):
    for l in open(cache_p, encoding="utf-8"):
        j = json.loads(l); cache[j["doi"]] = j
if flags["--integrity"]:
    todo = [r["doi"] for r in index if r["doi"] != "null" and r["doi"] not in cache][:limit]
    print(f"integrity: {len(cache)} cached, {len(todo)} to check", flush=True)
    with open(cache_p, "a", encoding="utf-8") as cf:
        for i in range(0, len(todo), 50):
            chunk = todo[i:i + 50]
            for d, j in zip(chunk, check_many(chunk)):
                cf.write(json.dumps(j, ensure_ascii=False) + "\n"); cache[d] = j
            cf.flush()
            print(f"  {min(i + 50, len(todo))}/{len(todo)}", flush=True)
            time.sleep(1)
for r in index:
    j = cache.get(r["doi"])
    if j:
        r.update(integrity_status=j["integrity_status"], integrity_sources=j["integrity_sources"], notices=j["notices"], check_date=j["check_date"])

with open(os.path.join(out, "corpus_index.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(index[0])); w.writeheader(); w.writerows(index)
count = lambda k, v: sum(r[k] == v for r in index)
print(json.dumps(dict(received=sum(1 for _ in index), with_doi=sum(r["doi"] != "null" for r in index),
                      local_pdf=count("full_text_status", "local pdf"),
                      integrity_checked=sum(r["check_date"] != "" for r in index),
                      retracted=count("integrity_status", "retracted"), correction=count("integrity_status", "correction"),
                      expression_of_concern=count("integrity_status", "expression of concern"),
                      not_verified=count("integrity_status", "not verified")), indent=1))
