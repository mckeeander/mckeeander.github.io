#!/usr/bin/env python3
"""Download everything the analysis notebook uses, for two fixed windows.

    python scripts/fetch_analysis.py            # use cached raw files where present
    python scripts/fetch_analysis.py --refresh  # download again

Windows (whole UTC days, normal mode):
  post  2026-12-01 to 2026-12-18  after the Nov 26 / Nov 29-30 patches; no gameplay patch inside
  pre   2026-11-05 to 2026-11-26  after the Nov 4 update, up to the Nov 26 patch

Raw JSON goes to data/raw/analysis/ (not committed) and is logged in data/manifest.csv.
Small tidy CSVs go to data/processed/analysis/ (committed); the notebook reads only those.
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "analysis"
OUT = ROOT / "data" / "processed" / "analysis"
MANIFEST = ROOT / "data" / "manifest.csv"
API = "https://api.deadlock-api.com"
UA = {"User-Agent": "Mozilla/5.0 (compatible; portfolio-data-pipeline)"}


def ts(day):
    return int(dt.datetime.fromisoformat(day).replace(tzinfo=dt.timezone.utc).timestamp())


WINDOWS = {
    "post": ("2026-12-01", "2026-12-18"),
    "pre": ("2026-11-05", "2026-11-26"),
}
# Average badge = tier * 10 + subtier. Tiers: 0 Obscurus, 1 Initiate ... 11 Eternus.
RANKS = {
    "low": {"max_average_badge": 46},   # Initiate to Sentinel
    "mid": {"min_average_badge": 51, "max_average_badge": 86},  # Mystic to Oracle
    "high": {"min_average_badge": 91},  # Phantom, Ascendant, Eternus
}


def window(name):
    a, b = WINDOWS[name]
    return {"min_unix_timestamp": ts(a), "max_unix_timestamp": ts(b)}


def fetch(name, path, params, refresh):
    """Raw JSON for one request, cached in data/raw/analysis/<name>.json."""
    RAW.mkdir(parents=True, exist_ok=True)
    raw = RAW / f"{name}.json"
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    if raw.exists() and not refresh:
        return json.loads(raw.read_text())
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=300) as r:
                body = r.read()
            break
        except Exception as e:  # rate limit or a slow query: wait and retry
            print(f"  retry {name}: {e}")
            time.sleep(20 * (attempt + 1))
    else:
        raise SystemExit(f"failed: {url}")
    raw.write_bytes(body)
    row = {"file": f"raw/analysis/{name}.json", "url": url,
           "fetched_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
           "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()}
    rows = list(csv.DictReader(MANIFEST.open())) if MANIFEST.exists() else []
    rows = [r for r in rows if r["file"] != row["file"]] + [row]
    with MANIFEST.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(row))
        w.writeheader()
        w.writerows(rows)
    print(f"  {name}: {len(body):,} bytes")
    return json.loads(body)


def write(name, rows, extra=None):
    OUT.mkdir(parents=True, exist_ok=True)
    rows = [{**r, **(extra or {})} for r in rows]
    cols = []
    for r in rows:
        cols += [k for k in r if k not in cols and not isinstance(r[k], (dict, list))]
    with (OUT / f"{name}.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(f"{name}.csv: {len(rows)} rows")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    r = ap.parse_args().refresh
    item_stats, wpa, hero_stats = "/v1/analytics/item-stats", "/v1/analytics/item-wpa-stats", "/v1/analytics/hero-stats"

    heroes = fetch("heroes", "/v1/assets/heroes", None, r)
    write("heroes", [{"hero_id": h["id"], "hero": h["name"]} for h in heroes])

    for w in WINDOWS:
        p = window(w)
        write(f"item_stats_{w}", fetch(f"item_stats_{w}", item_stats, p, r))
        write(f"hero_stats_{w}", fetch(f"hero_stats_{w}", hero_stats, p, r))
        write(f"wpa_{w}", fetch(f"wpa_{w}", wpa, {**p, "half_life_days": 0}, r))

    p = window("post")
    # Q1/Q2: when, and how rich, buyers were at the time of purchase
    write("item_stats_by_minute", fetch("item_stats_by_minute", item_stats, {**p, "bucket": "game_time_min"}, r))
    write("item_stats_by_networth", fetch("item_stats_by_networth", item_stats, {**p, "bucket": "net_worth_by_3000"}, r))
    write("wpa_by_minute", fetch("wpa_by_minute", wpa, {**p, "half_life_days": 0, "bucket": "game_time_min"}, r))
    # Q3: rank brackets
    for k, q in RANKS.items():
        write(f"item_stats_rank_{k}", fetch(f"item_stats_rank_{k}", item_stats, {**p, **q}, r), {"rank": k})
        write(f"hero_stats_rank_{k}", fetch(f"hero_stats_rank_{k}", hero_stats, {**p, **q}, r), {"rank": k})
    write("wpa_by_badge", fetch("wpa_by_badge", wpa, {**p, "half_life_days": 0, "bucket": "avg_badge"}, r))
    # By the buyer's hero: pick rates and WPA (the API shrinks rare hero x item pairs toward the item's overall value)
    write("item_stats_by_hero", fetch("item_stats_by_hero", item_stats, {**p, "bucket": "hero"}, r))
    write("wpa_by_hero", fetch("wpa_by_hero", wpa, {**p, "half_life_days": 0, "bucket": "hero"}, r))
    # Ascendant and up (average badge 101+); WPA is compared within this bracket only
    asc = {"min_average_badge": 101}
    write("item_stats_rank_asc", fetch("item_stats_rank_asc", item_stats, {**p, **asc}, r), {"rank": "asc"})
    write("hero_stats_rank_asc", fetch("hero_stats_rank_asc", hero_stats, {**p, **asc}, r), {"rank": "asc"})
    write("wpa_rank_asc", fetch("wpa_rank_asc", wpa, {**p, **asc, "half_life_days": 0}, r))
    write("item_stats_by_minute_asc", fetch("item_stats_by_minute_asc", item_stats, {**p, **asc, "bucket": "game_time_min"}, r))
    # Q4: who the buyer was playing against
    write("item_stats_by_enemy", fetch("item_stats_by_enemy", item_stats, {**p, "bucket": "enemy_hero"}, r))
    # Cross-check: the API's own net-worth-adjusted win rate per game phase
    flow = fetch("item_flow", "/v1/analytics/item-flow-stats", p, r)
    write("item_flow_nodes", flow["nodes"] if isinstance(flow, dict) else flow)


if __name__ == "__main__":
    main()
