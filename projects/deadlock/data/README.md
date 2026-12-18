# Data: Deadlock items

Built by `../scripts/fetch.py` from the community API at https://api.deadlock-api.com.
Raw downloads live in `raw/` (not committed); `manifest.csv` records each one's URL,
query, fetch time, size and SHA-256.

## Rebuild

```sh
python scripts/fetch.py            # item catalog + last 30 full days of item stats (first look)
python scripts/fetch_analysis.py   # everything the analysis uses, for fixed windows (cached; --refresh to re-download)
python scripts/build_notebook.py   # writes notebooks/deadlock_analysis.ipynb; then run it and save
```

`notebooks/deadlock_analysis.ipynb` is the project page. `notebooks/01_items_exploration.ipynb` is the
first look at the raw data (how the catalog is structured, the tier-price check, the join check).

## Files in `processed/`

| File | Rows | What it is |
|---|---|---|
| `items.csv` | one per upgrade, tier 5 excluded (227) | `id`, `name`, `shopable`, `item_slot_type` (weapon / vitality / spirit), `item_tier` (1–5), `cost`, `is_active_item`. Filter `shopable == True` for the 156 buyable items. |
| `item_stats.csv` | one per item bought in the window | `wins`, `losses`, `matches`, `players`, `sold`, average buy and sell times (seconds, and % of match length). Normal mode only. Joins to `items.csv` on `item_id = id`. |

## Known quirks

- Tier 5 items are dropped by `fetch.py`: they belong to a different game mode (cost 9999 placeholder, never bought in normal matches).
- Item stats (`properties` in the raw JSON) are nested tooltip values and aren't flattened yet.
- `item_stats` covers whatever patch was live in the window; a patch mid-window mixes versions.

## Files in `processed/analysis/` (from `fetch_analysis.py`)

Two windows of normal-mode matches: **post** = Dec 1–17, 2026 (after the Nov 26 and Nov 29–30 patches,
no gameplay patch inside) and **pre** = Nov 5–25, 2026.

| File | What it is |
|---|---|
| `item_stats_{post,pre}.csv` | Wins, losses, purchases and buy times per item |
| `hero_stats_{post,pre}.csv` | Per-hero totals; summed `matches` = player-matches, the pick-rate denominator |
| `wpa_{post,pre}.csv` | Win probability added per item (API, experimental), age decay off |
| `item_stats_by_minute.csv` | Item stats by minute of purchase (`bucket` = minute) |
| `item_stats_by_networth.csv` | Item stats by buyer's net worth at purchase (3,000-soul buckets) |
| `wpa_by_minute.csv` | WPA by 10-minute purchase window |
| `item_stats_rank_{low,mid,high}.csv`, `hero_stats_rank_*.csv` | Same, filtered by average match badge: low ≤ 46, mid 51–86, high ≥ 91 |
| `wpa_by_badge.csv` | WPA by rank tier (`bucket` = badge tier × 10; 0 = no rank data) |
| `item_stats_by_enemy.csv` | Item stats split by each hero on the enemy team (`bucket` = hero id) |
| `item_flow_nodes.csv` | API's net-worth-adjusted win rate per item and game phase (0–9, 9–20, 20–30, 30+ min) |
| `item_stats_by_hero.csv` | Item stats split by the buyer's hero (`bucket` = hero id) |
| `wpa_by_hero.csv` | WPA per hero × item; rare pairs shrunk toward the item's overall value (`hero_wpa_raw` is unshrunk) |
| `item_stats_rank_asc.csv`, `hero_stats_rank_asc.csv`, `wpa_rank_asc.csv`, `item_stats_by_minute_asc.csv` | Ascendant and up (average badge ≥ 101); WPA compared within that bracket |
| `heroes.csv` | Hero id to name |

Only about 18% of matches carry rank data, so the rank files cover a smaller slice.
