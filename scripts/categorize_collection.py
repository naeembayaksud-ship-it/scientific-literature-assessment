"""Systematic paper-collection audit & two-level categorization (Broad Topic -> Subsection).

Scans a folder of PDFs, deduplicates by SHA-256, matches optional RIS/BibTeX/corpus metadata,
extracts first-page text & DOIs via PyMuPDF (if installed, cached), optionally enriches abstracts
from OpenAlex and checks retraction/correction status via integrity_check.py, scores every paper
against a transparent JSON taxonomy (Broad Topic -> Subsection), and produces:
  - categorization_manifest.csv  (editable before applying)
  - categorization_report.html   (interactive visual dashboard)
  - summary.json                 (machine-readable counts)

Safe dry-run by default (no files moved or renamed). Use --apply copy|move|rename to execute
from the generated (or manually edited) manifest, and --undo <applied_log.csv> to reverse moves/renames.

Usage:
  py -3.11 -I categorize_collection.py --pdf-dir DIR --taxonomy taxonomy.json --out OUT_DIR
      [--export file.ris|file.bib ...] [--corpus corpus_index.csv]
      [--recursive] [--exclude-dir "Exported Items"]
      [--enrich] [--integrity] [--normalize-names]
      [--apply copy|move|rename --dest DEST_DIR]
      [--manifest edited_manifest.csv]
      [--undo applied_log.csv]
"""
import sys as _s
_s.stdout.reconfigure(encoding="utf-8", errors="replace")

import argparse
import csv
import hashlib
import html
import json
import os
import re
import shutil
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from integrity_check import check_many  # noqa: E402
except Exception:
    check_many = None

try:
    import pymupdf  # optional: extracts first-page text & DOI from PDFs
except Exception:
    pymupdf = None


DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
STD_NAME_RE = re.compile(r"^(.+?)\s*-\s*((?:19|20)\d{2})\s*-\s*(.+)$")


def norm_title(t):
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def norm_doi(d):
    d = (d or "").strip().lower()
    d = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", d).strip()
    return d.rstrip(".,;)]}")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def safe_filename(name, max_len=130):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", name)
    name = re.sub(r"\s+", " ", name).strip(" .")
    if len(name) > max_len:
        name = name[:max_len].rstrip(" .-_")
    return name or "untitled"


def parse_ris(path):
    rec, recs = {}, []
    with open(path, encoding="utf-8-sig", errors="replace") as f:
        for line in f:
            m = re.match(r"^([A-Z][A-Z0-9])  - ?(.*)$", line.rstrip("\r\n"))
            if not m:
                continue
            k, v = m.groups()
            if k == "ER":
                recs.append(rec)
                rec = {}
            elif k == "AU":
                rec.setdefault("authors", []).append(v)
            elif k == "AB":
                rec["AB"] = (rec.get("AB", "") + " " + v).strip()
            else:
                rec.setdefault(k, v)
    out = []
    for r in recs:
        out.append({
            "doi": norm_doi(r.get("DO", "")),
            "title": (r.get("TI") or r.get("T1") or "").strip(),
            "year": (r.get("PY") or r.get("Y1") or "")[:4],
            "first_author": (r.get("authors") or [""])[0].split(",")[0].strip(),
            "abstract": r.get("AB", ""),
            "venue": r.get("T2") or r.get("JO") or "",
        })
    return out


def parse_bib(path):
    s = open(path, encoding="utf-8", errors="replace").read()
    recs = []
    for e in re.split(r"\n(?=@\w+\s*\{)", s):
        if not e.lstrip().startswith("@"):
            continue
        f = {k.lower(): v for k, v in re.findall(r"(\w+)\s*=\s*[{\"](.*?)[}\"],?\s*\n", e, re.S)}
        clean = lambda x: re.sub(r"[{}\\]", "", x or "").strip()
        au = clean((f.get("author") or "").split(" and ")[0])
        if "," in au:
            au = au.split(",")[0].strip()
        recs.append({
            "doi": norm_doi(clean(f.get("doi"))),
            "title": clean(f.get("title")),
            "year": clean(f.get("year"))[:4],
            "first_author": au,
            "abstract": clean(f.get("abstract")),
            "venue": clean(f.get("journal") or f.get("booktitle")),
        })
    return recs


def load_reference_metadata(export_paths, corpus_path):
    by_doi, by_title = {}, {}

    def add_rec(r):
        d = norm_doi(r.get("doi", ""))
        nt = norm_title(r.get("title", ""))
        if d:
            by_doi.setdefault(d, r)
        if nt:
            by_title.setdefault(nt[:65], r)

    for p in export_paths or []:
        if not os.path.exists(p):
            continue
        recs = parse_ris(p) if p.lower().endswith(".ris") else parse_bib(p)
        for r in recs:
            add_rec(r)

    if corpus_path and os.path.exists(corpus_path):
        with open(corpus_path, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                add_rec({
                    "doi": "" if r.get("doi") == "null" else r.get("doi", ""),
                    "title": r.get("title", ""),
                    "year": r.get("year", ""),
                    "first_author": (r.get("first_author") or "").split(",")[0].strip(),
                    "abstract": r.get("abstract", ""),
                    "venue": r.get("venue", ""),
                })
    return by_doi, by_title


def extract_pdf_snippet(pdf_path, max_pages=2):
    """Extract DOI, candidate title, and first-2-page text via PyMuPDF if available."""
    if pymupdf is None:
        return {"doi": "", "snippet": "", "pages": 0, "error": "pymupdf_unavailable"}
    try:
        doc = pymupdf.open(pdf_path)
        n_pages = len(doc)
        chunks = []
        for i in range(min(max_pages, n_pages)):
            chunks.append(doc[i].get_text("text") or "")
        meta_title = (doc.metadata or {}).get("title") or ""
        doc.close()
        text = "\n".join(chunks)
        text_clean = re.sub(r"\s+", " ", text).strip()
        dois = [norm_doi(m) for m in DOI_RE.findall(text[:4000])]
        # Filter out obvious non-paper DOIs (like crossmark/elsevier license boilerplate)
        doi = next((d for d in dois if not d.startswith(("10.13039/", "10.17632/"))), dois[0] if dois else "")
        return {
            "doi": doi,
            "meta_title": meta_title.strip(),
            "snippet": text_clean[:3500],
            "pages": n_pages,
            "error": "",
        }
    except Exception as e:
        return {"doi": "", "meta_title": "", "snippet": "", "pages": 0, "error": str(e)[:120]}


def fetch_openalex_batch(dois):
    if not dois:
        return {}
    flt = "doi:" + "|".join(dois)
    url = (
        "https://api.openalex.org/works?per-page=50"
        "&select=doi,title,publication_year,authorships,abstract_inverted_index,primary_topic"
        "&filter=" + urllib.parse.quote(flt, safe=":|/")
    )
    for k in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "scientific-literature-assessment/1.3"})
            with urllib.request.urlopen(req, timeout=45) as resp:
                data = json.load(resp)
            out = {}
            for w in data.get("results", []):
                d = norm_doi(w.get("doi") or "")
                inv = w.get("abstract_inverted_index") or {}
                words = sorted((p, t) for t, ps in inv.items() for p in ps)
                au = ""
                if w.get("authorships"):
                    dn = (w["authorships"][0].get("author") or {}).get("display_name") or ""
                    au = dn.split()[-1] if dn else ""
                out[d] = {
                    "doi": d,
                    "title": w.get("title") or "",
                    "year": str(w.get("publication_year") or ""),
                    "first_author": au,
                    "abstract": " ".join(t for _, t in words),
                    "topic": ((w.get("primary_topic") or {}).get("display_name") or ""),
                }
            return out
        except Exception:
            time.sleep(2 * (k + 1))
    return {}


def compile_taxonomy(tax):
    compiled = []
    for t in tax["topics"]:
        t_terms = [(re.compile(rx, re.I), w, rx) for rx, w in t.get("terms", {}).items()]
        t_neg = [(re.compile(rx, re.I), w, rx) for rx, w in t.get("negative_terms", {}).items()]
        subs = []
        for s in t.get("subsections", []):
            s_terms = [(re.compile(rx, re.I), w, rx) for rx, w in s.get("terms", {}).items()]
            subs.append({"id": s["id"], "label": s["label"], "terms": s_terms})
        compiled.append({
            "id": t["id"],
            "label": t["label"],
            "terms": t_terms,
            "neg": t_neg,
            "subsections": subs,
        })
    return compiled


def score_terms(term_list, title_text, body_text):
    total = 0.0
    hits = []
    for rx, w, label in term_list:
        in_title = bool(rx.search(title_text))
        in_body = bool(rx.search(body_text))
        if in_title:
            pts = w * 3.0 if w > 0 else w * 1.5
            total += pts
            hits.append((pts, f"T:{label[:28]}"))
        elif in_body:
            pts = float(w)
            total += pts
            hits.append((pts, f"B:{label[:28]}"))
    return total, hits


def classify_paper(title, abstract, snippet, oa_topic, compiled_tax, tax_cfg):
    title_text = (title or "").strip()
    body_text = f"{abstract or ''} {snippet or ''}".strip()

    topic_results = []
    for t in compiled_tax:
        t_base, t_hits = score_terms(t["terms"], title_text, body_text)
        neg_score, neg_hits = score_terms(t["neg"], title_text, body_text)
        best_sub = None
        best_sub_score = -1.0
        best_sub_hits = []
        for s in t["subsections"]:
            s_sc, s_hits = score_terms(s["terms"], title_text, body_text)
            if s_sc > best_sub_score:
                best_sub_score = s_sc
                best_sub = s
                best_sub_hits = s_hits
        combined = t_base + neg_score + max(0.0, best_sub_score)
        topic_results.append({
            "topic_id": t["id"],
            "topic_label": t["label"],
            "sub_id": best_sub["id"] if best_sub and best_sub_score > 0 else f"{t['id'][:2]}_General",
            "sub_label": best_sub["label"] if best_sub and best_sub_score > 0 else "General",
            "topic_score": round(combined, 1),
            "sub_score": round(max(0.0, best_sub_score), 1),
            "hits": sorted(t_hits + best_sub_hits + neg_hits, key=lambda x: -x[0])[:6],
        })

    topic_results.sort(key=lambda x: (-x["topic_score"], -x["sub_score"]))
    best = topic_results[0]
    min_sc = tax_cfg.get("min_topic_score", 4)
    high_sc = tax_cfg.get("high_confidence_score", 10)
    med_sc = tax_cfg.get("medium_confidence_score", 6)

    if best["topic_score"] < min_sc:
        return {
            "broad_topic": tax_cfg.get("unassigned_topic", "99_Uncategorized_Needs_Review"),
            "subsection": tax_cfg.get("unassigned_subsection", "99a_Unassigned"),
            "secondary_topic": "null",
            "topic_score": best["topic_score"],
            "sub_score": best["sub_score"],
            "confidence": "unassigned",
            "matched_terms": "; ".join(f"{h[1]}({h[0]:+.1f})" for h in best["hits"]) or "none",
        }

    sec = "null"
    if len(topic_results) > 1:
        second = topic_results[1]
        if second["topic_score"] >= min_sc and second["topic_score"] >= 0.65 * best["topic_score"]:
            sec = f"{second['topic_id']} ({second['topic_score']})"

    if best["topic_score"] >= high_sc and best["sub_score"] > 0:
        conf = "high"
    elif best["topic_score"] >= med_sc:
        conf = "medium"
    else:
        conf = "low"

    return {
        "broad_topic": best["topic_id"],
        "subsection": best["sub_id"],
        "secondary_topic": sec,
        "topic_score": best["topic_score"],
        "sub_score": best["sub_score"],
        "confidence": conf,
        "matched_terms": "; ".join(f"{h[1]}({h[0]:+.1f})" for h in best["hits"]),
    }


def render_html_report(rows, summary, out_html, tax_name):
    by_topic = defaultdict(lambda: defaultdict(list))
    for r in rows:
        by_topic[r["broad_topic"]][r["subsection"]].append(r)

    topic_cards = []
    for t_id in sorted(by_topic):
        subs = by_topic[t_id]
        t_cnt = sum(len(v) for v in subs.values())
        sub_rows = "".join(
            f'<div class="sub-row"><span>{html.escape(s_id)}</span><span class="pill">{len(items)}</span></div>'
            for s_id, items in sorted(subs.items())
        )
        topic_cards.append(
            f'<div class="topic-card"><div class="topic-hdr"><strong>{html.escape(t_id)}</strong>'
            f'<span class="pill pill-main">{t_cnt}</span></div>{sub_rows}</div>'
        )

    topic_opts = "".join(f'<option value="{html.escape(t)}">{html.escape(t)}</option>' for t in sorted(by_topic))

    table_rows = []
    for r in rows:
        flags = []
        if r["duplicate_of"] != "null":
            flags.append('<span class="badge b-dup">DUPLICATE</span>')
        if r["cryptic_filename"] == "yes":
            flags.append('<span class="badge b-warn">CRYPTIC NAME</span>')
        if r["integrity_status"] in ("retracted", "expression of concern", "correction"):
            cls = "b-err" if r["integrity_status"] == "retracted" else "b-warn"
            flags.append(f'<span class="badge {cls}">{html.escape(r["integrity_status"].upper())}</span>')
        conf_cls = {"high": "c-high", "medium": "c-med", "low": "c-low", "unassigned": "c-un"}.get(r["confidence"], "c-low")
        sec_html = f'<br><span class="sec">2nd: {html.escape(r["secondary_topic"])}</span>' if r["secondary_topic"] != "null" else ""
        table_rows.append(
            f'<tr data-topic="{html.escape(r["broad_topic"])}" data-conf="{html.escape(r["confidence"])}" '
            f'data-dup="{"yes" if r["duplicate_of"] != "null" else "no"}" data-cryptic="{html.escape(r["cryptic_filename"])}">'
            f'<td><code>{html.escape(r["paper_id"])}</code></td>'
            f'<td><strong>{html.escape(r["broad_topic"])}</strong><br><span class="muted">{html.escape(r["subsection"])}</span>'
            f'{sec_html}</td>'
            f'<td><span class="badge {conf_cls}">{html.escape(r["confidence"])} ({r["topic_score"]})</span></td>'
            f'<td><div>{html.escape(r["title"] or r["original_filename"])}</div>'
            f'<div class="muted">{html.escape(r["first_author"])} ({html.escape(r["year"])}) · DOI: {html.escape(r["doi"])}</div>'
            f'<div class="muted">File: <code>{html.escape(r["original_filename"])}</code> {" ".join(flags)}</div></td>'
            f'<td class="terms">{html.escape(r["matched_terms"])}</td>'
            f'</tr>'
        )

    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Paper Collection Categorization — {html.escape(tax_name)}</title>
<style>
body{{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;margin:0;background:#f6f8fa;color:#1f2328}}
header{{background:#0f172a;color:#fff;padding:20px 28px}}
header h1{{margin:0 0 6px;font-size:20px}}
header p{{margin:0;color:#cbd5e1;font-size:13px}}
main{{max-width:1400px;margin:20px auto;padding:0 20px 40px}}
.kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin-bottom:20px}}
.kpi{{background:#fff;border:1px solid #d0d7de;border-radius:8px;padding:14px}}
.kpi .val{{font-size:24px;font-weight:700;color:#0f172a}}
.kpi .lbl{{font-size:12px;color:#57606a;margin-top:2px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(310px,1fr));gap:12px;margin-bottom:24px}}
.topic-card{{background:#fff;border:1px solid #d0d7de;border-radius:8px;padding:12px 14px}}
.topic-hdr{{display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #eaeef2;padding-bottom:8px;margin-bottom:8px;font-size:13px}}
.sub-row{{display:flex;justify-content:space-between;font-size:12px;padding:3px 0;color:#334155}}
.pill{{background:#e2e8f0;color:#0f172a;border-radius:999px;padding:1px 8px;font-size:11px;font-weight:600}}
.pill-main{{background:#1d4ed8;color:#fff}}
.controls{{display:flex;flex-wrap:wrap;gap:10px;margin-bottom:14px;background:#fff;padding:12px;border:1px solid #d0d7de;border-radius:8px}}
.controls input,.controls select{{padding:6px 10px;border:1px solid #cbd5e1;border-radius:6px;font-size:13px}}
table{{width:100%;border-collapse:collapse;background:#fff;border:1px solid #d0d7de;border-radius:8px;overflow:hidden;font-size:13px}}
th,td{{text-align:left;padding:9px 10px;border-bottom:1px solid #eaeef2;vertical-align:top}}
th{{background:#f1f5f9;font-weight:600;position:sticky;top:0}}
.muted{{color:#64748b;font-size:11.5px;margin-top:2px}}
.sec{{color:#7c3aed;font-size:11px}}
.terms{{font-size:11.5px;color:#475569;max-width:260px;word-break:break-word}}
.badge{{display:inline-block;padding:2px 7px;border-radius:999px;font-size:11px;font-weight:600}}
.c-high{{background:#dcfce7;color:#166534}}
.c-med{{background:#fef9c3;color:#854d0e}}
.c-low{{background:#ffedd5;color:#9a3412}}
.c-un{{background:#fee2e2;color:#991b1b}}
.b-dup{{background:#ede9fe;color:#5b21b6}}
.b-warn{{background:#fef3c7;color:#92400e}}
.b-err{{background:#fee2e2;color:#991b1b}}
code{{background:#f1f5f9;padding:1px 4px;border-radius:4px;font-size:11.5px}}
</style></head><body>
<header>
  <h1>Systematic Paper Collection Categorization ({html.escape(tax_name)})</h1>
  <p>Broad Topic &rarr; Subsection dry-run audit &bull; Edit <code>categorization_manifest.csv</code> if needed, then run with <code>--apply copy|move|rename</code>.</p>
</header>
<main>
  <div class="kpis">
    <div class="kpi"><div class="val">{summary["total_pdfs"]}</div><div class="lbl">Total PDFs Scanned</div></div>
    <div class="kpi"><div class="val">{summary["confidence"].get("high", 0)}</div><div class="lbl">High Confidence</div></div>
    <div class="kpi"><div class="val">{summary["confidence"].get("medium", 0)}</div><div class="lbl">Medium Confidence</div></div>
    <div class="kpi"><div class="val">{summary["confidence"].get("low", 0) + summary["confidence"].get("unassigned", 0)}</div><div class="lbl">Low / Unassigned</div></div>
    <div class="kpi"><div class="val">{summary["exact_duplicates"]}</div><div class="lbl">Exact Duplicates</div></div>
    <div class="kpi"><div class="val">{summary["cryptic_filenames"]}</div><div class="lbl">Cryptic Filenames</div></div>
  </div>
  <div class="grid">{"".join(topic_cards)}</div>
  <div class="controls">
    <input id="q" type="search" placeholder="Search title, author, DOI, filename, terms..." style="flex:1;min-width:240px">
    <select id="fTopic"><option value="">All Broad Topics</option>{topic_opts}</select>
    <select id="fConf"><option value="">All Confidence</option><option value="high">high</option><option value="medium">medium</option><option value="low">low</option><option value="unassigned">unassigned</option></select>
    <select id="fFlag"><option value="">All Flags</option><option value="dup">Duplicates only</option><option value="cryptic">Cryptic filenames only</option></select>
    <span id="shown" style="align-self:center;font-size:12px;color:#475569"></span>
  </div>
  <table>
    <thead><tr><th>ID</th><th>Broad Topic / Subsection</th><th>Confidence</th><th>Paper &amp; File</th><th>Matched Terms</th></tr></thead>
    <tbody id="tb">{"".join(table_rows)}</tbody>
  </table>
</main>
<script>
const q=document.getElementById('q'), ft=document.getElementById('fTopic'), fc=document.getElementById('fConf'), ff=document.getElementById('fFlag'), tb=document.getElementById('tb'), sh=document.getElementById('shown');
function filt(){{
  const s=q.value.toLowerCase(), t=ft.value, c=fc.value, f=ff.value;
  let n=0, tot=tb.rows.length;
  for(const r of tb.rows){{
    let ok=true;
    if(t && r.dataset.topic!==t) ok=false;
    if(c && r.dataset.conf!==c) ok=false;
    if(f==='dup' && r.dataset.dup!=='yes') ok=false;
    if(f==='cryptic' && r.dataset.cryptic!=='yes') ok=false;
    if(s && !r.textContent.toLowerCase().includes(s)) ok=false;
    r.style.display=ok?'':'none';
    if(ok) n++;
  }}
  sh.textContent=`Showing ${{n}} / ${{tot}}`;
}}
[q,ft,fc,ff].forEach(el=>el.addEventListener('input',filt));
filt();
</script></body></html>"""
    with open(out_html, "w", encoding="utf-8") as f:
        f.write(page)


def apply_manifest(manifest_path, mode, dest_dir, out_dir):
    rows = list(csv.DictReader(open(manifest_path, encoding="utf-8")))
    log_path = os.path.join(out_dir, "applied_log.csv")
    log_rows = []
    done = skipped = 0
    for r in rows:
        src = r["source_path"]
        if not os.path.exists(src):
            skipped += 1
            continue
        if r.get("status") == "skip" or r.get("duplicate_of", "null") != "null":
            if r.get("duplicate_of", "null") != "null" and mode in ("copy", "move"):
                target = os.path.join(dest_dir, "_Duplicates", os.path.basename(src))
            else:
                skipped += 1
                continue
        elif mode in ("copy", "move"):
            target = os.path.join(dest_dir, r["broad_topic"], r["subsection"], r["proposed_filename"])
        elif mode == "rename":
            t_code = r["broad_topic"].split("_")[0]
            s_code = r["subsection"].split("_")[0]
            new_name = f"{t_code}_{s_code}__{r['proposed_filename']}"
            target = os.path.join(os.path.dirname(src), new_name)
        else:
            raise ValueError(f"Unknown apply mode: {mode}")

        os.makedirs(os.path.dirname(target), exist_ok=True)
        # Avoid silent overwrite if two distinct files collide on proposed_filename
        if os.path.abspath(src) != os.path.abspath(target) and os.path.exists(target):
            base, ext = os.path.splitext(target)
            target = f"{base}_{r['paper_id']}{ext}"

        if os.path.abspath(src) == os.path.abspath(target):
            skipped += 1
            continue

        if mode == "copy":
            shutil.copy2(src, target)
        else:
            shutil.move(src, target)
        log_rows.append({"paper_id": r["paper_id"], "mode": mode, "src": src, "dst": target})
        done += 1

    with open(log_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["paper_id", "mode", "src", "dst"])
        w.writeheader()
        w.writerows(log_rows)
    print(json.dumps({"applied_mode": mode, "processed": done, "skipped": skipped, "log": log_path}, indent=2))


def undo_apply(log_path):
    rows = list(csv.DictReader(open(log_path, encoding="utf-8")))
    restored = 0
    for r in reversed(rows):
        if r["mode"] in ("move", "rename") and os.path.exists(r["dst"]) and not os.path.exists(r["src"]):
            os.makedirs(os.path.dirname(r["src"]), exist_ok=True)
            shutil.move(r["dst"], r["src"])
            restored += 1
    print(json.dumps({"undo_log": log_path, "restored": restored}, indent=2))


def main():
    ap = argparse.ArgumentParser(description="Systematic paper-collection audit & two-level categorization.")
    ap.add_argument("--pdf-dir", help="Directory containing PDFs to categorize")
    ap.add_argument("--taxonomy", help="Path to taxonomy JSON file")
    ap.add_argument("--out", help="Output directory for manifest, caches, and HTML report")
    ap.add_argument("--export", action="append", default=[], help="Optional RIS or BibTeX file(s) for metadata")
    ap.add_argument("--corpus", help="Optional corpus_index.csv from corpus_pipeline.py")
    ap.add_argument("--recursive", action="store_true", help="Scan subdirectories recursively")
    ap.add_argument("--exclude-dir", action="append", default=["Exported Items", "_Duplicates"], help="Subdirectory names to skip")
    ap.add_argument("--enrich", action="store_true", help="Fetch missing abstracts/titles from OpenAlex (cached)")
    ap.add_argument("--integrity", action="store_true", help="Check retraction/correction status via integrity_check.py (cached)")
    ap.add_argument("--normalize-names", action="store_true", help="Propose cleaned Author - Year - Title.pdf for cryptic filenames")
    ap.add_argument("--apply", choices=["copy", "move", "rename"], help="Execute organization from manifest (omit for dry-run)")
    ap.add_argument("--dest", help="Destination root directory for --apply copy|move")
    ap.add_argument("--manifest", help="Existing/edited categorization_manifest.csv to apply directly")
    ap.add_argument("--undo", help="Reverse a previous --apply move|rename using applied_log.csv")
    args = ap.parse_args()

    if args.undo:
        undo_apply(args.undo)
        return

    if args.manifest and args.apply:
        out_dir = args.out or os.path.dirname(os.path.abspath(args.manifest))
        dest = args.dest or (args.pdf_dir or out_dir)
        apply_manifest(args.manifest, args.apply, dest, out_dir)
        return

    if not (args.pdf_dir and args.taxonomy and args.out):
        ap.error("--pdf-dir, --taxonomy, and --out are required (unless using --undo or --manifest with --apply).")

    os.makedirs(args.out, exist_ok=True)
    tax_cfg = json.load(open(args.taxonomy, encoding="utf-8"))
    compiled_tax = compile_taxonomy(tax_cfg)
    by_doi, by_title = load_reference_metadata(args.export, args.corpus)

    # Collect PDF files
    pdf_paths = []
    if args.recursive:
        for root, dirs, files in os.walk(args.pdf_dir):
            dirs[:] = [d for d in dirs if d not in args.exclude_dir]
            for fn in sorted(files):
                if fn.lower().endswith(".pdf"):
                    pdf_paths.append(os.path.join(root, fn))
    else:
        for fn in sorted(os.listdir(args.pdf_dir)):
            full = os.path.join(args.pdf_dir, fn)
            if os.path.isfile(full) and fn.lower().endswith(".pdf"):
                pdf_paths.append(full)

    # Load PDF text cache
    pdf_cache_p = os.path.join(args.out, "pdf_text_cache.jsonl")
    pdf_cache = {}
    if os.path.exists(pdf_cache_p):
        for line in open(pdf_cache_p, encoding="utf-8"):
            j = json.loads(line)
            pdf_cache[j["sha256"]] = j

    # Pass 1: Hash, deduplicate, match metadata, extract PDF snippets
    records = []
    seen_sha = {}
    new_pdf_cache = []
    for idx, p in enumerate(pdf_paths, 1):
        pid = f"C{idx:04d}"
        fn = os.path.basename(p)
        stem = fn[:-4]
        digest = sha256_file(p)
        dup_of = seen_sha.get(digest, "null")
        if dup_of == "null":
            seen_sha[digest] = pid

        m_std = STD_NAME_RE.match(stem)
        cryptic = "no" if m_std else "yes"
        fn_author = m_std.group(1).strip() if m_std else ""
        fn_year = m_std.group(2).strip() if m_std else ""
        fn_title = m_std.group(3).strip() if m_std else stem

        if digest in pdf_cache:
            snip = pdf_cache[digest]
        else:
            snip = extract_pdf_snippet(p)
            snip["sha256"] = digest
            pdf_cache[digest] = snip
            new_pdf_cache.append(snip)

        # Match metadata by DOI first, then normalized title
        ref = None
        if snip.get("doi") and snip["doi"] in by_doi:
            ref = by_doi[snip["doi"]]
        else:
            nt = norm_title(fn_title)[:65]
            if nt and nt in by_title:
                ref = by_title[nt]
            elif nt:
                ref = next((v for k, v in by_title.items() if k and (k.startswith(nt[:45]) or nt.startswith(k[:45]))), None)

        doi = (ref or {}).get("doi") or snip.get("doi") or "null"
        title = (ref or {}).get("title") or (fn_title if m_std else "") or snip.get("meta_title") or fn_title
        year = (ref or {}).get("year") or fn_year or ""
        first_author = (ref or {}).get("first_author") or fn_author or ""
        abstract = (ref or {}).get("abstract") or ""
        records.append({
            "paper_id": pid,
            "source_path": os.path.abspath(p),
            "original_filename": fn,
            "sha256": digest[:16],
            "duplicate_of": dup_of,
            "cryptic_filename": cryptic,
            "doi": doi or "null",
            "year": year,
            "first_author": first_author,
            "title": title,
            "abstract": abstract,
            "oa_topic": "",
            "snippet": snip.get("snippet", ""),
            "integrity_status": "not verified",
        })

    if new_pdf_cache:
        with open(pdf_cache_p, "a", encoding="utf-8") as cf:
            for item in new_pdf_cache:
                cf.write(json.dumps(item, ensure_ascii=False) + "\n")

    # Optional OpenAlex enrichment
    if args.enrich:
        oa_cache_p = os.path.join(args.out, "abstracts_cache.jsonl")
        oa_cache = {}
        if os.path.exists(oa_cache_p):
            for line in open(oa_cache_p, encoding="utf-8"):
                j = json.loads(line)
                oa_cache[j["doi"]] = j
        todo = sorted({r["doi"] for r in records if r["doi"] != "null" and r["doi"] not in oa_cache})
        if todo:
            with open(oa_cache_p, "a", encoding="utf-8") as cf:
                for i in range(0, len(todo), 50):
                    chunk = todo[i:i + 50]
                    res = fetch_openalex_batch(chunk)
                    for d in chunk:
                        entry = res.get(d, {"doi": d, "title": "", "year": "", "first_author": "", "abstract": "", "topic": ""})
                        cf.write(json.dumps(entry, ensure_ascii=False) + "\n")
                        oa_cache[d] = entry
                    time.sleep(0.4)
        for r in records:
            c = oa_cache.get(r["doi"])
            if c:
                if c.get("abstract") and not r["abstract"]:
                    r["abstract"] = c["abstract"]
                if c.get("topic"):
                    r["oa_topic"] = c["topic"]
                if r["cryptic_filename"] == "yes" and c.get("title"):
                    r["title"] = c["title"]
                if not r["year"] and c.get("year"):
                    r["year"] = c["year"]
                if not r["first_author"] and c.get("first_author"):
                    r["first_author"] = c["first_author"]

    # Optional integrity check
    if args.integrity and check_many is not None:
        ic_cache_p = os.path.join(args.out, "integrity_cache.jsonl")
        ic_cache = {}
        if os.path.exists(ic_cache_p):
            for line in open(ic_cache_p, encoding="utf-8"):
                j = json.loads(line)
                ic_cache[j["doi"]] = j
        todo = sorted({r["doi"] for r in records if r["doi"] != "null" and r["doi"] not in ic_cache})
        if todo:
            with open(ic_cache_p, "a", encoding="utf-8") as cf:
                for i in range(0, len(todo), 50):
                    chunk = todo[i:i + 50]
                    for d, j in zip(chunk, check_many(chunk)):
                        cf.write(json.dumps(j, ensure_ascii=False) + "\n")
                        ic_cache[d] = j
                    time.sleep(0.8)
        for r in records:
            j = ic_cache.get(r["doi"])
            if j:
                r["integrity_status"] = j.get("integrity_status", "not verified")

    # Pass 2: Categorize each paper
    manifest_rows = []
    for r in records:
        cls = classify_paper(r["title"], r["abstract"], r["snippet"], r["oa_topic"], compiled_tax, tax_cfg)
        proposed_fn = r["original_filename"]
        if args.normalize_names and r["cryptic_filename"] == "yes" and r["title"]:
            au = r["first_author"] or "Unknown"
            yr = r["year"] or "nd"
            proposed_fn = safe_filename(f"{au} - {yr} - {r['title']}") + ".pdf"
        proposed_rel = os.path.join(cls["broad_topic"], cls["subsection"], proposed_fn)
        manifest_rows.append({
            "paper_id": r["paper_id"],
            "source_path": r["source_path"],
            "original_filename": r["original_filename"],
            "sha256": r["sha256"],
            "duplicate_of": r["duplicate_of"],
            "cryptic_filename": r["cryptic_filename"],
            "doi": r["doi"],
            "year": r["year"],
            "first_author": r["first_author"],
            "title": r["title"],
            "integrity_status": r["integrity_status"],
            "broad_topic": cls["broad_topic"],
            "subsection": cls["subsection"],
            "secondary_topic": cls["secondary_topic"],
            "topic_score": cls["topic_score"],
            "sub_score": cls["sub_score"],
            "confidence": cls["confidence"],
            "matched_terms": cls["matched_terms"],
            "proposed_filename": proposed_fn,
            "proposed_rel_path": proposed_rel,
            "status": "dry_run",
        })

    manifest_p = os.path.join(args.out, "categorization_manifest.csv")
    fieldnames = list(manifest_rows[0].keys()) if manifest_rows else []
    with open(manifest_p, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(manifest_rows)

    summary = {
        "taxonomy": tax_cfg.get("name", "custom"),
        "total_pdfs": len(manifest_rows),
        "exact_duplicates": sum(1 for r in manifest_rows if r["duplicate_of"] != "null"),
        "cryptic_filenames": sum(1 for r in manifest_rows if r["cryptic_filename"] == "yes"),
        "with_doi": sum(1 for r in manifest_rows if r["doi"] != "null"),
        "confidence": dict(Counter(r["confidence"] for r in manifest_rows)),
        "integrity": dict(Counter(r["integrity_status"] for r in manifest_rows)),
        "broad_topics": dict(sorted(Counter(r["broad_topic"] for r in manifest_rows).items())),
        "subsections": dict(sorted(Counter(f"{r['broad_topic']}/{r['subsection']}" for r in manifest_rows).items())),
    }
    with open(os.path.join(args.out, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)

    report_p = os.path.join(args.out, "categorization_report.html")
    render_html_report(manifest_rows, summary, report_p, tax_cfg.get("name", "custom"))
    print(json.dumps(summary, indent=2))

    if args.apply:
        dest = args.dest or args.pdf_dir
        apply_manifest(manifest_p, args.apply, dest, args.out)


if __name__ == "__main__":
    main()
