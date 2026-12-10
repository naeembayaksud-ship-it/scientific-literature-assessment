"""Audit every reference cited inside a paper for retractions, corrections, expressions of concern, and venue/indexing quality.
Uses live Crossref (reference list + updated-by / Retraction Watch) and OpenAlex (is_retracted, source/venue, type) APIs.
Stdlib only, no API keys, no personal data sent.

Usage:
  python3 reference_audit.py <paper_DOI> --out <cited_references.csv>
"""
import csv, datetime, json, os, sys, time, urllib.error, urllib.parse, urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

UA = "lit-integrity-check/1.0"
TODAY = datetime.date.today().isoformat()


def get_json(url, timeout=35):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if attempt == 2:
                return None
        except Exception:
            if attempt == 2:
                return None
        time.sleep(2 * (attempt + 1))
    return None


def norm_doi(d):
    d = (d or "").strip()
    for pref in ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/", "http://dx.doi.org/", "doi:"):
        if d.lower().startswith(pref):
            d = d[len(pref):]
    return d.strip().rstrip(".,;").lower()


def classify_updates(updated_by):
    notices = []
    status = "no adverse notice found in sources checked"
    for u in updated_by or []:
        t = (u.get("type") or u.get("label") or "").lower()
        doi = u.get("DOI") or ""
        if "retract" in t:
            status = "retracted"
            notices.append(f"retraction:{doi}")
        elif "concern" in t and status != "retracted":
            status = "expression of concern"
            notices.append(f"concern:{doi}")
        elif ("correct" in t or "errat" in t or "corrigend" in t) and status not in ("retracted", "expression of concern"):
            status = "correction"
            notices.append(f"correction:{doi}")
    return status, "; ".join(notices)


def fetch_openalex_batch(dois):
    out = {}
    for i in range(0, len(dois), 50):
        chunk = [d for d in dois[i:i + 50] if d]
        if not chunk:
            continue
        filt = "|".join("https://doi.org/" + d for d in chunk)
        url = (
            "https://api.openalex.org/works?per-page=50&select="
            "doi,title,publication_year,type,is_retracted,cited_by_count,primary_location"
            "&filter=doi:" + urllib.parse.quote(filt, safe=":|/")
        )
        data = get_json(url)
        for w in (data or {}).get("results", []):
            d = norm_doi(w.get("doi"))
            if d:
                out[d] = w
        time.sleep(0.15)
    return out


def fetch_crossref_batch(dois):
    out = {}
    for i in range(0, len(dois), 50):
        chunk = [d for d in dois[i:i + 50] if d]
        if not chunk:
            continue
        filt = ",".join("doi:" + d for d in chunk)
        url = (
            "https://api.crossref.org/works?rows=100"
            "&select=DOI,updated-by,title,container-title,publisher,ISSN,type"
            "&filter=" + urllib.parse.quote(filt, safe=":,/")
        )
        data = get_json(url)
        for item in ((data or {}).get("message") or {}).get("items", []):
            d = norm_doi(item.get("DOI"))
            if d:
                out[d] = item
        time.sleep(0.25)
    return out


def assess_venue_risk(oa_work, cr_item, has_doi):
    """Transparent, evidence-based venue/indexing quality flags (never fabricates predatory labels)."""
    flags = []
    src = ((oa_work or {}).get("primary_location") or {}).get("source") or {}
    venue = src.get("display_name") or ((cr_item or {}).get("container-title") or [""])[0] or ""
    publisher = src.get("host_organization_name") or (cr_item or {}).get("publisher") or ""
    wtype = (oa_work or {}).get("type") or (cr_item or {}).get("type") or ""
    issn = src.get("issn_l") or ((cr_item or {}).get("ISSN") or [""])[0]
    cited = (oa_work or {}).get("cited_by_count")
    is_core = src.get("is_core")

    if not has_doi:
        flags.append("no DOI in Crossref reference record (manual check needed)")
    elif not oa_work and not cr_item:
        flags.append("DOI not resolved in Crossref or OpenAlex (broken/unindexed)")
    else:
        if "preprint" in (wtype or "").lower() or "posted-content" in (wtype or "").lower():
            flags.append("preprint / non-peer-reviewed")
        if venue and not issn and wtype in ("article", "journal-article"):
            flags.append("no ISSN recorded (verify journal legitimacy)")
        if oa_work and not src:
            flags.append("no indexed source/venue in OpenAlex (verify venue)")
        elif src and is_core is False and (cited is not None and cited < 3):
            flags.append("non-core venue with very low citations (verify quality)")
    return venue, publisher, wtype, str(cited) if cited is not None else "", "; ".join(flags)


def main():
    a = sys.argv[1:]
    if not a:
        print("Usage: python3 reference_audit.py <paper_DOI> --out <cited_references.csv>")
        sys.exit(2)
    paper_doi = norm_doi(a[0])
    out_csv = a[a.index("--out") + 1] if "--out" in a else "cited_references.csv"

    cr_parent = get_json("https://api.crossref.org/works/" + urllib.parse.quote(paper_doi, safe="/"))
    if not cr_parent or "message" not in cr_parent:
        print(f"ERROR: Could not fetch Crossref record for {paper_doi}", file=sys.stderr)
        sys.exit(1)

    refs = cr_parent["message"].get("reference") or []
    print(f"Paper {paper_doi}: {len(refs)} references in Crossref metadata")

    dois = [norm_doi(r.get("DOI")) for r in refs if norm_doi(r.get("DOI"))]
    unique_dois = sorted(set(dois))
    oa_map = fetch_openalex_batch(unique_dois)
    cr_map = fetch_crossref_batch(unique_dois)

    fields = [
        "ref_num", "ref_doi", "year", "title", "venue", "publisher", "work_type",
        "cited_by_count", "integrity_status", "notices", "quality_flags",
        "cite_fitness", "sources_checked", "check_date",
    ]
    rows = []
    counts = {"retracted": 0, "concern": 0, "correction": 0, "flagged": 0, "no_doi": 0, "clean": 0}

    for idx, r in enumerate(refs, 1):
        d = norm_doi(r.get("DOI"))
        oa = oa_map.get(d) if d else None
        cr = cr_map.get(d) if d else None

        if d:
            istatus, notices = classify_updates((cr or {}).get("updated-by"))
            if oa and oa.get("is_retracted"):
                istatus = "retracted"
                if "openalex:is_retracted" not in notices:
                    notices = (notices + "; " if notices else "") + "openalex:is_retracted"
            if not cr and not oa:
                istatus = "not verified"
            sources = "+".join(s for s, obj in (("Crossref", cr), ("OpenAlex", oa)) if obj) or "none"
        else:
            istatus, notices, sources = "not verified", "", "Crossref(ref-only)"

        venue, publisher, wtype, cited, qflags = assess_venue_risk(oa, cr, bool(d))
        title = (
            (oa or {}).get("title")
            or (((cr or {}).get("title") or [""])[0])
            or r.get("article-title")
            or r.get("volume-title")
            or r.get("unstructured")
            or ""
        )
        year = (
            str((oa or {}).get("publication_year") or "")
            or r.get("year")
            or ""
        )
        if not venue:
            venue = r.get("journal-title") or r.get("volume-title") or ""

        if istatus == "retracted":
            fitness = "DO NOT CITE (retracted)"
            counts["retracted"] += 1
        elif istatus == "expression of concern":
            fitness = "VERIFY FIRST (expression of concern)"
            counts["concern"] += 1
        elif istatus == "correction":
            fitness = "CHECK CORRECTION before citing"
            counts["correction"] += 1
        elif not d:
            fitness = "VERIFY MANUALLY (no DOI)"
            counts["no_doi"] += 1
        elif qflags:
            fitness = "VERIFY VENUE/SOURCE"
            counts["flagged"] += 1
        else:
            fitness = "OK (no adverse notice)"
            counts["clean"] += 1

        rows.append({
            "ref_num": str(idx),
            "ref_doi": d or "null",
            "year": year or "null",
            "title": " ".join(title.split())[:240],
            "venue": " ".join(venue.split())[:140] or "null",
            "publisher": " ".join(publisher.split())[:100] or "null",
            "work_type": wtype or "null",
            "cited_by_count": cited or "null",
            "integrity_status": istatus,
            "notices": notices,
            "quality_flags": qflags,
            "cite_fitness": fitness,
            "sources_checked": sources,
            "check_date": TODAY,
        })

    os.makedirs(os.path.dirname(os.path.abspath(out_csv)), exist_ok=True)
    with open(out_csv, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    print(f"Saved {len(rows)} audited references -> {out_csv}")
    print("Summary:", counts)
    for row in rows:
        if row["cite_fitness"] != "OK (no adverse notice)":
            print(f"  [{row['ref_num']}] {row['cite_fitness']} | {row['ref_doi']} | {row['venue']} | {row['title'][:90]} | {row['notices'] or row['quality_flags']}")


if __name__ == "__main__":
    main()
