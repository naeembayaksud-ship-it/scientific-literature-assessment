"""Render the assessment CSV tables into one self-contained, scannable HTML report (and optional PDF).
Usage: python3 render_report.py <assessment_dir> [--pdf] [--title "Custom Title"]
Writes <assessment_dir>/assessment_report.html (+ .pdf). Reads only the CSVs; adds nothing to the records.
"""
import csv, datetime, html, os, re, shutil, subprocess, sys
from collections import defaultdict

D = sys.argv[1]
TITLE = (
    sys.argv[sys.argv.index("--title") + 1]
    if "--title" in sys.argv and sys.argv.index("--title") + 1 < len(sys.argv)
    else "Scientific Literature Assessment Report"
)
RUBRIC = [
    "materials_synthesis", "experimental_characterization", "data_processing", "experimental_design",
    "scientific_originality", "quantitative_reasoning", "physical_mechanistic_understanding",
    "mathematical_modelling", "scientific_rigor", "scientific_judgment", "scientific_correctness", "reproducibility",
]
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
cited_refs = load("cited_references")
iss_by, ev_by = defaultdict(list), defaultdict(list)
for i in issues:
    iss_by[i["paper_id"]].append(i)
for x in ev:
    ev_by[x["paper_id"]].append(x)
cmap = {c["contribution_id"]: c for c in contrib}


def pill(text, kind):
    return f'<span class="pill {kind}">{e(text)}</span>'


def rec_kind(r):
    r = (r or "").lower()
    if "exclu" in r or "do not" in r or "significant scientific problems" in r:
        return "bad"
    if "verif" in r or "limit" in r:
        return "warn"
    return "ok"


def integ_kind(s):
    s = (s or "").lower()
    return "bad" if "retract" in s else "warn" if ("concern" in s or "correction" in s or "not verified" in s) else "ok"


def parse_rubric_value(v):
    """Parse 'N / Grade — explanation', 'N / Grade (explanation)', or 'N/A / reason' into (score_or_None, grade, explanation)."""
    raw = (v or "").strip()
    if not raw:
        return None, "N/A", "Not recorded"
    if raw.upper().startswith("N/A"):
        rest = raw.split("/", 1)[1].strip() if "/" in raw else ""
        # Handle 'N/A / Not applicable (review)' or 'N/A / Not applicable — review'
        sm = re.match(r"^([^—–:;|(]+?)(?:\s*(?:—|–|-|:|;|\|)\s*(.+)|\s*\((.+)\))$", rest)
        if sm:
            return None, f"N/A · {sm.group(1).strip()}", (sm.group(2) or sm.group(3) or "").strip()
        return None, "N/A", rest or "Not applicable"
    n_str = raw.split("/")[0].strip()
    if not n_str.isdigit():
        return None, raw, ""
    n = max(0, min(10, int(n_str)))
    rest = raw.split("/", 1)[1].strip() if "/" in raw else ""
    sm = re.match(r"^([^—–:;|(]+?)(?:\s*(?:—|–|-|:|;|\|)\s*(.+)|\s*\((.+)\))$", rest)
    grade = (sm.group(1) if sm else rest).strip()
    expl = ((sm.group(2) or sm.group(3)) if sm else "").strip()
    return n, grade, expl


def rubric_row(label, v):
    n, grade, expl = parse_rubric_value(v)
    if n is None:
        return (
            f'<tr>'
            f'<th class="rub-cat">{e(label)}</th>'
            f'<td class="rub-sc"><span class="na-badge">{e(grade)}</span></td>'
            f'<td class="rub-why na">{e(expl or "Not applicable for this paper type.")}</td>'
            f'</tr>'
        )
    cls = "bar-hi" if n >= 7 else "bar-mid" if n >= 5 else "bar-lo"
    pill_cls = "ok" if n >= 7 else "warn" if n >= 5 else "bad"
    pct = n * 10
    expl_html = highlight_prose(expl) if expl else '<span class="na">No per-score explanation recorded.</span>'
    return (
        f'<tr>'
        f'<th class="rub-cat">{e(label)}</th>'
        f'<td class="rub-sc">'
        f'<div class="sc-row"><b class="sc-num">{n}/10</b>'
        f'<div class="bar-bg"><div class="bar-fg {cls}" style="width:{pct}%"></div></div>'
        f'<span class="pill {pill_cls} sc-pill">{e(grade)}</span></div></td>'
        f'<td class="rub-why">{expl_html}</td>'
        f'</tr>'
    )


def friendly_evidence(ev_status):
    s = (ev_status or "").strip()
    low = s.lower()
    mapping = [
        ("demonstrated error", "Confirmed error"),
        ("strongly supported concern", "Strong concern"),
        ("plausible unverified concern", "Needs verification"),
        ("ambiguous reporting", "Unclear reporting"),
        ("alternative interpretation", "Alternative explanation"),
    ]
    for k, label in mapping:
        if low.startswith(k):
            return label
    return s or "Recorded finding"


def friendly_verdict_badge(rec_text):
    r = (rec_text or "").lower()
    if r.startswith("do not cite") or "exclu" in r:
        return "Do Not Cite"
    if r.startswith("verify first"):
        return "Verify Before Citing"
    if r.startswith("cite with limitations"):
        return "Cite With Caution"
    if r.startswith("cite"):
        return "Safe to Cite"
    return re.split(r"\s*[-–—:;]\s*", rec_text or "", maxsplit=1)[0].strip() or "See Recommendation"


def parse_compact(summary):
    out = {}
    for line in (summary or "").splitlines():
        if ":" in line:
            k, _, v = line.partition(":")
            out[re.sub(r"\*", "", k).strip().lower()] = v.strip()
    return out


def split_citation_scope(cit_line):
    """Extract optional 'safe to cite for' vs 'do not cite for' from Citation line without inventing text."""
    m = re.search(r"cite\s+for\s+(.+?)(?:,?\s*not\s+(.+))?$", cit_line or "", re.I)
    if not m:
        return "", ""
    safe = m.group(1).strip(" .;")
    avoid = (m.group(2) or "").strip(" .;")
    return safe, avoid


def split_reasoning(text):
    """Separate 'Proposed correction:' into its own callout if present."""
    t = text or ""
    m = re.search(r"\bProposed correction:\s*", t, re.I)
    if not m:
        return t.strip(), ""
    return t[:m.start()].strip(), t[m.end():].strip()


_BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")

_LATEX_SYMS = {
    r"\eta": "η", r"\omega": "ω", r"\lambda": "λ", r"\alpha": "α", r"\beta": "β",
    r"\gamma": "γ", r"\delta": "δ", r"\Delta": "Δ", r"\tau": "τ", r"\sigma": "σ",
    r"\mu": "μ", r"\phi": "φ", r"\theta": "θ", r"\rho": "ρ", r"\epsilon": "ε",
    r"\varepsilon": "ε", r"\pi": "π", r"\nu": "ν", r"\kappa": "κ", r"\chi": "χ",
    r"\propto": "∝", r"\approx": "≈", r"\ge": "≥", r"\geq": "≥", r"\le": "≤",
    r"\leq": "≤", r"\pm": "±", r"\times": "×", r"\cdot": "·", r"\infty": "∞",
    r"\neq": "≠", r"\sim": "~", r"\circ": "°",
}


def _convert_latex_math(expr):
    """Convert a simple inline LaTeX math expression into clean offline HTML with symbols/sub/sup."""
    s = expr.strip()
    for k, v in _LATEX_SYMS.items():
        s = re.sub(re.escape(k) + r"(?![A-Za-z])", v, s)
    s = re.sub(r"\\text\{([^}]*)\}", r"\1", s)
    s = re.sub(r"\\mathrm\{([^}]*)\}", r"\1", s)
    # Escape remaining HTML before inserting <sub>/<sup>
    s = e(s)
    s = re.sub(r"_\{([^}]+)\}", r"<sub>\1</sub>", s)
    s = re.sub(r"\^\{([^}]+)\}", r"<sup>\1</sup>", s)
    s = re.sub(r"_([A-Za-z0-9]+)", r"<sub>\1</sub>", s)
    s = re.sub(r"\^([\-–−]?[A-Za-z0-9.]+)", r"<sup>\1</sup>", s)
    return s


def _format_plain_sci(segment):
    """Escape HTML and turn ASCII math/rheology shorthand into proper Unicode symbols + sub/sup."""
    s = e(segment)
    # Scientific notation like 9e-15 or 4.1e-15 -> 9 × 10<sup>−15</sup>
    s = re.sub(r"\b(\d+(?:\.\d+)?)[eE]([+\-−]?\d+)\b", lambda m: f"{m.group(1)} × 10<sup>{m.group(2).replace('-', '−')}</sup>", s)
    # Comparison & math operators (note: HTML-escaped >= is &gt;=, <= is &lt;=)
    s = s.replace("&gt;=", "≥").replace("&lt;=", "≤").replace("+-", "±")
    # Greek words / common rheology variables
    s = re.sub(r"\beta_?0\b", "η<sub>0</sub>", s)
    s = re.sub(r"\|\s*eta\*\s*\|", "|η*|", s)
    s = re.sub(r"\beta\*", "η*", s)
    s = re.sub(r"\bomega_([A-Za-z0-9]+)\b", r"ω<sub>\1</sub>", s)
    s = re.sub(r"\bomega\b", "ω", s)
    s = re.sub(r"\blambda_([A-Za-z0-9]+)\b", r"λ<sub>\1</sub>", s)
    s = re.sub(r"\blambda\b", "λ", s)
    s = re.sub(r"\balpha\b", "α", s)
    s = re.sub(r"\bbeta\b", "β", s)
    s = re.sub(r"\bgamma\b", "γ", s)
    s = re.sub(r"\bdelta\b", "δ", s)
    s = re.sub(r"\btau_([A-Za-z0-9]+)\b", r"τ<sub>\1</sub>", s)
    s = re.sub(r"\btau\b", "τ", s)
    s = re.sub(r"\bsigma\b", "σ", s)
    # Subscripted polymer/chemistry symbols
    s = re.sub(r"\bM([wncze])\b", r"M<sub>\1</sub>", s)
    s = re.sub(r"\bT([gvm])\b", r"T<sub>\1</sub>", s)
    s = re.sub(r"\bE([a])\b", r"E<sub>\1</sub>", s)
    s = re.sub(r"\bK([1-9])\b", r"K<sub>\1</sub>", s)
    s = re.sub(r"\blog10\b", "log<sub>10</sub>", s)
    s = re.sub(r"\bCO2\b", "CO<sub>2</sub>", s)
    s = re.sub(r"\bH2O\b", "H<sub>2</sub>O", s)
    # Exponents like ^3.6, ^0.84, ^-1 (including after closing </sub>)
    s = re.sub(r"\^([\-–−]?\d+(?:\.\d+)?)", lambda m: f"<sup>{m.group(1).replace('-', '−')}</sup>", s)
    # Clean s^-1 or Pa s2
    s = re.sub(r"\bPa\s*s2\b", "Pa·s<sup>2</sup>", s)
    return s


def _format_inline_sci(text):
    """Handle $...$ inline LaTeX spans and plain-text scientific notation."""
    if not text:
        return ""
    parts = []
    pos = 0
    for m in re.finditer(r"\$([^$]+)\$", text):
        parts.append(_format_plain_sci(text[pos:m.start()]))
        parts.append(_convert_latex_math(m.group(1)))
        pos = m.end()
    parts.append(_format_plain_sci(text[pos:]))
    return "".join(parts)


def highlight_prose(text):
    """Render **markdown bold** as <strong> and format scientific symbols / inline LaTeX cleanly."""
    if not text:
        return ""
    parts = []
    pos = 0
    for m in _BOLD_RE.finditer(text):
        parts.append(_format_inline_sci(text[pos:m.start()]))
        parts.append(f"<strong>{_format_inline_sci(m.group(1))}</strong>")
        pos = m.end()
    parts.append(_format_inline_sci(text[pos:]))
    return "".join(parts)


def ensure_sentence(s):
    s = (s or "").strip()
    if not s:
        return ""
    if s[-1] not in ".!?":
        s += "."
    return s


def build_human_narrative(obs, reason, cons, alt):
    """Combine observation, reasoning, consequence, and alternative into one natural, flowing human paragraph."""
    chunks = []
    if obs:
        chunks.append(ensure_sentence(obs))
    if reason:
        chunks.append(ensure_sentence(reason))
    if cons:
        c = ensure_sentence(cons)
        # Flow naturally into the impact sentence
        if not re.match(r"^(Because|As a result|Therefore|This means|Consequently|In practice|For citation)", c, re.I):
            c = "In practice, " + c[0].lower() + c[1:] if len(c) > 1 and not c[:2].isupper() else "In practice, " + c
        chunks.append(c)
    if alt and alt.strip().lower() not in ("none", "null", "n/a", "-"):
        a = ensure_sentence(alt)
        if not re.match(r"^(However|Alternatively|Note that|On the other hand)", a, re.I):
            a = "Alternatively, " + a[0].lower() + a[1:] if len(a) > 1 and not a[:2].isupper() else "Alternatively, " + a
        chunks.append(a)
    return highlight_prose(" ".join(chunks))


# Overview table rows
rows = []
for p in pubs:
    sev = defaultdict(int)
    for i in iss_by[p["paper_id"]]:
        sev[i["severity"]] += 1
    sevtxt = " ".join(pill(f"{sev[s]} {s}", "sev-" + s) for s in SEV if sev[s]) or "none"
    first_author = (p["authors"] or "").split(";")[0]
    rows.append(
        f'<tr><td><a class="id-link" href="#{e(p["paper_id"])}">{e(p["paper_id"])}</a></td>'
        f'<td><b>{e(first_author)}</b><br><small>{e(p["DOI"])}</small></td>'
        f'<td>{e(p["title"])}</td>'
        f'<td>{pill(p["integrity_status"], integ_kind(p["integrity_status"]))}</td>'
        f'<td>{pill(p["citation_recommendation"], rec_kind(p["citation_recommendation"]))}</td>'
        f'<td>{sevtxt}</td>'
        f'<td>{pill(p["human_status"], "warn" if p["human_status"] == "pending" else "ok")}</td></tr>'
    )

# Paper cards
cards = []
for p in pubs:
    pid = p["paper_id"]
    comp = parse_compact(p.get("summary", ""))
    rec_text = comp.get("recommendation", p.get("citation_recommendation", ""))
    verdict_head = friendly_verdict_badge(rec_text)
    verdict_cls = rec_kind(rec_text)
    safe_for, avoid_for = split_citation_scope(comp.get("citation", ""))

    its = sorted(iss_by[pid], key=lambda i: SEV.index(i["severity"]) if i["severity"] in SEV else 9)
    top3_html = ""
    if its:
        top3_items = []
        for i in its[:3]:
            iid = f'{pid}-{i["issue_id"]}'
            top3_items.append(
                f'<li><a href="#{e(iid)}">{pill(i["severity"], "sev-" + i["severity"])} '
                f'<b>{e(i["location"])}</b>: {highlight_prose(i["observation"])}</a></li>'
            )
        top3_html = f'<div class="top-issues"><div class="ti-label">Top {min(3, len(its))} key findings to know</div><ul>{"".join(top3_items)}</ul></div>'

    scope_boxes = ""
    if safe_for or avoid_for:
        scope_boxes = '<div class="scope-grid">'
        if safe_for:
            scope_boxes += f'<div class="scope-box scope-ok"><div class="sb-t">Safe to cite for</div><div>{highlight_prose(safe_for)}</div></div>'
        if avoid_for:
            scope_boxes += f'<div class="scope-box scope-bad"><div class="sb-t">Do NOT cite for</div><div>{highlight_prose(avoid_for)}</div></div>'
        scope_boxes += "</div>"

    verdict_banner = (
        f'<div class="verdict-banner vb-{verdict_cls}">'
        f'<div class="vb-head"><span class="vb-kicker">Bottom Line — Can I Cite This Paper?</span>'
        f'<span class="vb-badge vb-badge-{verdict_cls}">{e(verdict_head)}</span></div>'
        f'<div class="vb-rec">{highlight_prose(rec_text)}</div>'
        f'{scope_boxes}{top3_html}</div>'
    )

    compact_lines = ""
    for lbl, friendly in (("Quality", "Overall Quality"), ("Citation", "How to Cite"), ("Novelty", "What's New"), ("Recommendation", "Final Verdict")):
        val = comp.get(lbl.lower(), "")
        if val:
            compact_lines += f'<div class="cl"><b>{e(friendly)}</b><span>{highlight_prose(val)}</span></div>'

    rub = "".join(rubric_row(r.replace("_", " ").capitalize(), p.get(r)) for r in RUBRIC)
    meta_items = [
        ("Authors", "authors"), ("Dates", "dates"), ("Version", "version"), ("Source file", "source"),
        ("Full text", "full_text_status"), ("SI", "SI_status"), ("Visual inspection", "visual_status"),
        ("Classification", "classification"), ("Chemical system", "chemical_system"),
        ("Exchange mechanism", "exchange_mechanism"), ("Catalyst", "catalyst"), ("Assessment status", "assessment_status"),
        ("Integrity", "integrity_status"), ("Integrity sources", "integrity_sources"), ("Checked", "check_date"),
        ("Assessment version", "assessment_version"),
    ]
    meta = "".join(
        f'<div class="meta-item"><span class="meta-k">{k}</span><span class="meta-v">{e(p.get(f) or "—")}</span></div>'
        for k, f in meta_items
    )

    issue_cards = []
    for i in its:
        iid = f'{pid}-{i["issue_id"]}'
        reason_main, corr_text = split_reasoning(i.get("reasoning", ""))
        narrative = build_human_narrative(
            i.get("observation", ""),
            reason_main,
            i.get("consequence", ""),
            i.get("alternatives", ""),
        )
        corr_box = (
            f'<div class="fix-box"><span class="fix-lbl">Suggested fix</span> {highlight_prose(corr_text)}</div>'
            if corr_text else ""
        )
        quote_html = (
            f'<blockquote class="qbox"><span class="q-lbl">Quote in paper:</span> “{e(i.get("claim"))}”</blockquote>'
            if (i.get("claim") or "").strip() else ""
        )
        task_html = (
            f'<div class="task-box"><span class="chk">&#9744;</span> '
            f'<div><span class="task-lbl">Next step:</span> {highlight_prose(i.get("human_task", ""))} '
            f'{pill(i["human_status"], "warn" if i["human_status"] == "pending" else "ok")}</div></div>'
            if (i.get("human_task") or "").strip() else ""
        )
        ev_label = friendly_evidence(i.get("evidence_status"))
        issue_cards.append(
            f'<article class="issue-card" id="{e(iid)}" data-sev="{e(i["severity"])}">'
            f'<div class="ic-head">'
            f'<div class="ic-left"><span class="ic-id">{e(i["issue_id"])}</span>'
            f'{pill(i["severity"], "sev-" + i["severity"])}'
            f'<span class="ic-loc">{e(i["location"])}</span></div>'
            f'<div class="ic-right"><span class="pill ev-pill" title="Protocol status: {e(i["evidence_status"])}">{e(ev_label)}</span></div>'
            f'</div>'
            f'<p class="ic-prose">{narrative}</p>'
            f'{quote_html}'
            f'{corr_box}'
            f'{task_html}'
            f'</article>'
        )

    ctab = ""
    for x in ev_by[pid]:
        c = cmap.get(x["contribution_id"], {})
        ctab += (
            f'<tr><td>{e(x["contribution_id"])}</td><td>{highlight_prose(c.get("precise_contribution", ""))}</td>'
            f'<td>{e(c.get("novelty_class"))}</td><td>{e(x["relationship"])}</td><td>{e(x["location"])}</td>'
            f'<td>{highlight_prose(x["evidence"])}<br><small><b>Limits:</b> {highlight_prose(x["limitations"])}</small></td></tr>'
        )

    sev_counts = defaultdict(int)
    for i in its:
        sev_counts[i["severity"]] += 1
    filter_btns = [f'<button class="fbtn active" data-sev="all" onclick="filterIssues(this,\'{e(pid)}\')">All ({len(its)})</button>']
    for s in SEV:
        if sev_counts[s]:
            filter_btns.append(f'<button class="fbtn" data-sev="{s}" onclick="filterIssues(this,\'{e(pid)}\')">{s.capitalize()} ({sev_counts[s]})</button>')

    cards.append(f'''<section class="card" id="{e(pid)}">
<h2><span class="pid-tag">{e(pid)}</span> {e(p["title"])}</h2>
{verdict_banner}
<div class="compact">{compact_lines}</div>
<div class="rub-wrap">
  <h3>Scientific Depth Summary (Score + Explanation)</h3>
  <p class="note" style="margin:0 0 8px">Each category is scored independently from 0–10 (no overall average). <b>Green 7–10</b> = solid/strong &middot; <b>Amber 5–6</b> = moderate/mixed &middot; <b>Red 0–4</b> = weak/problematic &middot; <b>N/A</b> = not applicable or not reported (missing data is never 0).</p>
  <table class="rub">
    <thead><tr><th style="width:23%">Category</th><th style="width:31%">Score &amp; Grade</th><th>Why This Score</th></tr></thead>
    <tbody>{rub}</tbody>
  </table>
</div>
<div class="meta-wrap">
  <h3>Paper Identity &amp; Inspection Scope</h3>
  <div class="meta-grid">{meta}</div>
</div>
<div class="iss-header">
  <h3>Detailed Findings — What Was Found &amp; What To Do ({len(its)})</h3>
  <div class="controls no-print">
    <div class="fbar">{"".join(filter_btns)}</div>
    <input class="qsearch" type="search" placeholder="Filter findings by keyword..." oninput="searchIssues(this,'{e(pid)}')">
  </div>
</div>
<div class="issue-list" id="issues-{e(pid)}">{"".join(issue_cards) or '<p class="note">No issues recorded.</p>'}</div>
<h3>Contributions &amp; Novelty</h3>
<table class="wide"><tr><th>ID</th><th>Contribution</th><th>Novelty class</th><th>Relation</th><th>Location</th><th>Evidence</th></tr>{ctab}</table>
</section>''')

ledg = "".join("<tr>" + "".join(f"<td>{e(v)}</td>" for v in r.values()) + "</tr>" for r in ledger)
ledh = "".join(f"<th>{e(k)}</th>" for k in (ledger[0].keys() if ledger else []))
n_pend = sum(p["human_status"] == "pending" for p in pubs)
n_ret = sum("retract" in (p["integrity_status"] or "").lower() for p in pubs)
n_iss = len(issues)
n_major = sum(i["severity"] in ("critical", "major") for i in issues)

# Optional Cited References Integrity & Venue Quality Audit section (from reference_audit.py)
ref_section = ""
if cited_refs:
    r_ret = sum("retract" in (r.get("integrity_status") or "").lower() for r in cited_refs)
    r_cor = sum("correction" in (r.get("integrity_status") or "").lower() or "concern" in (r.get("integrity_status") or "").lower() for r in cited_refs)
    r_flg = sum((r.get("cite_fitness") or "") != "OK (no adverse notice)" for r in cited_refs)
    r_ok = len(cited_refs) - r_flg
    ref_rows = []
    for r in cited_refs:
        fit = r.get("cite_fitness") or ""
        fkind = "bad" if "DO NOT" in fit else "warn" if fit != "OK (no adverse notice)" else "ok"
        flag_cls = "ok" if fkind == "ok" else "flagged"
        doi = r.get("ref_doi") or ""
        doi_html = (
            f'<br><small><a href="https://doi.org/{e(doi)}" target="_blank">{e(doi)}</a></small>'
            if doi and doi != "null" else '<br><small>no DOI</small>'
        )
        note_txt = "; ".join(x for x in (r.get("notices"), r.get("quality_flags")) if x)
        venue = r.get("venue") if r.get("venue") not in ("", "null") else "—"
        pub = r.get("publisher") if r.get("publisher") not in ("", "null") else ""
        ref_rows.append(
            f'<tr data-rflag="{flag_cls}">'
            f'<td>[{e(r.get("ref_num"))}]</td>'
            f'<td>{e(r.get("year") if r.get("year") != "null" else "—")}</td>'
            f'<td>{e(r.get("title") or "(untitled)")}{doi_html}</td>'
            f'<td>{e(venue)}{("<br><small>" + e(pub) + "</small>") if pub else ""}</td>'
            f'<td>{pill(r.get("integrity_status"), integ_kind(r.get("integrity_status")))}'
            f'{("<br><small>" + e(note_txt) + "</small>") if note_txt else ""}</td>'
            f'<td>{pill(fit, fkind)}</td>'
            f'</tr>'
        )
    ref_section = (
        f'<section class="card" id="cited-refs">'
        f'<div class="iss-header"><h2>Cited References Integrity &amp; Venue Audit ({len(cited_refs)})</h2>'
        f'<div class="controls no-print">'
        f'<div class="fbar">'
        f'<button class="fbtn active" onclick="filterRefs(this,\'all\')">All ({len(cited_refs)})</button>'
        f'<button class="fbtn" onclick="filterRefs(this,\'flagged\')">Flagged / Verify ({r_flg})</button>'
        f'<button class="fbtn" onclick="filterRefs(this,\'ok\')">Clean ({r_ok})</button>'
        f'</div></div></div>'
        f'<div class="kpis" style="margin:10px 0 12px">'
        f'<div class="kpi"><b>{len(cited_refs)}</b><span>references checked</span></div>'
        f'<div class="kpi"><b>{r_ret}</b><span>retracted</span></div>'
        f'<div class="kpi"><b>{r_cor}</b><span>correction / concern</span></div>'
        f'<div class="kpi"><b>{r_flg}</b><span>total flagged / verify</span></div>'
        f'</div>'
        f'<p class="note">Checked live via Crossref (updated-by / Retraction Watch) + OpenAlex (is_retracted, source/venue indexing). '
        f'Flagged entries indicate retractions, corrections, missing DOIs, preprints, or unindexed venues requiring manual verification before citing.</p>'
        f'<table class="wide" id="refs-table"><tr><th>#</th><th>Year</th><th>Title &amp; DOI</th><th>Venue / Publisher</th><th>Integrity &amp; Notices</th><th>Cite Fitness</th></tr>'
        f'{"".join(ref_rows)}</table></section>'
    )

CSS = """
:root{
  --ink:#1b2430;--mut:#576375;--line:#dce2ea;--bg:#f4f6f9;--card:#ffffff;
  --ok:#166534;--okb:#e6f6ec;--okl:#86efac;
  --warn:#8a5300;--warnb:#fef3dc;--warnl:#fcd34d;
  --bad:#991b1b;--badb:#fde8e8;--badl:#fca5a5;
  --acc:#2563eb;--accb:#eff6ff;
}
*{box-sizing:border-box}
body{font:14px/1.55 "Segoe UI",system-ui,-apple-system,sans-serif;color:var(--ink);background:var(--bg);margin:0;padding:24px}
header,main,footer{max-width:1180px;margin:0 auto}
header{margin-bottom:16px}
.hdr-top{display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap}
h1{font-size:22px;margin:0 0 4px;letter-spacing:-.01em}
header p{color:var(--mut);margin:0;font-size:13px}
.print-btn{background:var(--ink);color:#fff;border:none;border-radius:8px;padding:8px 14px;font-size:13px;font-weight:600;cursor:pointer}
.print-btn:hover{background:#334155}
.kpis{display:flex;gap:12px;margin:14px 0 0;flex-wrap:wrap}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 16px;min-width:140px}
.kpi b{font-size:22px;display:block;line-height:1.15}
.kpi span{font-size:12px;color:var(--mut)}
table{border-collapse:collapse;width:100%;background:var(--card);font-size:13px}
th,td{border:1px solid var(--line);padding:7px 9px;vertical-align:top;text-align:left}
th{background:#eef2f7;font-weight:600}
small{color:var(--mut)}
.id-link{font-weight:700;color:var(--acc);text-decoration:none}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:20px 22px;margin:18px 0}
.card h2{font-size:18px;margin:0 0 14px;display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.pid-tag{background:#e2e8f0;color:#1e293b;font-size:12px;padding:2px 8px;border-radius:6px;font-weight:700}
.card h3{font-size:13px;margin:18px 0 8px;color:var(--mut);text-transform:uppercase;letter-spacing:.05em}

/* Verdict banner */
.verdict-banner{border-radius:10px;padding:14px 16px;margin-bottom:14px;border:1px solid var(--line);break-inside:avoid}
.vb-ok{background:#f0fdf4;border-color:var(--okl)}
.vb-warn{background:#fffbeb;border-color:var(--warnl)}
.vb-bad{background:#fef2f2;border-color:var(--badl)}
.vb-head{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:6px}
.vb-kicker{font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.06em;color:var(--mut)}
.vb-badge{font-size:13px;font-weight:700;padding:3px 12px;border-radius:999px;text-transform:uppercase;letter-spacing:.03em}
.vb-badge-ok{background:var(--ok);color:#fff}
.vb-badge-warn{background:#b45309;color:#fff}
.vb-badge-bad{background:var(--bad);color:#fff}
.vb-rec{font-size:14px;font-weight:600;margin-bottom:10px}
.scope-grid{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:10px}
.scope-box{border-radius:8px;padding:8px 11px;font-size:13px;background:#fff;border:1px solid var(--line)}
.scope-ok{border-left:4px solid var(--ok)}
.scope-bad{border-left:4px solid var(--bad)}
.sb-t{font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.04em;margin-bottom:2px;color:var(--mut)}
.top-issues{background:#fff;border:1px solid var(--line);border-radius:8px;padding:8px 12px;font-size:13px}
.ti-label{font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.04em;color:var(--mut);margin-bottom:4px}
.top-issues ul{margin:0;padding-left:18px}
.top-issues li{margin:4px 0}
.top-issues a{color:var(--ink);text-decoration:none}
.top-issues a:hover{text-decoration:underline}

/* Compact 4-line summary */
.compact{border-left:4px solid var(--acc);background:var(--accb);padding:10px 14px;border-radius:6px;margin-bottom:14px;break-inside:avoid}
.cl{display:grid;grid-template-columns:125px 1fr;gap:8px;margin:3px 0;font-size:13px}

/* Rubric + meta */
.rub-wrap{margin:16px 0;break-inside:avoid}
.rub th.rub-cat{font-weight:600;font-size:12.5px;background:#f8fafc;color:var(--ink)}
.rub td.rub-sc{padding:6px 10px;white-space:nowrap}
.rub td.rub-why{font-size:12.5px;color:#273444;line-height:1.45}
.sc-row{display:grid;grid-template-columns:36px 1fr auto;align-items:center;gap:8px}
.sc-num{font-size:12.5px}
.bar-bg{height:8px;background:#e5e7eb;border-radius:999px;overflow:hidden;min-width:72px}
.bar-fg{height:100%;border-radius:999px}
.bar-hi{background:#16a34a}.bar-mid{background:#d97706}.bar-lo{background:#dc2626}
.sc-pill{font-size:11px;padding:1px 7px;margin:0}
.na-badge{display:inline-block;background:#f1f5f9;color:var(--mut);border-radius:999px;padding:2px 8px;font-size:11px;font-weight:600}
.na{color:var(--mut);font-size:12px}
.meta-wrap{margin:14px 0 18px;break-inside:avoid}
.meta-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px 16px;background:#f8fafc;border:1px solid var(--line);border-radius:8px;padding:10px 14px}
.meta-item{display:grid;grid-template-columns:138px 1fr;gap:8px;font-size:12.5px;padding:2px 0;border-bottom:1px dashed #e2e8f0}
.meta-k{color:var(--mut);font-weight:600}
.meta-v{color:var(--ink);word-break:break-word}
.q-lbl{font-style:normal;font-weight:600;color:var(--mut);margin-right:4px}

/* Pills */
.pill{display:inline-block;padding:2px 8px;border-radius:999px;font-size:11.5px;font-weight:600;margin:1px 2px 1px 0;white-space:nowrap}
.ok{background:var(--okb);color:var(--ok)}
.warn{background:var(--warnb);color:var(--warn)}
.bad{background:var(--badb);color:var(--bad)}
.sev-critical{background:#991b1b;color:#fff}
.sev-major{background:var(--badb);color:var(--bad)}
.sev-moderate{background:var(--warnb);color:var(--warn)}
.sev-minor{background:#e2e8f0;color:#334155}
.ev-pill{background:#f1f5f9;color:#475569;border:1px solid #cbd5e1}

/* Issue controls + cards */
.iss-header{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;margin-top:16px}
.iss-header h3{margin:0}
.controls{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.fbar{display:flex;gap:4px;flex-wrap:wrap}
.fbtn{border:1px solid var(--line);background:#fff;color:var(--ink);border-radius:999px;padding:4px 10px;font-size:12px;cursor:pointer}
.fbtn.active{background:var(--ink);color:#fff;border-color:var(--ink)}
.qsearch{border:1px solid var(--line);border-radius:8px;padding:5px 10px;font-size:12.5px;min-width:200px}
.issue-list{display:flex;flex-direction:column;gap:10px;margin-top:10px}
.issue-card{border:1px solid var(--line);border-radius:10px;padding:12px 14px;background:#fcfdff;break-inside:avoid}
.issue-card[data-sev="critical"],.issue-card[data-sev="major"]{border-left:4px solid #dc2626}
.issue-card[data-sev="moderate"]{border-left:4px solid #d97706}
.issue-card[data-sev="minor"]{border-left:4px solid #94a3b8}
.ic-head{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px}
.ic-left{display:flex;align-items:center;gap:6px;flex-wrap:wrap}
.ic-id{font-weight:700;font-size:12.5px;color:#334155}
.ic-loc{font-size:12.5px;color:var(--mut);font-weight:500}
.ic-obs{font-size:14px;font-weight:600;margin-bottom:6px}
.ic-prose{font-size:13.5px;line-height:1.65;color:#1e293b;margin:4px 0 8px}
.ic-prose strong,.rub-why strong{color:#0f172a;font-weight:600}
.qbox{margin:6px 0 8px;padding:6px 10px;border-left:3px solid #cbd5e1;background:#f8fafc;color:#334155;font-size:12.5px;font-style:italic}
.ic-body,.ic-cons,.alt-line{font-size:13px;margin:4px 0}
.fix-box{margin:6px 0;padding:7px 10px;border-radius:7px;background:#eff6ff;border:1px solid #bfdbfe;font-size:13px}
.fix-lbl{display:inline-block;background:#1d4ed8;color:#fff;font-size:10.5px;font-weight:700;text-transform:uppercase;padding:1px 6px;border-radius:4px;margin-right:6px}
.task-box{margin-top:8px;padding:7px 10px;border-radius:7px;background:#fffbeb;border:1px dashed #f59e0b;font-size:13px;display:flex;gap:8px;align-items:flex-start}
.chk{font-size:15px;line-height:1.2;color:#b45309}
.task-lbl{font-weight:700;color:#92400e;margin-right:4px}

/* Guide & footer */
.guide{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 14px;margin:16px 0;font-size:13px}
.guide summary{cursor:pointer;font-weight:600;color:var(--ink)}
.guide-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin-top:10px;font-size:12.5px;color:#334155}
.note{color:var(--mut);font-size:12px}
footer{margin:18px auto 8px;color:var(--mut);font-size:12px;line-height:1.5}
.wide td{font-size:12.5px}

@media (max-width:860px){
  .meta-grid,.scope-grid,.guide-grid{grid-template-columns:1fr}
}
@media print{
  body{background:#fff;padding:0;font-size:12px}
  .no-print{display:none !important}
  .card{border:none;padding:0;margin:12px 0;page-break-before:always}
  .card:first-of-type{page-break-before:auto}
  .kpi,.issue-card,.verdict-banner,.compact,.rub-wrap,.meta-wrap,tr{break-inside:avoid}
  .guide{border:1px solid #cbd5e1}
}
"""

JS = """
<script>
function applyFilters(pid){
  var box = document.getElementById('issues-' + pid);
  if(!box) return;
  var sec = document.getElementById(pid);
  var active = sec.querySelector('.fbtn.active');
  var sev = active ? active.getAttribute('data-sev') : 'all';
  var q = (sec.querySelector('.qsearch')?.value || '').trim().toLowerCase();
  box.querySelectorAll('.issue-card').forEach(function(el){
    var okSev = (sev === 'all') || (el.getAttribute('data-sev') === sev);
    var okQ = !q || el.textContent.toLowerCase().indexOf(q) !== -1;
    el.style.display = (okSev && okQ) ? '' : 'none';
  });
}
function filterIssues(btn, pid){
  btn.parentElement.querySelectorAll('.fbtn').forEach(function(b){ b.classList.remove('active'); });
  btn.classList.add('active');
  applyFilters(pid);
}
function searchIssues(inp, pid){ applyFilters(pid); }
function filterRefs(btn, mode){
  btn.parentElement.querySelectorAll('.fbtn').forEach(function(b){ b.classList.remove('active'); });
  btn.classList.add('active');
  document.querySelectorAll('#refs-table tbody tr, #refs-table tr[data-rflag]').forEach(function(tr){
    var fl = tr.getAttribute('data-rflag');
    if(!fl) return;
    tr.style.display = (mode === 'all' || fl === mode) ? '' : 'none';
  });
}
</script>
"""

GUIDE = """
<details class="guide">
  <summary>How to read this report (Rubric scale, Evidence status &amp; Human verification key)</summary>
  <div class="guide-grid">
    <div><b>0–10 Scientific Depth Scale</b><br>9–10 Strong/Outstanding · 7–8 Good/Very Good · 5–6 Moderate · 3–4 Weak · 1–2 Very Weak · 0 Failure · N/A Not applicable/established (missing data is never 0).</div>
    <div><b>Evidence Status</b><br><i>Demonstrated error</i>: verified directly by calculation or text contradiction. <i>Strongly supported concern</i>: serious methodological gap. <i>Plausible unverified</i> / <i>Ambiguous reporting</i>: needs SI/figure check.</div>
    <div><b>Human Verification Status</b><br><i>Pending</i>: AI-flagged, awaiting domain review. <i>Verified</i> / <i>Disputed</i> / <i>Resolved</i>: set only by human reviewers (AI never self-certifies).</div>
  </div>
</details>
"""

doc = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(TITLE)}</title><style>{CSS}</style></head><body>
<header>
  <div class="hdr-top">
    <div>
      <h1>{e(TITLE)}</h1>
      <p>Protocol: Scientific Literature Assessment v1.3 (F. J. Stadler) · Generated {datetime.datetime.now():%Y-%m-%d %H:%M} · AI-assisted assessment; human verification status shown per record.</p>
    </div>
    <button class="print-btn no-print" onclick="window.print()">Print / Save PDF</button>
  </div>
  <div class="kpis">
    <div class="kpi"><b>{len(pubs)}</b><span>papers assessed</span></div>
    <div class="kpi"><b>{n_ret}</b><span>retracted</span></div>
    <div class="kpi"><b>{n_iss}</b><span>issues ({n_major} major/critical)</span></div>
    <div class="kpi"><b>{n_pend}</b><span>pending human check</span></div>
  </div>
</header>
<main>
  <table class="ov"><tr><th>ID</th><th>Paper</th><th>Title</th><th>Integrity</th><th>Citation recommendation</th><th>Issues</th><th>Human status</th></tr>{''.join(rows)}</table>
  {''.join(cards)}
  {ref_section}
  {('<section class="card"><h2>Batch Ledger</h2><table><tr>' + ledh + '</tr>' + ledg + '</table></section>') if len(pubs) > 1 else ('<details class="guide"><summary>Batch Ledger (single-paper run metadata)</summary><div style="margin-top:10px"><table><tr>' + ledh + '</tr>' + ledg + '</table></div></details>' if ledger else '')}
  {GUIDE}
</main>
<footer>
  Absence of detected errors is not proof of correctness. Retracted work is never valid evidence. Final scientific interpretation and citation decisions belong to human domain reviewers.<br>
  Rubric key: 9–10 strong · 7–8 good · 5–6 moderate · 3–4 weak · 1–2 very weak · N/A not established.
</footer>
{JS}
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
        subprocess.run(
            [browser, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={pdf}", uri],
            check=True,
            timeout=120,
        )
        print(pdf)
