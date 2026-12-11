"""Download papers directly into sectionized Broad_Topic / Subsection folders.

Reads DOIs from a text file (--dois) and/or RIS/BibTeX export (--export), fetches metadata
(title, abstract, author, year, OA PDF links) in 50-DOI OpenAlex batches, classifies each paper
using the same taxonomy JSON as categorize_collection.py, and downloads legally accessible PDFs
directly into:
    <dest>/<Broad_Topic>/<Subsection>/<Author - Year - ShortTitle>.pdf

Legal routes tried per DOI (no paywall/CAPTCHA bypassing):
  1. OpenAlex Open Access PDF URLs
  2. Elsevier full-text API (if ELSEVIER_API_KEY env var is set)
  3. Wiley TDM API (if WILEY_TDM_TOKEN env var is set)
  4. Springer direct PDF (for OA or campus-subscribed IP)
  5. Crossref-registered PDF links

Any DOI that cannot be downloaded automatically is written to missing_by_section.csv and
missing_by_section.html grouped by Broad_Topic / Subsection with clickable https://doi.org/ links
and exact target folder paths for manual download.

Usage:
  py -3.11 -I fetch_to_sections.py --dois missing_dois.txt --taxonomy taxonomy.json --dest OrganizedDir [--plan-only] [--delay 3]
"""
import sys as _s
_s.stdout.reconfigure(encoding="utf-8", errors="replace")

import argparse
import csv
import html
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from categorize_collection import (  # noqa: E402
    classify_paper,
    compile_taxonomy,
    norm_doi,
    parse_bib,
    parse_ris,
    safe_filename,
)

UA = "scientific-literature-assessment/1.3 (mailto:literature-audit@example.org)"


def http_get_json(url, timeout=40):
    for k in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)
        except Exception:
            time.sleep(2 * (k + 1))
    return {}


def http_get_pdf(url, extra_headers=None, timeout=60):
    hdrs = {"User-Agent": UA}
    if extra_headers:
        hdrs.update(extra_headers)
    try:
        req = urllib.request.Request(url, headers=hdrs)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read()
            if data[:5] == b"%PDF-":
                return data
    except Exception:
        pass
    return None


def fetch_openalex_works(dois):
    """Batch-fetch metadata + OA PDF URLs from OpenAlex (50 DOIs per call)."""
    out = {}
    for i in range(0, len(dois), 50):
        chunk = dois[i:i + 50]
        flt = "doi:" + "|".join(chunk)
        url = (
            "https://api.openalex.org/works?per-page=50"
            "&select=doi,title,publication_year,authorships,abstract_inverted_index,primary_topic,best_oa_location,locations,open_access"
            "&filter=" + urllib.parse.quote(flt, safe=":|/")
        )
        data = http_get_json(url)
        for w in data.get("results", []):
            d = norm_doi(w.get("doi") or "")
            inv = w.get("abstract_inverted_index") or {}
            words = sorted((p, t) for t, ps in inv.items() for p in ps)
            au = ""
            if w.get("authorships"):
                dn = (w["authorships"][0].get("author") or {}).get("display_name") or ""
                au = dn.split()[-1] if dn else ""
            oa_urls = []
            for loc in [w.get("best_oa_location")] + (w.get("locations") or []):
                if loc and loc.get("is_oa") and loc.get("pdf_url"):
                    if loc["pdf_url"] not in oa_urls:
                        oa_urls.append(loc["pdf_url"])
            oa_fallback = (w.get("open_access") or {}).get("oa_url")
            if oa_fallback and oa_fallback not in oa_urls:
                oa_urls.append(oa_fallback)
            out[d] = {
                "doi": d,
                "title": w.get("title") or "",
                "year": str(w.get("publication_year") or ""),
                "first_author": au,
                "abstract": " ".join(t for _, t in words),
                "oa_topic": ((w.get("primary_topic") or {}).get("display_name") or ""),
                "oa_urls": oa_urls,
            }
        time.sleep(0.4)
    return out


def legal_routes(doi, oa_urls, els_key, wiley_key):
    q = urllib.parse.quote(doi, safe="")
    for u in oa_urls or []:
        yield "open-access", u, None
    if doi.startswith("10.1016/") and els_key:
        yield "elsevier-api", f"https://api.elsevier.com/content/article/doi/{doi}?httpAccept=application/pdf", {"X-ELS-APIKey": els_key}
    if doi.startswith("10.1002/") and wiley_key:
        yield "wiley-tdm", f"https://api.wiley.com/onlinelibrary/tdm/v1/articles/{q}", {"Wiley-TDM-Client-Token": wiley_key}
    if doi.startswith(("10.1007/", "10.1186/", "10.1038/")):
        yield "springer-direct", f"https://link.springer.com/content/pdf/{doi}.pdf", None
    cr = http_get_json(f"https://api.crossref.org/works/{q}", timeout=25).get("message") or {}
    for l in cr.get("link") or []:
        ct = (l.get("content-type") or "").lower()
        if "pdf" in ct or l.get("intended-application") == "text-mining":
            if l.get("URL"):
                yield "crossref-link", l["URL"], None


def load_input_dois(dois_files, export_files):
    items = {}
    for p in export_files or []:
        if not os.path.exists(p):
            continue
        recs = parse_ris(p) if p.lower().endswith(".ris") else parse_bib(p)
        for r in recs:
            d = norm_doi(r.get("doi", ""))
            if d:
                items.setdefault(d, r)
    for p in dois_files or []:
        if not os.path.exists(p):
            continue
        with open(p, encoding="utf-8-sig", errors="replace") as f:
            for line in f:
                d = norm_doi(line.strip())
                if d and d.startswith("10."):
                    items.setdefault(d, {"doi": d, "title": "", "year": "", "first_author": "", "abstract": ""})
    return items


def render_missing_html(rows, out_html):
    by_sec = defaultdict(list)
    for r in rows:
        if r["download_status"] not in ("downloaded", "already_present"):
            by_sec[(r["broad_topic"], r["subsection"])].append(r)

    sections = []
    for (t, s), items in sorted(by_sec.items()):
        lis = "".join(
            f'<li><a href="https://doi.org/{html.escape(r["doi"])}" target="_blank" rel="noopener">'
            f'{html.escape(r["title"] or r["doi"])}</a> '
            f'<span class="muted">({html.escape(r["first_author"])} {html.escape(r["year"])}) &rarr; save as <code>{html.escape(r["target_filename"])}</code></span></li>'
            for r in items
        )
        sections.append(f'<div class="card"><h3>{html.escape(t)} / {html.escape(s)} ({len(items)})</h3><ul>{lis}</ul></div>')

    doc = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Papers to Download by Section</title>
<style>
body{{font-family:system-ui,sans-serif;margin:0;background:#f6f8fa;color:#1f2328}}
header{{background:#0f172a;color:#fff;padding:18px 26px}}
main{{max-width:1150px;margin:20px auto;padding:0 20px 40px}}
.card{{background:#fff;border:1px solid #d0d7de;border-radius:8px;padding:14px 18px;margin-bottom:14px}}
h3{{margin:0 0 10px;font-size:15px;color:#0f172a}}
ul{{margin:0;padding-left:20px}}
li{{margin:6px 0;font-size:13.5px}}
a{{color:#1d4ed8;text-decoration:none;font-weight:500}}
a:hover{{text-decoration:underline}}
.muted{{color:#64748b;font-size:12px}}
code{{background:#f1f5f9;padding:1px 4px;border-radius:4px;font-size:11.5px}}
</style></head><body>
<header><h1 style="margin:0;font-size:19px">Papers Grouped by Target Section</h1>
<p style="margin:4px 0 0;color:#cbd5e1;font-size:13px">Click any DOI link to open the publisher page and save into the listed <code>Broad_Topic/Subsection</code> folder.</p></header>
<main>{"".join(sections) or "<p>All papers downloaded or already present!</p>"}</main>
</body></html>"""
    with open(out_html, "w", encoding="utf-8") as f:
        f.write(doc)


def main():
    ap = argparse.ArgumentParser(description="Download papers directly into Broad_Topic/Subsection folders.")
    ap.add_argument("--dois", action="append", default=[], help="Text file with one DOI per line")
    ap.add_argument("--export", action="append", default=[], help="RIS or BibTeX file with DOIs")
    ap.add_argument("--taxonomy", required=True, help="Path to taxonomy JSON")
    ap.add_argument("--dest", required=True, help="Destination root directory (creates Broad_Topic/Subsection/)")
    ap.add_argument("--out", help="Output directory for download_plan.csv & missing_by_section.html (defaults to <dest>/_download_logs)")
    ap.add_argument("--existing-manifest", help="Optional categorization_manifest.csv to skip DOIs already in collection")
    ap.add_argument("--plan-only", action="store_true", help="Classify and build download plan without downloading PDFs")
    ap.add_argument("--delay", type=float, default=3.0, help="Polite delay in seconds between download requests (default: 3.0)")
    ap.add_argument("--limit", type=int, help="Optional max number of DOIs to process")
    args = ap.parse_args()

    out_dir = args.out or os.path.join(args.dest, "_download_logs")
    os.makedirs(args.dest, exist_ok=True)
    os.makedirs(out_dir, exist_ok=True)

    tax_cfg = json.load(open(args.taxonomy, encoding="utf-8"))
    compiled_tax = compile_taxonomy(tax_cfg)

    existing_dois = set()
    if args.existing_manifest and os.path.exists(args.existing_manifest):
        for r in csv.DictReader(open(args.existing_manifest, encoding="utf-8")):
            d = norm_doi(r.get("doi", ""))
            if d and d != "null":
                existing_dois.add(d)

    items = load_input_dois(args.dois, args.export)
    doi_list = sorted(items.keys())
    if args.limit:
        doi_list = doi_list[:args.limit]

    oa = fetch_openalex_works(doi_list)
    els_key = os.environ.get("ELSEVIER_API_KEY")
    wiley_key = os.environ.get("WILEY_TDM_TOKEN")

    rows = []
    for idx, d in enumerate(doi_list, 1):
        base = items[d]
        w = oa.get(d, {})
        title = w.get("title") or base.get("title") or ""
        year = w.get("year") or base.get("year") or "nd"
        author = w.get("first_author") or base.get("first_author") or "Unknown"
        abstract = w.get("abstract") or base.get("abstract") or ""
        oa_urls = w.get("oa_urls") or []

        cls = classify_paper(title, abstract, "", w.get("oa_topic", ""), compiled_tax, tax_cfg)
        fn = safe_filename(f"{author} - {year} - {title or d.replace('/', '_')}") + ".pdf"
        target_dir = os.path.join(args.dest, cls["broad_topic"], cls["subsection"])
        target_path = os.path.join(target_dir, fn)

        status = "planned"
        route_used = ""
        if d in existing_dois or os.path.exists(target_path):
            status = "already_present"
        elif not args.plan_only:
            os.makedirs(target_dir, exist_ok=True)
            for route_name, url, hdrs in legal_routes(d, oa_urls, els_key, wiley_key):
                data = http_get_pdf(url, hdrs)
                if data:
                    with open(target_path, "wb") as f:
                        f.write(data)
                    status = "downloaded"
                    route_used = route_name
                    break
                time.sleep(0.5)
            if status != "downloaded":
                status = "manual_needed"
            print(f"[{idx}/{len(doi_list)}] {status:15s} ({route_used or '-'}) -> {cls['broad_topic']}/{cls['subsection']}/{fn[:60]}", flush=True)
            time.sleep(args.delay)

        rows.append({
            "doi": d,
            "first_author": author,
            "year": year,
            "title": title,
            "broad_topic": cls["broad_topic"],
            "subsection": cls["subsection"],
            "confidence": cls["confidence"],
            "oa_pdf_available": "yes" if oa_urls else "no",
            "download_status": status,
            "route": route_used,
            "target_filename": fn,
            "target_path": target_path,
        })

    plan_csv = os.path.join(out_dir, "download_plan.csv")
    if rows:
        with open(plan_csv, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)

    missing_html = os.path.join(out_dir, "missing_by_section.html")
    render_missing_html(rows, missing_html)

    summary = {
        "total_dois": len(rows),
        "status_counts": dict(Counter(r["download_status"] for r in rows)),
        "oa_pdf_available": sum(1 for r in rows if r["oa_pdf_available"] == "yes"),
        "by_broad_topic": dict(sorted(Counter(r["broad_topic"] for r in rows).items())),
        "plan_csv": plan_csv,
        "missing_html": missing_html,
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
