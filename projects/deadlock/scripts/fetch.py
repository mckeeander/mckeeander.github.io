#!/usr/bin/env python3
"""Download a snapshot of Deadlock item data from deadlock-api.com.

    python scripts/fetch.py              # last 30 full days of matches
    python scripts/fetch.py --days 14

Two sources, both from https://api.deadlock-api.com (the community API; the old
assets.deadlock-api.com host no longer resolves):

  /v1/assets/items          every item, ability and weapon in the current patch
  /v1/analytics/item-stats  wins, losses and buy times per item, normal mode

Raw JSON goes to data/raw/ (not committed: ~7 MB). Flattened tables go to
data/processed/, and every download is recorded in data/manifest.csv with its URL,
query, size and SHA-256, so the analysis can name the exact snapshot it used.
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed"
MANIFEST = ROOT / "data" / "manifest.csv"
API = "https://api.deadlock-api.com"
UA = {"User-Agent": "Mozilla/5.0 (compatible; portfolio-data-pipeline)"}

ITEM_COLS = ["id", "class_name", "name", "type", "shopable", "item_slot_type",
             "item_tier", "cost", "is_active_item", "shop_version"]


def get(path, params=None):
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=180) as r:
        return url, r.read()


def save(name, url, body, fetched_at):
    RAW.mkdir(parents=True, exist_ok=True)
    (RAW / name).write_bytes(body)
    row = {"file": f"raw/{name}", "url": url, "fetched_at": fetched_at,
           "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()}
    # One row per file: re-fetching on the same day replaces that day's row.
    rows = list(csv.DictReader(MANIFEST.open())) if MANIFEST.exists() else []
    rows = [r for r in rows if r["file"] != row["file"]] + [row]
    with MANIFEST.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(row))
        w.writeheader()
        w.writerows(rows)
    return json.loads(body)


def write_csv(path, rows, cols):
    OUT.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(f"{path.relative_to(ROOT)}: {len(rows)} rows")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=30)
    args = ap.parse_args()

    now = dt.datetime.now(dt.timezone.utc)
    stamp = now.strftime("%Y-%m-%d")
    fetched_at = now.isoformat(timespec="seconds")
    # Whole UTC days, so the same window can be asked for again later.
    end = now.replace(hour=0, minute=0, second=0, microsecond=0)
    start = end - dt.timedelta(days=args.days)

    url, body = get("/v1/assets/items")
    items = save(f"items_{stamp}.json", url, body, fetched_at)
    # Tier 5 items belong to another game mode (all priced at a 9999 placeholder), so drop them.
    upgrades = [i for i in items if i.get("type") == "upgrade" and i.get("item_tier") != 5]
    write_csv(OUT / "items.csv", upgrades, ITEM_COLS)

    params = {"game_mode": "normal",
              "min_unix_timestamp": int(start.timestamp()),
              "max_unix_timestamp": int(end.timestamp())}
    url, body = get("/v1/analytics/item-stats", params)
    stats = save(f"item_stats_{stamp}.json", url, body, fetched_at)
    cols = ["item_id", "wins", "losses", "matches", "players", "sold",
            "avg_buy_time_s", "avg_sell_time_s", "avg_buy_time_relative",
            "avg_sell_time_relative"]
    for s in stats:
        s["window_start"], s["window_end"] = start.date().isoformat(), end.date().isoformat()
    write_csv(OUT / "item_stats.csv", stats, cols + ["window_start", "window_end"])


if __name__ == "__main__":
    main()
