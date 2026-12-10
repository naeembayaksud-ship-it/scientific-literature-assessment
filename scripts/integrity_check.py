"""Publication-status check per DOI: Crossref update notices (incl. Retraction Watch-sourced entries)
+ OpenAlex is_retracted. No personal data sent (no mailto).
Usage: python -I integrity_check.py DOI [DOI ...]   or   python -I integrity_check.py --file dois.txt [--out status.csv]
Status vocabulary (protocol): no adverse notice found in sources checked / correction / expression of concern / retracted / not verified
"""
import sys as _s; _s.stdout.reconfigure(encoding="utf-8", errors="replace")
import csv, datetime, json, sys, time, urllib.parse, urllib.request

UA = {"User-Agent": "lit-integrity-check/1.0"}


def get(url):
    for k in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return {"_404": True}
            err = str(e)
        except Exception as e:
            err = str(e)
        time.sleep(2 * (k + 1))
    return {"_error": err}


def norm(doi):
    return doi.strip().lower().removeprefix("https://doi.org/").removeprefix("doi:")


def check(doi):
    doi = norm(doi)
    cr = get("https://api.crossref.org/works/" + urllib.parse.quote(doi))
    oa = get("https://api.openalex.org/works/doi:" + urllib.parse.quote(doi))
    return classify(doi, cr, oa)


def check_many(dois):
    """Same result as check() per DOI, 50 DOIs per Crossref/OpenAlex call. Falls back to check() if a batch call fails."""
    dois = [norm(d) for d in dois]
    if len(dois) > 50:
        return [r for i in range(0, len(dois), 50) for r in check_many(dois[i:i + 50])]
    cr = get("https://api.crossref.org/works?rows=100&select=DOI,updated-by,title&filter="
             + urllib.parse.quote(",".join("doi:" + d for d in dois), safe=":,/"))
    oa = get("https://api.openalex.org/works?per-page=50&select=id,doi,is_retracted,title,publication_year&filter=doi:"
             + urllib.parse.quote("|".join(dois), safe="|/"))
    if "_error" in cr or "_error" in oa or "message" not in cr or "results" not in oa:
        return [check(d) for d in dois]
    crm = {i["DOI"].lower(): i for i in cr["message"].get("items", [])}
    oam = {(w.get("doi") or "").lower().removeprefix("https://doi.org/"): w for w in oa["results"]}
    return [classify(d, {"message": crm[d]} if d in crm else {"_404": True}, oam.get(d, {"_404": True})) for d in dois]


def classify(doi, cr, oa):
    notices, srcs = [], []
    m = cr.get("message")
    if m:
        srcs.append("Crossref")
        for u in m.get("updated-by", []):
            notices.append((u.get("type", "").lower(), u.get("source", ""), u.get("DOI", "")))
    if "id" in oa:
        srcs.append("OpenAlex")
        if oa.get("is_retracted"):
            notices.append(("retraction", "openalex", ""))
    types = {t for t, _, _ in notices}
    if not srcs:
        status = "not verified"
    elif "retraction" in types or "withdrawal" in types or "removal" in types:
        status = "retracted"
    elif "expression_of_concern" in types or "expression-of-concern" in types:
        status = "expression of concern"
    elif types & {"correction", "erratum", "corrigendum", "addendum"}:
        status = "correction"
    else:
        status = "no adverse notice found in sources checked"
    return dict(doi=doi, integrity_status=status, integrity_sources="+".join(srcs),
                notices="; ".join(f"{t}|{s}|{d}" for t, s, d in notices),
                title=((m or {}).get("title") or [""])[0][:150] or oa.get("title", "") or "",
                year=oa.get("publication_year", ""),
                check_date=datetime.date.today().isoformat())


def main(a):
    out = None
    if "--out" in a:
        i = a.index("--out"); out = a[i + 1]; del a[i:i + 2]
    if a and a[0] == "--file":
        a = [l for l in open(a[1], encoding="utf-8").read().split() if l.strip()]
    rows = []
    for d in a:
        rows.append(check(d)); print(json.dumps(rows[-1], ensure_ascii=False), flush=True); time.sleep(0.3)
    if out:
        with open(out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)


if __name__ == "__main__":
    main(sys.argv[1:])
