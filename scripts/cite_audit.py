"""Mode 4 helper: extract every claim-citation pair from an author-year review manuscript (.docx) and map each in-text
citation to the manuscript's OWN reference list (surname + year + a/b suffix -> DOI). Produces review_citations rows to verify.
Usage: py -3.11 -I cite_audit.py <manuscript.docx> <out_dir>
Writes <out_dir>/review_citations_extracted.csv (claim_support_status = not verified) and prints bibliographic problems:
in-text citations with no reference entry, ambiguous keys, and reference entries never cited. Bibliographic problems are
distinct from substantive support, which needs reading the cited source at the claimed location.
"""
import sys as _s; _s.stdout.reconfigure(encoding="utf-8", errors="replace")
import csv, html, os, re, sys, unicodedata, zipfile
from collections import defaultdict

docx, out = sys.argv[1:3]
fold = lambda s: unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
skey = lambda s: re.sub(r"[^a-z]", "", fold(s).split()[-1]) if s.split() else ""
x = zipfile.ZipFile(docx).read("word/document.xml").decode("utf8")
paras = [(re.search(r'<w:pStyle w:val="([^"]+)"', p), html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"<w:tab/>", " ", p))).strip())
         for p in re.findall(r"<w:p[ >].*?</w:p>", x, re.S)]
ref_start = max(k for k, (_, t) in enumerate(paras) if re.match(r"^references\s*$", t, re.I))

keys, reflist, authors = defaultdict(list), [], {}
for _, t in paras[ref_start + 1:]:
    m = re.match(r"\s*([^,(]+?),.*?\((\d{4}[a-z]?)\)", t)
    d = re.search(r"(10\.\d{4,}/[^\s]+?)\.?$", t) or re.search(r"(10\.\d{4,}/\S+)", t)
    if m:
        doi = d.group(1).rstrip(".").lower() if d else "null"
        keys[(skey(m.group(1)), m.group(2))].append(doi); reflist.append((t[:90], doi))
        authors[doi] = [skey(a) for a in re.findall(r"([A-Za-zÀ-ž'’\-‐ ]+), (?:[A-Z]\.[ -]?)+", t.split("(" + m.group(2) + ")")[0])]

CIT = re.compile(r"\(([^()]*?\b(?:1[89]|20)\d{2}[a-z]?[^()]*)\)")
NAME = r"([A-Za-z][\w'’\-‐À-ž ]+?)(?: et al\.| and [A-Za-z][\w'’\-‐À-ž]+)?"
ONE = re.compile(NAME + r",? ((?:1[89]|20)\d{2}[a-z]?)\b")
NARR = re.compile(r"([A-Z][\w'’\-‐À-ž ]+?)(?: et al\.| and [A-Z][\w'’\-‐À-ž]+)? \(((?:1[89]|20)\d{2}[a-z]?)\)")
rows, used, problems, section = [], set(), [], "front matter"
for n, (style, text) in enumerate(paras[:ref_start], 1):
    if not text:
        continue
    if style and "heading" in style.group(1).lower():
        section = text[:80]; continue
    for sent in re.split(r"(?<=[.!?])(?<!al\.)(?<!Fig\.)(?<!Eq\.)(?<!ca\.)\s+(?=[A-Z])", text):
        found = [ONE.search(p.strip()) for g in CIT.findall(sent) for p in g.split(";")] + list(NARR.finditer(sent))
        for m in filter(None, found):
            part = m.group(0).strip()
            if part[0].islower() and "et al" not in part:
                continue  # prose such as '(six papers from before 2020)'
            cands = keys.get((skey(m.group(1)), m.group(2)), [])
            if len(cands) > 1:  # APA: 'X and Y' = exactly two authors with Y second; 'X et al.' = three or more
                two = re.search(r" and ([A-Za-z][\w'’\-‐À-ž]+)", part)
                if two:
                    pick = [d for d in cands if len(authors[d]) == 2 and authors[d][1] == skey(two.group(1))]
                elif "et al" in part:
                    pick = [d for d in cands if len(authors[d]) >= 3]
                else:
                    pick = [d for d in cands if len(authors[d]) == 1]
                cands = pick or cands
            status = "matched" if len(cands) == 1 else "ambiguous key" if cands else "no reference entry"
            if status != "matched":
                problems.append(f"{status.upper()}: para {n} '{part}'")
            used.update(cands)
            rows.append(dict(review_location=f"para {n} ({section})", exact_claim=sent[:600], paper_id=" | ".join(cands) or "null",
                             source_location="not verified", claim_support_status="not verified",
                             recommended_action=f"{part} [{status}]: verify the claim at a located page/figure of the source",
                             human_status="pending"))
os.makedirs(out, exist_ok=True)
with open(os.path.join(out, "review_citations_extracted.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
uncited = [t for t, d in reflist if d not in used]
print(f"reference list: {len(reflist)} entries ({sum(d == 'null' for _, d in reflist)} without DOI); claim-citation pairs: {len(rows)}; "
      f"matched: {sum('[matched]' in r['recommended_action'] for r in rows)}; problems: {len(problems)}; reference entries never cited: {len(uncited)}")
for p in problems:
    print(p)
for t in uncited:
    print("NEVER CITED:", t)
