#!/usr/bin/env python3
"""Refresh latest clinical-guideline updates from Europe PMC (stdlib only).

Reads data/guidelines.json, queries Europe PMC for each condition, and stores
the newest relevant article in `latest_update` (with fetch timestamp in
`updated`). Safe to run weekly from GitHub Actions or locally.
"""

import json
import time
import datetime
import urllib.parse
import urllib.request

API = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
USER_AGENT = "Mozilla/5.0 (compatible; med-pulse/1.0; +https://github.com/)"

QUERIES = {
    "dm": 'TITLE:"diabetes" OR TITLE:"diabetic"',
    "ht": '(TITLE:"hypertension" OR TITLE:"hypertensive") AND NOT TITLE:"pulmonary" AND NOT TITLE:"portal" AND NOT TITLE:"intracranial" AND NOT TITLE:"ocular"',
    "dlp": 'TITLE:"dyslipidemia" OR TITLE:"hyperlipidemia" OR TITLE:"cholesterol" OR TITLE:"lipid"',
    "obesity": 'TITLE:"obesity" OR TITLE:"obese"',
    "insomnia": 'TITLE:"insomnia"',
    "diarrhea": 'TITLE:"diarrhea" OR TITLE:"diarrhoea"',
    "asthma": 'TITLE:"asthma"',
    "uri": 'TITLE:"upper respiratory" OR TITLE:"respiratory tract infection"',
    "anorexia": '(TITLE:"appetite" OR TITLE:"anorexia" OR TITLE:"cachexia") AND NOT TITLE:"anorexia nervosa"',
    "hyperventilation": 'TITLE:"hyperventilation syndrome" OR TITLE:"dysfunctional breathing" OR TITLE:"breathing pattern disorder"',
    "muscle_cramps": 'TITLE:"muscle cramp" OR TITLE:"muscle cramps" OR TITLE:"leg cramps"',
}

CUSTOM_QUERIES = {
    "muscle_cramps": '"muscle cramps" AND (guideline OR treatment OR management)',
    "hyperventilation": '("hyperventilation syndrome" OR "dysfunctional breathing") AND (guideline OR management OR treatment)',
}

GUIDELINE_TYPES = (
    'PUB_TYPE:"Guideline" OR PUB_TYPE:"Practice Guideline" '
    'OR PUB_TYPE:"Consensus Development Conference" '
    'OR TITLE:guideline OR TITLE:recommendations'
)


def build_query(cid, term):
    if cid in CUSTOM_QUERIES:
        return f"({CUSTOM_QUERIES[cid]}) AND SRC:MED"
    return f"({term}) AND ({GUIDELINE_TYPES}) AND SRC:MED"


def europe_pmc_url(item):
    pmid = item.get("pmid")
    if not pmid and item.get("source") == "MED":
        pmid = item.get("id")
    return f"https://europepmc.org/article/MED/{pmid}" if pmid else ""


def data_path():
    here = __file__.replace("\\", "/").rsplit("/", 1)
    base = here[0] if len(here) == 2 and here[0] else "."
    return base + "/data/guidelines.json"


def fetch_latest(query, sort_by_date=True):
    params = {
        "query": query,
        "format": "json",
        "pageSize": "40",
        "resultType": "core",
    }
    if sort_by_date:
        params["sort"] = "P_PDATE_D desc"
    url = API + "?" + urllib.parse.urlencode(params)

    last_error = None
    for attempt in range(2):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=20) as response:
                payload = json.loads(response.read().decode("utf-8"))
            results = payload.get("resultList", {}).get("result", [])
            return pick_best(results, prefer_guideline=sort_by_date)
        except Exception as exc:  # retry transient timeouts / resets
            last_error = exc
            if attempt == 0:
                time.sleep(2)
    raise last_error


NOISE_TYPES = ("erratum", "editorial", "comment", "letter", "retract")
NOISE_TITLE = ("correction", "erratum", "comment", "letter to", "reply to", "interpretation of")


def pick_best(results, prefer_guideline=True):
    """Pick the newest clean record, preferring indexed guideline documents."""
    fallback = None
    hinted = None
    for item in results:
        title = " ".join(str(item.get("title") or "").split())
        low = title.lower()
        types = [str(t).lower() for t in item.get("pubTypeList", {}).get("pubType", [])]
        noisy = any(k in low for k in NOISE_TITLE) or any(k in t for t in types for k in NOISE_TYPES)
        if noisy:
            continue
        if fallback is None:
            fallback = item
        if prefer_guideline and any("guideline" in t or "consensus" in t for t in types):
            return item  # indexed as a real guideline / consensus document
        if prefer_guideline and hinted is None and any(
            k in low for k in ("guideline", "consensus", "recommendation")
        ):
            hinted = item
    return hinted or fallback


def summarize(item, today):
    title = " ".join(str(item.get("title") or "Untitled").split())
    if len(title) > 140:
        title = title[:137] + "..."
    journal = item.get("journalTitle") or item.get("bookOrReportSeries") or "Europe PMC"
    year = item.get("pubYear") or str(item.get("firstPublicationDate") or "")[:4] or "n.d."
    return f"{today} · {title} ({journal}, {year})"


def main():
    path = data_path()
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as exc:
        print(f"[error] cannot read {path}: {exc}")
        raise SystemExit(1)

    if not isinstance(data, list):
        print(f"[error] {path} must contain a JSON array")
        raise SystemExit(1)

    today = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    changed = 0
    failed = 0

    for entry in data:
        cid = entry.get("id")
        term = QUERIES.get(cid)
        if not term:
            continue
        try:
            query = build_query(cid, term)
            item = fetch_latest(query, sort_by_date=cid not in CUSTOM_QUERIES)
            if not item:
                print(f"[skip] {cid}: no results", flush=True)
                continue
            entry["latest_update"] = summarize(item, today)
            entry["latest_url"] = europe_pmc_url(item)
            entry["updated"] = today
            changed += 1
            print(f"[ok] {cid}: {entry['latest_update'][:110]}", flush=True)
        except Exception as exc:  # keep going when one source fails
            failed += 1
            print(f"[warn] {cid}: {exc}", flush=True)

    if changed:
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, separators=(",", ":"))
            handle.write("\n")

    print(f"Done. updated={changed} failed={failed} total={len(data)}", flush=True)


if __name__ == "__main__":
    main()
