"""Mode 2 first pass: transparent title/abstract relevance screening for a whole corpus (protocol: screen relevance and access
before full assessment). Abstracts come from OpenAlex in batches of 50 (cached). Scoring is a weighted term profile, so every
decision shows its matched terms; it is a triage, not an assessment.
Usage: py -3.11 -I relevance_screen.py <corpus_index.csv> <profile.json> [--known known_relevant_dois.txt]
profile.json: {"name":..., "terms": {"term or regex": weight, ...}, "require_any": [regex...], "include_at": 6, "maybe_at": 3}
Adds/overwrites columns relevance_score, screen_label (include / maybe / exclude), screen_reason in corpus_index.csv;
abstract cache in abstracts_cache.jsonl next to it. --known prints recall on a set of DOIs known to be relevant
(e.g. the review's own reference list), which is how the profile is calibrated.
"""
import sys as _s; _s.stdout.reconfigure(encoding="utf-8", errors="replace")
import csv, json, os, re, sys, time, urllib.parse, urllib.request

idx_p, prof_p = sys.argv[1], sys.argv[2]
known_p = sys.argv[sys.argv.index("--known") + 1] if "--known" in sys.argv else None
P = json.load(open(prof_p, encoding="utf-8"))
rows = list(csv.DictReader(open(idx_p, encoding="utf-8")))
cache_p = os.path.join(os.path.dirname(os.path.abspath(idx_p)), "abstracts_cache.jsonl")
cache = {}
if os.path.exists(cache_p):
    for l in open(cache_p, encoding="utf-8"):
        j = json.loads(l); cache[j["doi"]] = j


def get(url):
    for k in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "relevance-screen/1.0"}), timeout=60) as r:
                return json.load(r)
        except Exception as e:
            err = str(e); time.sleep(3 * (k + 1))
    print("WARN fetch failed:", err[:120]); return {}


todo = [r["doi"] for r in rows if r["doi"] != "null" and r["doi"] not in cache]
with open(cache_p, "a", encoding="utf-8") as cf:
    for i in range(0, len(todo), 50):
        chunk = todo[i:i + 50]
        flt = "doi:" + "|".join(chunk)
        j = get("https://api.openalex.org/works?per-page=50&select=doi,title,abstract_inverted_index,primary_topic&filter="
                + urllib.parse.quote(flt, safe=":|/"))
        got = set()
        for w in j.get("results", []):
            d = (w.get("doi") or "").lower().replace("https://doi.org/", "")
            inv = w.get("abstract_inverted_index") or {}
            words = sorted((p, t) for t, ps in inv.items() for p in ps)
            rec = dict(doi=d, abstract=" ".join(t for _, t in words), topic=((w.get("primary_topic") or {}).get("display_name") or ""))
            cf.write(json.dumps(rec, ensure_ascii=False) + "\n"); cache[d] = rec; got.add(d)
        for d in set(chunk) - got:  # not in OpenAlex: cache as empty so reruns do not refetch
            rec = dict(doi=d, abstract="", topic=""); cf.write(json.dumps(rec) + "\n"); cache[d] = rec
        print(f"abstracts {min(i + 50, len(todo))}/{len(todo)}", flush=True)
        time.sleep(0.5)

# fallback for abstracts OpenAlex lacks (often Elsevier): Semantic Scholar batch API, 400 ids per call, no key
miss = [d for d in (r["doi"] for r in rows) if d != "null" and not cache.get(d, {}).get("abstract") and not cache.get(d, {}).get("s2")]
with open(cache_p, "a", encoding="utf-8") as cf:
    for i in range(0, len(miss), 400):
        chunk = miss[i:i + 400]
        res = None
        for k in range(5):
            try:
                req_ = urllib.request.Request("https://api.semanticscholar.org/graph/v1/paper/batch?fields=abstract,tldr",
                                              data=json.dumps({"ids": ["DOI:" + d for d in chunk]}).encode(),
                                              headers={"Content-Type": "application/json", "User-Agent": "relevance-screen/1.0"})
                res = json.load(urllib.request.urlopen(req_, timeout=90)); break
            except Exception as e:
                print("WARN S2:", str(e)[:80]); time.sleep(10 * (k + 1))
        for d, p in zip(chunk, res or []):
            a = (p or {}).get("abstract") or ((p or {}).get("tldr") or {}).get("text") or ""
            rec = dict(cache.get(d, {"doi": d, "topic": ""}), abstract=a, s2=True)
            cf.write(json.dumps(rec, ensure_ascii=False) + "\n"); cache[d] = rec
        print(f"s2 abstracts {min(i + 400, len(miss))}/{len(miss)}", flush=True)
        time.sleep(3)

terms = [(re.compile(t, re.I), w, t) for t, w in P["terms"].items()]
req = [re.compile(t, re.I) for t in P.get("require_any", [])]
for r in rows:
    c = cache.get(r["doi"], {})
    text = f"{r['title']} {c.get('abstract', '')} {c.get('topic', '')}"
    hits = [(w, t) for rx, w, t in terms if rx.search(text)]
    score = sum(w for w, _ in hits)
    if req and not any(rx.search(text) for rx in req):
        score = min(score, P["maybe_at"] - 1)
    r["relevance_score"] = score
    r["screen_label"] = "include" if score >= P["include_at"] else "maybe" if score >= P["maybe_at"] else "exclude"
    r["screen_reason"] = ("no abstract; " if not c.get("abstract") else "") + ", ".join(f"{t}({w:+})" for w, t in sorted(hits, reverse=True)[:8])
cols = list(rows[0])
with open(idx_p, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(rows)
cnt = {k: sum(r["screen_label"] == k for r in rows) for k in ("include", "maybe", "exclude")}
print(f"profile {P['name']}: {cnt}; no abstract: {sum(not cache.get(r['doi'], {}).get('abstract') for r in rows)}")
if known_p:
    import hashlib  # split the known set: tune the profile on 'tune' misses only, report 'holdout' recall as the honest figure
    known = {l.strip().lower() for l in open(known_p, encoding="utf-8") if l.strip()}
    half = lambda d: "tune" if int(hashlib.md5(d.encode()).hexdigest(), 16) % 2 == 0 else "holdout"
    for part in ("tune", "holdout"):
        kr = [r for r in rows if r["doi"] in known and half(r["doi"]) == part]
        inc = sum(r["screen_label"] == "include" for r in kr); anyl = sum(r["screen_label"] != "exclude" for r in kr)
        print(f"recall {part} ({len(kr)} known-relevant): include {inc / max(len(kr), 1):.1%}, include+maybe {anyl / max(len(kr), 1):.1%}")
    for r in rows:
        if r["doi"] in known and half(r["doi"]) == "tune" and r["screen_label"] == "exclude":
            print("  MISSED(tune)", r["doi"], "|", r["title"][:90], "|", r["screen_reason"][:150])
