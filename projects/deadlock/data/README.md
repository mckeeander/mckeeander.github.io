# Data: Deadlock items

Built by `../scripts/fetch.py` from the community API at https://api.deadlock-api.com.
Raw downloads live in `raw/` (not committed); `manifest.csv` records each one's URL,
query, fetch time, size and SHA-256.

## Rebuild

```sh
python scripts/fetch.py            # items + last 30 full days of item stats
python scripts/fetch.py --days 14  # a shorter window
```

## Files in `processed/`

| File | Rows | What it is |
|---|---|---|
| `items.csv` | one per upgrade, tier 5 excluded (227) | `id`, `name`, `shopable`, `item_slot_type` (weapon / vitality / spirit), `item_tier` (1–5), `cost`, `is_active_item`. Filter `shopable == True` for the 156 buyable items. |
| `item_stats.csv` | one per item bought in the window | `wins`, `losses`, `matches`, `players`, `sold`, average buy and sell times (seconds, and % of match length). Normal mode only. Joins to `items.csv` on `item_id = id`. |

## Known quirks

- Tier 5 items are dropped by `fetch.py`: they belong to a different game mode (cost 9999 placeholder, never bought in normal matches).
- Item stats (`properties` in the raw JSON) are nested tooltip values and aren't flattened yet.
- `item_stats` covers whatever patch was live in the window; a patch mid-window mixes versions.
