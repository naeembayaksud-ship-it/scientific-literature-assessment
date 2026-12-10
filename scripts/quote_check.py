"""Check that every quoted passage in the issue records occurs verbatim in the paper (whitespace/case/hyphen-break tolerant).
Usage: py -3.11 -I quote_check.py <paper.pdf|paper.txt> <issues.json|claims_issues.csv> [--field quote] [--paper-id P0001]
JSON: a list of issues or {"issues": [...]}. CSV: rows filtered by --paper-id if given. '...' splits a quote into parts that must
each occur. Exit 1 if any quote is not found: fix the quote or the location before the record is saved.
"""
import sys as _s; _s.stdout.reconfigure(encoding="utf-8", errors="replace")
import csv, json, re, sys, unicodedata

a = sys.argv[1:]
opt = lambda k, d=None: a[a.index(k) + 1] if k in a else d
field, pid = opt("--field", "quote"), opt("--paper-id")
paper, recs = a[0], a[1]
if paper.lower().endswith(".pdf"):
    import fitz  # PyMuPDF
    raw = "\n".join(pg.get_text() for pg in fitz.open(paper))
else:
    raw = open(paper, encoding="utf-8").read()
sq_trans = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "−": "-", "–": "-", "—": "-", "◦": "°", "˚": "°"})
sq = lambda s: re.sub(r"\s+", " ", unicodedata.normalize("NFKC", s).translate(sq_trans).replace("-\r\n", "").replace("-\n", "").replace("\u00ad\r\n", "").replace("\u00ad\n", "").replace("\u00ad", "")).strip().lower()
text = sq(raw)
if recs.lower().endswith(".json"):
    j = json.load(open(recs, encoding="utf-8")); items = j["issues"] if isinstance(j, dict) else j
else:
    items = [r for r in csv.DictReader(open(recs, encoding="utf-8")) if not pid or r.get("paper_id") == pid]
MOJIBAKE_RE = re.compile(r"Â[°±µ·²³]|â€[“”‘’–—•]|Ã[—×±¤¶¼©]|Î[±²³´µ]|Ï[„€]")
def unmojibake(s):  # UTF-8 text that went through cp1252 ('Â°C', 'â€“'): repair, but report it so the writer fixes encoding
    try:
        fixed = s.encode("cp1252").decode("utf-8")
        return fixed
    except (UnicodeEncodeError, UnicodeDecodeError):
        return s


bad = moj = 0
for i in items:
    s = str(i.get(field) or "")
    fixed = unmojibake(s)
    if fixed != s or MOJIBAKE_RE.search(s):
        moj += 1; s = fixed
    q = sq(s)
    if not q or q == "null":
        continue
    parts = [p.strip(" '\"") for p in re.split(r"\.\.\.|…", q) if p.strip(" '\"")]
    if not all(p in text for p in parts):
        bad += 1
        print(f"NOT FOUND {i.get('issue_id', '?')}: {q[:120]}")
print(f"{len(items) - bad}/{len(items)} quotes verified" if not bad else f"{bad} quote(s) not verbatim")
if moj:
    print(f"ERROR {moj} record(s) contain mojibake (UTF-8 read as cp1252): write files with encoding='utf-8'")
sys.exit(1 if bad or moj else 0)
