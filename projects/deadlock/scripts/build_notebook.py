#!/usr/bin/env python3
"""Write notebooks/deadlock_analysis.ipynb from the cells below (outputs are added by running it).

    python scripts/build_notebook.py && jupyter nbconvert --to notebook --execute --inplace notebooks/deadlock_analysis.ipynb

Keeping the source here makes the prose and code easy to diff; the notebook is what the site shows.
"""
from pathlib import Path

import nbformat as nbf

md, code = nbf.v4.new_markdown_cell, nbf.v4.new_code_cell
cells = []
M = lambda s: cells.append(md(s.strip()))
C = lambda s: cells.append(code(s.strip()))

M(r"""
Deadlock's shop has 156 items in four price tiers, and players argue constantly about which ones are worth buying. Most stats sites rank items by win rate: of the players who bought an item, how many won. I wanted to know whether win rate actually tells you what an item is worth, and if it doesn't, what the data can say instead.

> **The question.** Which Deadlock items actually help you win, and do players buy the right ones?

| Source | What it has | Coverage |
|---|---|---|
| **Item catalog** | Every shop item's name, tier, price and slot | Current patch |
| **Item stats** | Wins, losses and buy times for each item, split by purchase minute, net worth, rank, the buyer's hero and the enemy heroes | Normal-mode matches, Dec 1–17, 2026 |
| **Win probability added** | Each item compared with other purchases made in the same situation | Same matches |
| **Patch notes** | Which items changed on Nov 26 | Nov 5–25 vs Dec 1–17 |

All of it comes from [deadlock-api.com](https://deadlock-api.com), a community project that collects match data from the game. It isn't Valve's, and it only sees the matches it collects, but that's still about **45 million player-matches** in the main window. The data arrives already totaled per item, so I can't follow individual players; every number here is a total across many thousands of purchases.
""")

C(r"""
#| collapse
import numpy as np
import pandas as pd
import altair as alt
from pathlib import Path

DATA = Path("../data/processed")
A = DATA / "analysis"
load = lambda name: pd.read_csv(A / f"{name}.csv")
GREEN, INK, MUTED, LIGHT, BLUE = "#00934f", "#0c0c0c", "#66645e", "#b5b1a6", "#1d5bff"
TIERS = ["#7ccda4", "#2fae70", "#007f44", "#004425"]          # light to dark: tier 1 to 4

items = pd.read_csv(DATA / "items.csv")
shop = (items[items.shopable]
        .rename(columns={"id": "item_id"})[["item_id", "name", "item_slot_type", "item_tier", "cost"]])
heroes = load("heroes")

def item_table(window="post"):
    # One row per shop item: win rate, pick rate (share of player-matches that bought it) and WPA
    s = load(f"item_stats_{window}").merge(shop, on="item_id")
    s["wr"] = s.wins / (s.wins + s.losses)
    s["pick"] = s.matches / load(f"hero_stats_{window}").matches.sum()
    w = load(f"wpa_{window}")[["item_id", "wpa", "wpa_low", "wpa_high", "grade"]]
    return s.merge(w, on="item_id")

d = item_table()
pd.Series({"Shop items": len(d), "Player-matches": load("hero_stats_post").matches.sum(),
           "Item purchases": d.matches.sum()}).map("{:,}".format).to_frame("Dec 1–17")
""")

M(r"""
## The trap in win rates

Start with the plainest version of the question: do expensive items win more? Tier 4 items, the 6,400-soul ones, have an average win rate of **55%**. Tiers 1 to 3 all sit right around 50%. Taken at face value, that says the big items win games.

But look at what happens when you split each tier by *when* the item was bought:
""")

C(r"""
#| hide
#| caption: Win rate of item buyers by the minute they bought the item, for each price tier. Each line averages every item in the tier.
m = load("item_stats_by_minute").merge(shop, on="item_id")
m["phase"] = pd.cut(m.bucket, [-1, 9, 19, 29, 999], labels=["0–9", "10–19", "20–29", "30+"])
t = m.groupby(["item_tier", "phase"], observed=True)[["wins", "losses"]].sum().reset_index()
t["wr"] = t.wins / (t.wins + t.losses)
t["Tier"] = "Tier " + t.item_tier.astype(str)
base = alt.Chart(t).encode(
    x=alt.X("phase:O", title="Minute the item was bought", axis=alt.Axis(labelAngle=0)),
    y=alt.Y("wr:Q", title="Buyers' win rate", axis=alt.Axis(format="%"), scale=alt.Scale(domain=[0.46, 0.62])),
    color=alt.Color("Tier:N", scale=alt.Scale(range=TIERS), legend=alt.Legend(title=None, orient="top")),
    tooltip=["Tier:N", alt.Tooltip("phase:O", title="Minute"), alt.Tooltip("wr:Q", format=".1%", title="Win rate")])
rule = alt.Chart(pd.DataFrame({"y": [0.5]})).mark_rule(strokeDash=[4, 4]).encode(y=alt.Y("y:Q", scale=alt.Scale(zero=False)))
(rule + base.mark_line(point=alt.OverlayMarkDef(size=64, filled=True))).properties(
    title="The earlier you can afford it, the more you win", height=300)
""")

M(r"""
A tier 4 item bought before minute 10 goes with a **60%** win rate, and the same tier bought after minute 30 goes with 54%. Tier 3 drops from 54% to 48%. The cheap tier 1 items barely move.

That pattern is about the buyer, not the item. Nobody can afford a 6,400-soul item at minute 8 unless their game is already going well. Expensive items show up in winning games because winning players can afford them. Even the average across all items is **51.4%**, not 50%, because players who are ahead buy more items.

So win rate mixes up two things: what the item does, and who could afford it. Every question below depends on pulling those apart.
""")

M(r"""
## Three adjustments, and the one that matters

I tried three ways of comparing like with like, from simplest to most thorough:

1. **Same purchase time.** I re-weighted each item's win rate so that every item in a tier has the same mix of purchase minutes. If timing were the whole problem, this would fix it.
2. **Same net worth.** The API also reports each item's win rate weighted to a common spread of net worth at purchase, within each phase of the game.
3. **Win probability added (WPA).** The API compares every purchase with other purchases made in the same situation: same tier, same hero, same 10-minute window and the same estimated chance of winning at that moment, based on the net worth gap, objectives and who's dead. WPA is how many percentage points more often the buyer's team won than those comparable buyers. A WPA of +1 means the item's buyers won 1 point more often than buyers of other items in the same spot.

If an adjustment matters, it should reshuffle the rankings. Here's how closely each one ranks the items the same way raw win rate does (1 means an identical order):
""")

C(r"""
#| collapse
# 1. Same purchase time: re-weight each item's win rate to its tier's mix of purchase minutes (5-minute bins)
m["bin"] = (m.bucket.clip(upper=45) // 5) * 5
b = m.groupby(["item_id", "item_tier", "bin"], as_index=False)[["wins", "losses"]].sum()
b["n"] = b.wins + b.losses
b["wr"] = b.wins / b.n
mix = b.groupby(["item_tier", "bin"]).n.sum()
mix = mix / mix.groupby(level=0).transform("sum")
b["w"] = [mix[k] for k in zip(b.item_tier, b.bin)]
time_adj = b.groupby("item_id").apply(lambda g: np.average(g.wr, weights=g.w), include_groups=False).rename("wr_time")

# 2. Same net worth: the API's adjusted win rate per game phase, averaged over phases by purchases
f = load("item_flow_nodes")
f["n"] = f.wins + f.losses
nw_adj = f.groupby("item_id").apply(lambda g: np.average(g.adjusted_win_rate, weights=g.n), include_groups=False).rename("wr_networth")

d = d.merge(time_adj, on="item_id").merge(nw_adj, on="item_id")
measures = {"wr_time": "Same purchase time", "wr_networth": "Same net worth", "wpa": "Win probability added"}
pd.DataFrame({
    "Same order as win rate": [d[["wr", c]].corr("spearman").iloc[0, 1] for c in measures],
    "Tier 4 average": [f"{d[d.item_tier == 4][c].mean():.1%}" if c != "wpa" else f"{d[d.item_tier == 4].wpa.mean():+.2f} pts"
                       for c in measures],
}, index=list(measures.values())).round(2)
""")

M(r"""
Adjusting for purchase time changes almost nothing: the ranking stays 96% the same, and tier 4 still averages about 56%. Within a tier, *when* an item is bought isn't the problem. *Being ahead* is. Net worth gets part of the way: tier 4 falls to 53%. WPA, which compares buyers who had the same chance of winning, reshuffles the list almost completely, and tier 4's advantage disappears (its average WPA is about zero).

WPA comes from the API, and the API labels it experimental, so I tested it before relying on it. If it were mostly noise, an item's WPA would jump around from one month to the next. For the 149 items the Nov 26 patch didn't touch, WPA before the patch and after it correlates at **0.98**. That shows it's measuring something stable. It doesn't prove the something is right; the patch section below is a better test of that.

WPA has one blind spot to keep in mind: it doesn't know who's on the enemy team. That matters for counter items, which come up again in the rank and counter sections.

From here on, **WPA is my main measure of what an item is worth**, and pick rate (the share of players who buy an item) is my measure of what players *think* it's worth.
""")

M(r"""
## Which items are overrated, and which are underrated?

If players judged items perfectly, the most popular items would also have the highest WPA. Here's every shop item, by how often it's bought and how much it adds:
""")

C(r"""
#| hide
#| caption: Each dot is a shop item. Across: share of players who bought it (log scale). Up: win probability added, in percentage points. Green items are clearly better than comparable purchases, blue clearly worse, by the API's interval; labeled items are discussed below.
GRADE = {"clearly_better": "Clearly better", "clearly_worse": "Clearly worse"}
d["Verdict"] = d.grade.map(GRADE).fillna("Not clearly different")
label = ["Transcendent Cooldown", "Extra Regen", "Superior Cooldown", "Extra Spirit",
         "Cheat Death", "Heroic Aura", "Frenzy", "Torment Pulse", "Metal Skin", "Greater Expansion", "Mystic Expansion",
         "Spirit Resilience", "Counterspell"]
pts = alt.Chart(d).mark_circle(size=70, opacity=0.9, stroke="#fcf4e4", strokeWidth=1).encode(
    x=alt.X("pick:Q", title="Share of players who buy it", scale=alt.Scale(type="log", domain=[0.005, 0.6]),
            axis=alt.Axis(format="%", values=[0.01, 0.02, 0.05, 0.1, 0.2, 0.5])),
    y=alt.Y("wpa:Q", title="Win probability added (pts)", scale=alt.Scale(domain=[-3.6, 2.4])),
    color=alt.Color("Verdict:N", scale=alt.Scale(domain=["Clearly better", "Not clearly different", "Clearly worse"],
                                                 range=[GREEN, LIGHT, BLUE]),
                    legend=alt.Legend(title=None, orient="top")),
    tooltip=["name:N", alt.Tooltip("item_tier:O", title="Tier"), alt.Tooltip("pick:Q", format=".1%", title="Bought by"),
             alt.Tooltip("wr:Q", format=".1%", title="Win rate"), alt.Tooltip("wpa:Q", format="+.2f", title="WPA")])
txt = alt.Chart(d[d.name.isin(label)]).mark_text(align="left", dx=7, fontSize=11).encode(
    x="pick:Q", y="wpa:Q", text="name:N")
zero = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(strokeDash=[4, 4]).encode(y="y:Q")
(zero + pts + txt).properties(title="Players mostly buy the right things, with some loud exceptions", height=380)
""")

C(r"""
rho = d[["pick", "wpa"]].corr("spearman").iloc[0, 1]
share_worse = d[d.grade == "clearly_worse"].matches.sum() / d.matches.sum()
pd.Series({"Rank correlation, popularity vs. WPA": f"{rho:.2f}",
           "Share of purchases on clearly worse items": f"{share_worse:.1%}"}).to_frame("")
""")

M(r"""
The crowd is broadly right. More popular items tend to have higher WPA (a rank correlation of about **0.38**), and the most-bought items in the game, like Extra Spirit and Improved Spirit, sit near zero: they're fine and nothing more. About **11%** of all purchases go to items that are clearly worse than the alternatives, which is the share of the shop budget I'd call wasted.

The mistakes cluster into two families.

**Overrated: cooldown and healing.** These items are more popular than most items in their tier, yet clearly worse than comparable purchases:
""")

C(r"""
#| label: Popular but clearly worse
d["pick_pct_in_tier"] = d.groupby("item_tier").pick.rank(pct=True)
show = lambda x: (x[["name", "item_tier", "pick", "wr", "wpa"]]
                  .rename(columns={"name": "Item", "item_tier": "Tier", "pick": "Bought by", "wr": "Win rate", "wpa": "WPA"})
                  .style.format({"Bought by": "{:.1%}", "Win rate": "{:.1%}", "WPA": "{:+.2f}"}).hide(axis="index"))
show(d[(d.pick_pct_in_tier >= 0.5) & (d.grade == "clearly_worse")].sort_values("pick", ascending=False))
""")

M(r"""
Transcendent Cooldown is bought in more than one in five player-matches and costs its buyers about a point of win probability. Superior Cooldown and Compress Cooldown, two of the ten most-bought items in the game, also come out negative (they're graded "worse" rather than "clearly worse", so they miss this table). Extra Regen, Healing Booster and Leech are the healing version of the same story. Notice the win-rate column: Transcendent Cooldown, Leech and Capacitor all have *above-average* win rates. A win-rate ranking would recommend them.

**Underrated: a handful of rare tier 3 and 4 items.** These are bought by fewer players than most items in their tier, but clearly beat comparable purchases:
""")

C(r"""
#| label: Rare but clearly better
show(d[(d.pick_pct_in_tier < 0.5) & (d.grade == "clearly_better")].sort_values("wpa", ascending=False))
""")

M(r"""
And a few items flip completely depending on which measure you use. Active Reload and Phantom Strike are in the top quarter of their tiers by win rate and clearly negative by WPA. Spirit Shielding and Dispel Magic are in the bottom quarter by win rate and positive by WPA. Ranking by win rate gets all four backwards.
""")

M(r"""
## Does timing matter more than the item?

The first chart made timing look huge: the same tier's win rate moved 6 points between early and late purchases. Here is the same comparison in WPA, which compares each purchase with others made at the same point in the game and at the same chance of winning:
""")

C(r"""
#| hide
#| caption: Average win probability added by purchase time, for each price tier (weighted by purchases). Tier-and-time cells with fewer than 100,000 purchases are left out.
wm = load("wpa_by_minute").merge(shop, on="item_id")
wm = wm[wm.bucket <= 30]
tw = (wm.groupby(["item_tier", "bucket"])
        .apply(lambda g: pd.Series({"wpa": np.average(g.wpa, weights=g.purchases), "n": g.purchases.sum()}),
               include_groups=False).reset_index())
tw = tw[tw.n >= 100_000]
tw["phase"] = tw.bucket.map({0: "0–9", 10: "10–19", 20: "20–29", 30: "30+"})
tw["Tier"] = "Tier " + tw.item_tier.astype(str)
line = alt.Chart(tw).mark_line(point=alt.OverlayMarkDef(size=64, filled=True)).encode(
    x=alt.X("phase:O", title="Minute the item was bought", axis=alt.Axis(labelAngle=0), sort=["0–9", "10–19", "20–29", "30+"]),
    y=alt.Y("wpa:Q", title="Win probability added (pts)", scale=alt.Scale(domain=[-1.5, 1.5])),
    color=alt.Color("Tier:N", scale=alt.Scale(range=TIERS), legend=alt.Legend(title=None, orient="top")),
    tooltip=["Tier:N", alt.Tooltip("phase:O", title="Minute"), alt.Tooltip("wpa:Q", format="+.2f", title="WPA"),
             alt.Tooltip("n:Q", format=",", title="Purchases")])
(zero + line).properties(title="Compared fairly, timing mostly stops mattering", height=280)
""")

C(r"""
#| collapse
# For each item: how far its raw win rate moves across purchase times, and how far its WPA moves
r = m.assign(b=(m.bucket // 10 * 10).clip(upper=30)).groupby(["name", "b"])[["wins", "losses"]].sum()
r = (r.wins / (r.wins + r.losses)).unstack()
w = wm[wm.purchases >= 50_000].pivot_table(index="name", columns="bucket", values="wpa")
spread = pd.Series({
    "Raw win rate (pts)": ((r.max(axis=1) - r.min(axis=1)) * 100).median(),
    "WPA (pts)": (w.max(axis=1) - w.min(axis=1)).median(),
    "Typical WPA margin of error (pts)": ((wm.wpa_high - wm.wpa_low) / 2)[wm.purchases >= 50_000].median(),
}).round(1)
spread.to_frame("Median item")
""")

M(r"""
For a typical item, raw win rate moves about **6 points** depending on when it's bought. WPA moves about **0.7 points**, and each of those WPA estimates has a margin of error of about ±0.4, so much of that small movement is noise. So for most items, the timing effect in win rates is the "who's ahead" effect again. Buying an item early doesn't make it stronger; being able to buy it early means you were already doing well.

The exceptions are worth knowing. These items are worth clearly more early than late, even after the adjustment:
""")

C(r"""
#| label: Worth more early
early = w[[0, 10, 20, 30]].rename(columns={0: "0–9 min", 10: "10–19", 20: "20–29", 30: "30+"})
early["Early minus late"] = early.iloc[:, :2].max(axis=1) - early.iloc[:, 2:].min(axis=1)
pick = ["Torment Pulse", "Weapon Shielding", "Spirit Shielding", "Fortitude", "Decay", "Rapid Recharge"]
early.loc[pick].rename_axis(index=None, columns=None).style.format("{:+.1f}", na_rep="–")
""")

M(r"""
Torment Pulse is the standout. It's the best item in the game by overall WPA (+2.1), and it's worth about +5 when bought before minute 10, against about +1 after minute 20. The shielding items and Fortitude follow the same shape: good early, roughly neutral late. If you're going to buy these, buy them first.

Tier 3's bump before minute 10 in the chart is mostly Torment Pulse. Tier 4 purchases before minute 10 are too rare to show.
""")

M(r"""
## Do better players buy differently?

Only about 18% of matches in the data carry rank information, which still leaves millions of purchases. I split them into three brackets by the average rank of all 12 players: **low** (Initiate to Sentinel), **mid** (Mystic to Oracle) and **high** (Phantom and up).

Mostly, every rank buys the same things: the order of item popularity in low-rank and high-rank matches correlates at **0.91**. The differences that do exist have a clear theme:
""")

C(r"""
#| hide
#| caption: Share of players buying each item in low-rank and high-rank matches, for the items whose popularity changes most with rank. Color shows the item's WPA in high-rank matches.
R = {}
for k in ["low", "mid", "high"]:
    s = load(f"item_stats_rank_{k}").merge(shop, on="item_id")
    R[k] = (s.set_index("name").matches / load(f"hero_stats_rank_{k}").matches.sum())
P = pd.DataFrame(R)
wb = load("wpa_by_badge").merge(shop, on="item_id")
wb = wb[wb.bucket > 0]
wb["bracket"] = pd.cut(wb.bucket, [0, 45, 85, 200], labels=["low", "mid", "high"])
W = (wb.groupby(["name", "bracket"], observed=True)
       .apply(lambda g: np.average(g.wpa, weights=g.purchases), include_groups=False).unstack())
P = P.join(W, rsuffix="_wpa")
P["ratio"] = P.high / P.low
moves = pd.concat([P.nsmallest(8, "ratio"), P.nlargest(8, "ratio")]).reset_index().rename(columns={"index": "name"})
moves["Side"] = np.where(moves.ratio < 1, "More popular at low rank", "More popular at high rank")
order = moves.sort_values("ratio").name.tolist()
moves["verdict"] = np.select([moves.high_wpa >= 0.5, moves.high_wpa <= -0.5], ["WPA +0.5 or more", "WPA −0.5 or less"], "In between")
long = moves.melt(["name", "high_wpa", "verdict", "Side"], ["low", "high"], "Rank", "pick")
long["Rank"] = long.Rank.map({"low": "Low rank", "high": "High rank"})
y = alt.Y("name:N", sort=order, title=None)
link = alt.Chart(moves).mark_rule(color=LIGHT, strokeWidth=2).encode(y=y, x="low:Q", x2="high:Q")
dots = alt.Chart(long).mark_point(size=80, filled=True, strokeWidth=1.5).encode(
    y=y, x=alt.X("pick:Q", title="Share of players who buy it", axis=alt.Axis(format="%")),
    shape=alt.Shape("Rank:N", scale=alt.Scale(domain=["Low rank", "High rank"], range=["circle", "diamond"]),
                    legend=alt.Legend(title=None, orient="top")),
    color=alt.Color("verdict:N", scale=alt.Scale(domain=["WPA +0.5 or more", "In between", "WPA −0.5 or less"],
                                                 range=[GREEN, LIGHT, BLUE]), legend=alt.Legend(title="At high rank", orient="top")),
    tooltip=["name:N", "Rank:N", alt.Tooltip("pick:Q", format=".1%", title="Bought by"),
             alt.Tooltip("high_wpa:Q", format="+.2f", title="WPA, high rank")])
(link + dots).properties(title="Low ranks buy sustain; high ranks buy answers", height=430)
""")

C(r"""
pd.Series({
    "Rank correlation of popularity, low vs. high rank": P[["low", "high"]].corr("spearman").iloc[0, 1],
    "Popularity shift with rank vs. WPA at low rank": np.corrcoef(np.log(P.ratio), P.low_wpa)[0, 1],
    "Popularity shift with rank vs. WPA at high rank": np.corrcoef(np.log(P.ratio), P.high_wpa)[0, 1],
}).round(2).to_frame("Correlation")
""")

M(r"""
**Low-rank players buy more healing and cooldown**: Radiant Regeneration, Healing Tempo, Leech, Mystic Regeneration and Transcendent Cooldown are two to four times as common at low rank. **High-rank players buy more counters**: Warp Stone, Battle Vest, Counterspell, Slowing Hex, Dispel Magic and Unstoppable, items that answer what the enemy is doing.

I expected high-rank players to simply avoid the bad items. They don't. How much an item's popularity shifts with rank has essentially **no relationship** with its WPA (correlations of about −0.1). Some low-rank favorites really are traps: Transcendent Cooldown and Leech are about −1 at every rank. But several high-rank favorites score badly too: Counterspell is around −2 in high-rank matches, and Warp Stone and Slowing Hex are negative everywhere.

That's where WPA's blind spot matters. A counter item gets bought *because* the enemy team has something dangerous, and WPA doesn't see the enemy team. So it compares a Counterspell buyer facing a scary lineup with players who bought something else against an easier one. That would make counter items look worse than they are. My read: high-rank players' extra counter-buying is probably not a mistake, but this data can't prove it either way.
""")

M(r"""
## Ascendant and up

The top two ranks, Ascendant and Eternus, are a small slice of the data: about **16,000 matches** (195,000 player-matches) where the average rank was Ascendant 1 or higher. That's enough to compare items, but each WPA estimate is nearly three times as uncertain as for all ranks, and 110 of the 156 items can't be called clearly better or worse here. So this section sticks to the items that are clear. WPA here compares Ascendant buyers only with other Ascendant buyers.

Ascendant players buy roughly the same things as everyone else (popularity correlates at 0.91 with all ranks), and items are worth roughly the same (WPA correlates at 0.72, lower mostly because of the noise). The differences:
""")

C(r"""
#| hide
#| caption: Share of players buying each item, all ranks vs. Ascendant and up, for the items whose popularity changes most. Color shows the item's WPA among Ascendant-and-up players.
asc = load("item_stats_rank_asc").merge(shop, on="item_id")
asc["pick_asc"] = asc.matches / load("hero_stats_rank_asc").matches.sum()
wa = load("wpa_rank_asc")[["item_id", "wpa", "wpa_low", "wpa_high", "grade"]].add_suffix("_asc").rename(columns={"item_id_asc": "item_id"})
X = d[["item_id", "name", "item_tier", "pick", "wpa", "grade"]].merge(asc[["item_id", "pick_asc"]], on="item_id").merge(wa, on="item_id")
X["ratio"] = X.pick_asc / X.pick
mv = pd.concat([X.nsmallest(8, "ratio"), X.nlargest(8, "ratio")])
mv["verdict"] = mv.grade_asc.map({"clearly_better": "Clearly better", "clearly_worse": "Clearly worse"}).fillna("Not clearly different")
order = mv.sort_values("ratio").name.tolist()
lg = mv.melt(["name", "verdict", "wpa_asc"], ["pick", "pick_asc"], "who", "share")
lg["who"] = lg.who.map({"pick": "All ranks", "pick_asc": "Ascendant+"})
y = alt.Y("name:N", sort=order, title=None)
link = alt.Chart(mv).mark_rule(color=LIGHT, strokeWidth=2).encode(y=y, x="pick:Q", x2="pick_asc:Q")
pts = alt.Chart(lg).mark_point(size=80, filled=True).encode(
    y=y, x=alt.X("share:Q", title="Share of players who buy it", axis=alt.Axis(format="%")),
    shape=alt.Shape("who:N", scale=alt.Scale(domain=["All ranks", "Ascendant+"], range=["circle", "diamond"]),
                    legend=alt.Legend(title=None, orient="top")),
    color=alt.Color("verdict:N", scale=alt.Scale(domain=["Clearly better", "Not clearly different", "Clearly worse"],
                                                 range=[GREEN, LIGHT, BLUE]), legend=alt.Legend(title="At Ascendant+", orient="top")),
    tooltip=["name:N", "who:N", alt.Tooltip("share:Q", format=".1%", title="Bought by"),
             alt.Tooltip("wpa_asc:Q", format="+.2f", title="WPA, Ascendant+")])
(link + pts).properties(title="Ascendant players skip the sustain traps and stack counters", height=430)
""")

M(r"""
**They skip most of the overall traps.** Transcendent Cooldown drops from 22% of players to 6%, Leech and Mystic Regeneration to about a third of their usual rate, and Radiant Regeneration to a sixth. And when Ascendant players do buy Transcendent Cooldown, Superior Cooldown or Leech, it doesn't cost them: all three come out close to zero at this rank. That fits a simple story: the cooldown items aren't bad, they're bad as a default. Ascendant players seem to buy them only when the hero and the game call for them.

**They buy counters twice as often, and some still don't pay off.** Battle Vest goes from 23% of players to 45%; Dispel Magic, Warp Stone, Slowing Hex and Counterspell all roughly double. Dispel Magic earns its place (+0.6). Counterspell is clearly worse even here (−1.8), and Metal Skin, bought *more* at Ascendant, is still at −2.7. The enemy-team blind spot from earlier applies here too, so I'd treat the counter items' scores as a floor.

The net result surprised me: the share of Ascendant purchases going to items that are clearly worse overall is about **11%**, the same as at every other rank. Top players trade one kind of questionable item for another.

These are the items that are clearly better among Ascendant-and-up players:
""")

C(r"""
#| label: Ascendant+ must-buys
(X[X.grade_asc == "clearly_better"].sort_values("wpa_asc", ascending=False)
   [["name", "item_tier", "pick_asc", "wpa_asc", "wpa_low_asc", "wpa_high_asc", "wpa"]]
   .rename(columns={"name": "Item", "item_tier": "Tier", "pick_asc": "Bought by", "wpa_asc": "WPA",
                    "wpa_low_asc": "Low", "wpa_high_asc": "High", "wpa": "WPA, all ranks"})
   .style.format({"Bought by": "{:.1%}", "WPA": "{:+.2f}", "Low": "{:+.1f}", "High": "{:+.1f}", "WPA, all ranks": "{:+.2f}"})
   .hide(axis="index"))
""")

M(r"""
"Low" and "High" are the ends of the API's interval. Frenzy and Healing Tempo top the list but are rare at this rank, so their intervals are wide; I'd trust the next group more. **Spellbreaker, Cheat Death, Silencer and Juggernaut** are all clearly better with tighter intervals, and **Greater Expansion, Torment Pulse and Escalating Exposure** are good at every rank.

And the ones that are clearly worse, even at the top:
""")

C(r"""
#| label: Ascendant+ traps
(X[X.grade_asc == "clearly_worse"].sort_values("wpa_asc")
   [["name", "item_tier", "pick_asc", "wpa_asc", "wpa_low_asc", "wpa_high_asc", "wpa"]]
   .rename(columns={"name": "Item", "item_tier": "Tier", "pick_asc": "Bought by", "wpa_asc": "WPA",
                    "wpa_low_asc": "Low", "wpa_high_asc": "High", "wpa": "WPA, all ranks"})
   .style.format({"Bought by": "{:.1%}", "WPA": "{:+.2f}", "Low": "{:+.1f}", "High": "{:+.1f}", "WPA, all ranks": "{:+.2f}"})
   .hide(axis="index"))
""")

M(r"""
Most of these are bad at every rank. Two are worth calling out: **Cultist Sacrifice**, bought by 12% of Ascendant players and worse here (−2.2) than overall, and **Quicksilver Reload**, bought by 20%, close to neutral overall but clearly negative at this rank.

The hero-by-hero breakdown below uses all ranks. At Ascendant the hero-and-item combinations get too thin to say much: a typical hero has about 4,000 Ascendant player-matches in this window.
""")

M(r"""
## What counters what?

The enemy-hero split lets me ask two separate questions about each item and each enemy hero: do players buy the item more against that hero, and do its buyers do better against that hero than you'd expect?

Players clearly counter-buy. These are the item–hero pairs where the item is bought most out of proportion:
""")

C(r"""
#| collapse
e = load("item_stats_by_enemy").merge(shop, on="item_id").merge(heroes.rename(columns={"hero_id": "bucket"}), on="bucket")
e["n"] = e.wins + e.losses
e["wr"] = e.wins / e.n
T = e.n.sum()
by_item, by_hero = e.groupby("item_id"), e.groupby("hero")
# How much more often the item is bought when this hero is on the enemy team
e["buy_lift"] = (e.n / e.hero.map(by_hero.n.sum())) / (e.item_id.map(by_item.n.sum()) / T)
# Buyers' win rate against this hero, compared with (a) the item's usual win rate and (b) how much this hero
# lowers every buyer's win rate. Positive = the item does better against this hero than you'd expect.
item_wr = by_item.wins.sum() / by_item.n.sum()
hero_wr = by_hero.wins.sum() / by_hero.n.sum()
e["wr_lift"] = (e.wr - e.item_id.map(item_wr)) - (e.hero.map(hero_wr) - e.wins.sum() / T)
big = e[e.n >= 20_000]
counter_corr = big[["buy_lift", "wr_lift"]].corr().iloc[0, 1]
(big.nlargest(10, "buy_lift")[["name", "hero", "buy_lift", "wr_lift"]]
    .rename(columns={"name": "Item", "hero": "Enemy hero", "buy_lift": "Bought vs. usual", "wr_lift": "Lift (pts)"})
    .assign(**{"Lift (pts)": lambda x: x["Lift (pts)"] * 100})
    .style.format({"Bought vs. usual": "{:.1f}×", "Lift (pts)": "{:+.1f}"}).hide(axis="index"))
""")

M(r"""
Metal Skin is bought 2.6 times as often when Haze is on the other team, and Knockdown 2.3 times as often against Vindicta. Rebuttal shows up against Abrams, Billy and Baba. Players know their matchups.

Whether it works is another matter. Phantom Strike, bought 1.7 times as often against Vindicta, does 2.3 points *worse* than expected against her. Across every item–hero pair with at least 20,000 purchases, buying an item more against a hero has almost **no relationship** with doing better against that hero (a correlation of about 0.05). Most counter-buys come out within a point of expected, in either direction.

The clearest exception is a good one. Metal Skin has the worst WPA of any item in the game (−3.4). Against Haze, it has the largest win-rate lift in the whole data set:
""")

C(r"""
#| hide
#| caption: Metal Skin buyers' win rate against each enemy hero, compared with what you'd expect from Metal Skin's usual win rate and that hero's strength. The five highest and five lowest heroes are shown.
ms = e[e.name == "Metal Skin"].copy()
ms = pd.concat([ms.nlargest(5, "wr_lift"), ms.nsmallest(5, "wr_lift")])
ms["pts"] = ms.wr_lift * 100
ms["Haze"] = np.where(ms.hero == "Haze", "Haze", "Other")
alt.Chart(ms).mark_bar(cornerRadiusEnd=4, height=16).encode(
    y=alt.Y("hero:N", sort="-x", title=None),
    x=alt.X("pts:Q", title="Win rate against this hero vs. expected (pts)"),
    color=alt.Color("Haze:N", scale=alt.Scale(domain=["Haze", "Other"], range=[GREEN, LIGHT]), legend=None),
    tooltip=[alt.Tooltip("hero:N", title="Enemy hero"), alt.Tooltip("wr:Q", format=".1%", title="Metal Skin buyers' win rate"),
             alt.Tooltip("pts:Q", format="+.1f", title="vs. expected"), alt.Tooltip("n:Q", format=",", title="Purchases")]
).properties(title="Metal Skin is a bad item, except against Haze", height=300)
""")

M(r"""
I want to be careful with this one. Metal Skin buyers still *lose* most games against Haze: they win 37%, a little *less* than Metal Skin's 38.5% overall. Haze is one of the strongest heroes in this window, and facing him usually drags a player's win rate down by several points. Metal Skin buyers lose only about 1.5 points to him. So the item doesn't win the Haze matchup; it **softens** it, by about 3 points against what you'd expect.

Metal Skin's terrible overall WPA is part of the same story. It's bought mostly by players who are losing, and often against the wrong heroes. Against Pocket, Mina and Sinclair, its buyers do worse than expected.

These figures can still be skewed the same way WPA can: players may buy Metal Skin *because* Haze is already winning, which would make it look worse than it is, not better. So I read the Haze result as a lower bound.
""")

M(r"""
## Hero by hero

The API can also compute WPA separately for each hero, comparing a hero's buyers of an item with that same hero's buyers of other items in the same situation. When a hero rarely buys an item, the API pulls the estimate toward the item's overall value, so a handful of lucky games can't make a pair look great.

### Build direction comes first

Before individual items, one pattern dominates: for many heroes, a whole *category* of items loses. Here's each hero's average WPA for weapon, spirit and vitality items, weighted by how often each item is bought on that hero:
""")

C(r"""
#| hide
#| caption: Average win probability added of each item type on each hero, weighted by purchases. Heroes are sorted from most spirit-leaning (top) to most gun-leaning (bottom).
hi = (load("item_stats_by_hero").rename(columns={"bucket": "hero_id"})
        .merge(load("hero_stats_post")[["hero_id", "matches"]].rename(columns={"matches": "hero_matches"}), on="hero_id")
        .merge(shop, on="item_id").merge(heroes, on="hero_id"))
hi["pick"] = hi.matches / hi.hero_matches
wh = load("wpa_by_hero").rename(columns={"bucket": "hero_id"})[["item_id", "hero_id", "wpa", "wpa_low", "wpa_high", "grade", "purchases"]]
hi = hi.merge(wh, on=["item_id", "hero_id"]).merge(d[["item_id", "wpa"]].rename(columns={"wpa": "wpa_all"}), on="item_id")
slot = (hi.groupby(["hero", "item_slot_type"])
          .apply(lambda g: np.average(g.wpa, weights=g.matches), include_groups=False).rename("wpa").reset_index())
gap = slot.pivot(index="hero", columns="item_slot_type", values="wpa")
hero_order = (gap.weapon - gap.spirit).sort_values().index.tolist()
slot["Type"] = slot.item_slot_type.str.capitalize()
base_ = alt.Chart(slot).encode(
    y=alt.Y("hero:N", sort=hero_order, title=None),
    x=alt.X("Type:N", sort=["Weapon", "Spirit", "Vitality"], title=None, axis=alt.Axis(orient="top", labelAngle=0)))
cells = base_.mark_rect(stroke="#fcf4e4", strokeWidth=2).encode(
    color=alt.Color("wpa:Q", title="WPA (pts)", scale=alt.Scale(domain=[-3, -1.5, 0, 1.5, 3], range=[BLUE, "#8ea6ec", "#c9c6bd", "#7ccda4", GREEN], clamp=True, interpolate="rgb"),
                    legend=alt.Legend(orient="top", gradientLength=220)),
    tooltip=["hero:N", "Type:N", alt.Tooltip("wpa:Q", format="+.2f", title="Average WPA")])
nums = base_.mark_text(fontSize=11).encode(text=alt.Text("wpa:Q", format="+.1f"),
    color=alt.condition("abs(datum.wpa) > 2", alt.value("#ffffff"), alt.value(INK)))
(cells + nums).properties(title="Some heroes should never build gun, and some should never build spirit", height=alt.Step(18))
""")

M(r"""
For spirit and melee heroes the message is blunt. On **Baba**, weapon items average about **−4.3** points; on **Apollo**, **McGinnis**, **Lady Geist**, **Solomon** and **Kelvin**, −2 to −3.5. The reverse holds for the gun heroes at the bottom: spirit items cost **Venator**, **Drifter**, **Calico** and **Silver** players about 0.6 to 1.2 points. Vitality items come out slightly positive on almost everyone.

This also explains why some single-item numbers below look so extreme. WPA compares an item with other items bought by the same hero in the same situation. If Baba players who go spirit win far more than Baba players who go gun, every spirit item looks great and every gun item looks terrible. So for heroes at the top and bottom of this chart, an item's number says as much about **the build it belongs to** as about the item itself. That's still useful advice: on Baba, don't buy the gun items.

### Must-buys and traps for every hero

For each hero, here's the item with the highest WPA among items at least 10% of its players buy, and the one with the lowest. "Must-buy" here means clearly better than comparable purchases; "trap" means clearly worse.
""")

C(r"""
#| label: Best and worst common item, by hero
common = hi[hi.pick >= 0.10]
best = (common[common.grade == "clearly_better"].sort_values("wpa", ascending=False)
          .groupby("hero").head(1).set_index("hero")[["name", "pick", "wpa"]])
worst = (common[common.grade == "clearly_worse"].sort_values("wpa")
           .groupby("hero").head(1).set_index("hero")[["name", "pick", "wpa"]])
table = best.join(worst, lsuffix="_b", rsuffix="_w").sort_index()
table.columns = ["Must-buy", "Bought by", "WPA", "Trap", "Bought by ", "WPA "]
table.rename_axis(None).style.format({"Bought by": "{:.0%}", "WPA": "{:+.1f}", "Bought by ": "{:.0%}", "WPA ": "{:+.1f}"})
""")

M(r"""
A few that stand out:

- **Victor and Torment Pulse.** Two-thirds of Victor players already buy it, and it's worth +3.7 points on him. Kelvin (+3.8), Apollo (+2.9) and Graves (+2.5) get almost as much from it. Torment Pulse is a close-range spirit item, and the heroes who buy it are the ones who fight up close: it's in 85% of Mo & Krill builds and almost none on Haze, Vindicta, Wraith or Grey Talon.
- **Common traps.** Pocket's Swift Striker is bought by 58% of Pocket players at −3.2. Nurse Harrow's Ricochet (35%, −2.2), The Doorman's Opening Rounds (38%, −1.8) and Viscous's Healing Rite (30%, −2.9) are other popular buys that cost their heroes.
- **The general traps get specific.** Extra Regen is the worst common item for Abrams, Billy, Kelvin, Mo & Krill and Yamato, and Transcendent Cooldown for Grey Talon, Holliday and Paradox.

To look up any hero, pick one from the menu. The chart shows the six highest and six lowest WPA items among those at least 3% of the hero's players buy:
""")

C(r"""
#| hide
#| caption: Pick a hero to see the items that most raise and most lower its players' chances, among items at least 3% of its players buy. Green and blue are clearly better and clearly worse than comparable purchases on that hero.
pool = hi[hi.pick >= 0.03].copy()
pool["rank_top"] = pool.groupby("hero").wpa.rank(ascending=False)
pool["rank_bot"] = pool.groupby("hero").wpa.rank()
pick12 = pool[(pool.rank_top <= 6) | (pool.rank_bot <= 6)].copy()
pick12["Verdict"] = pick12.grade.map(GRADE).fillna("Not clearly different")
pick12 = pick12[["hero", "name", "pick", "wpa", "wpa_low", "wpa_high", "Verdict", "item_tier"]]
choose = alt.param(name="hero_pick", value="Victor",
                   bind=alt.binding_select(options=sorted(pick12.hero.unique()), name="Hero "))
bars = alt.Chart(pick12).transform_filter(alt.datum.hero == choose).mark_bar(cornerRadiusEnd=4, height=14).encode(
    y=alt.Y("name:N", sort="-x", title=None, axis=alt.Axis(minExtent=165)),
    x=alt.X("wpa:Q", title="WPA on this hero (pts)"),
    color=alt.Color("Verdict:N", scale=alt.Scale(domain=["Clearly better", "Not clearly different", "Clearly worse"],
                                                 range=[GREEN, LIGHT, BLUE]), legend=alt.Legend(title=None, orient="top")),
    tooltip=[alt.Tooltip("name:N", title="Item"), alt.Tooltip("item_tier:O", title="Tier"),
             alt.Tooltip("pick:Q", format=".0%", title="Bought by"), alt.Tooltip("wpa:Q", format="+.2f", title="WPA"),
             alt.Tooltip("wpa_low:Q", format="+.1f", title="Low"), alt.Tooltip("wpa_high:Q", format="+.1f", title="High")])
bars.add_params(choose).properties(title="Best and worst items for one hero", height=330)
""")

M(r"""
### Items that are bad, or good, on almost everyone

Some items don't depend on the hero at all. Counting only hero-and-item pairs with at least 3,000 purchases:
""")

C(r"""
#| label: Consistent across heroes
cnt = (hi[hi.purchases >= 3000].groupby("name")
         .agg(Heroes=("hero", "size"), Worse=("grade", lambda g: (g == "clearly_worse").sum()),
              Better=("grade", lambda g: (g == "clearly_better").sum())))
worse8 = cnt.sort_values("Worse", ascending=False).head(8)
better8 = cnt.sort_values("Better", ascending=False).head(8)
pd.concat([worse8.assign(Pattern="Clearly worse on most heroes"), better8.assign(Pattern="Clearly better on most heroes")]) \
  .reset_index().rename(columns={"name": "Item", "Worse": "Clearly worse on", "Better": "Clearly better on"}) \
  [["Pattern", "Item", "Heroes", "Clearly worse on", "Clearly better on"]].style.hide(axis="index")
""")

M(r"""
**Metal Skin is clearly worse on all 44 heroes**, and Disarming Hex, Rusted Barrel and Cursed Relic on 43. Those are the closest thing in the data to items that consistently lower your odds no matter who you play. Healing Rite, Knockdown, Golden Goose Egg, Plated Armor and Counterspell aren't far behind.

On the other side, **Spirit Resilience is clearly better on 35 heroes and clearly worse on none**. Spellbreaker, Enchanter's Emblem and Healbane are clearly better on 25 or more. If you're unsure what to buy, those are safe.
""")

M(r"""
## Do patches change what players buy?

The Nov 26 patch nerfed six items (Express Shot, Sharpshooter, Capacitor, Dispel Magic, Cheat Death and Spirit Burn) and buffed one (Healing Nova). It also changed things for every item at once: hero health, soul income and comeback bonuses. Comparing the three weeks before the patch with the two and a half weeks after gives a natural experiment, and a fair test of whether WPA picks up real changes.

The general changes move every item a little, so the 149 untouched items are the baseline:
""")

C(r"""
#| hide
#| caption: Change in each item's WPA from Nov 5–25 to Dec 1–17. Each of the seven items the Nov 26 patch changed has its own row; the bottom row is the 149 items it didn't change.
pre = item_table("pre")
x = d.merge(pre[["item_id", "wpa", "pick"]], on="item_id", suffixes=("", "_pre"))
x["d_wpa"] = x.wpa - x.wpa_pre
x["d_pick"] = x.pick / x.pick_pre - 1
NERF = ["Express Shot", "Sharpshooter", "Capacitor", "Dispel Magic", "Cheat Death", "Spirit Burn"]
x["Change"] = np.where(x.name.isin(NERF), "Nerfed", np.where(x.name == "Healing Nova", "Buffed", "Unchanged"))
x["row"] = np.where(x.Change == "Unchanged", "149 unchanged items", x.name)
rows = x[x.Change != "Unchanged"].sort_values(["Change", "d_wpa"], ascending=[False, True]).row.tolist() + ["149 unchanged items"]
x["jitter"] = np.random.default_rng(1).uniform(-1, 1, len(x)) * (x.Change == "Unchanged")
dots = alt.Chart(x).mark_circle(size=70, opacity=0.9, stroke="#fcf4e4", strokeWidth=1).encode(
    x=alt.X("d_wpa:Q", title="Change in WPA after the patch (pts)"),
    y=alt.Y("row:N", title=None, sort=rows),
    yOffset=alt.YOffset("jitter:Q", scale=alt.Scale(domain=[-1.6, 1.6])),
    color=alt.Color("Change:N", scale=alt.Scale(domain=["Nerfed", "Buffed", "Unchanged"], range=[BLUE, GREEN, LIGHT]),
                    legend=alt.Legend(title=None, orient="top")),
    tooltip=["name:N", "Change:N", alt.Tooltip("wpa_pre:Q", format="+.2f", title="WPA before"),
             alt.Tooltip("wpa:Q", format="+.2f", title="WPA after"), alt.Tooltip("d_wpa:Q", format="+.2f", title="Change")])
zero_v = alt.Chart(pd.DataFrame({"x": [0]})).mark_rule(strokeDash=[4, 4]).encode(x="x:Q")
(zero_v + dots).properties(title="Five of six nerfed items lost value", height=320)
""")

C(r"""
#| collapse
# Permutation test: how often would 6 items drawn at random from the unchanged ones drop this much?
rng = np.random.default_rng(0)
unchanged = x[x.Change == "Unchanged"]
nerfed = x[x.Change == "Nerfed"]
def p_value(col):
    obs = nerfed[col].mean()
    sims = np.array([rng.choice(unchanged[col].values, len(nerfed), replace=False).mean() for _ in range(100_000)])
    return obs, unchanged[col].mean(), (sims <= obs).mean()
pd.DataFrame([p_value("d_wpa"), p_value("d_pick")], columns=["Nerfed", "Unchanged", "p"],
             index=["WPA change (pts)", "Pick rate change"]).round(3)
""")

M(r"""
Five of the six nerfed items lost WPA, and four of them dropped more than 80% of the untouched items did. On average the nerfed items fell by **0.14 points** while untouched items didn't move. Six items is a small group, so I checked it with a permutation test: drawing six untouched items at random 100,000 times, a drop that large came up only about **1.5% of the time**. The one buffed item, Healing Nova, went up slightly.

That's good evidence that WPA picks up real changes in item strength: the designers said these items got weaker, and WPA agrees without being told. Cheat Death is the exception: its cooldown went from 90 to 105 seconds and its WPA didn't move.

Players reacted less than the numbers did. Nerfed items lost about 6% of their buyers on average, against no change for the rest, but that isn't clearly more than chance (p ≈ 0.12). Capacitor and Express Shot lost the most buyers, about 15%. Dispel Magic gained buyers despite its nerf, and it's still one of the better tier 3 items.

The biggest WPA drops among *untouched* items were mostly armor: Bullet Resilience, Weapon Shielding, Metal Skin and Plated Armor. The patch's general changes to hero health and gun damage could explain that, but the data can't tell me which change did it.
""")

M(r"""
## What it adds up to

1. **Win rate mostly measures who could afford the item.** Tier 4 items win 55% of the time because players who are ahead buy them. Compared fairly, with win probability added, tier 4's edge disappears, and the item rankings change almost completely.
2. **Players mostly buy the right things, except cooldown and healing.** Popular items tend to be good ones, but Transcendent, Superior and Compress Cooldown, Extra Regen, Healing Booster and Leech are all popular and all lose value. About 11% of purchases go to items that are clearly worse than the alternatives.
3. **Timing matters less than it looks, with a few real early-game items.** For most items the early-purchase advantage is the "already ahead" effect. Torment Pulse, the shielding items and Fortitude are real exceptions: worth clearly more in the first 10 to 20 minutes.
4. **Better players buy differently, not better.** Low ranks buy sustain; high ranks buy counters. Ascendant players skip most of the cooldown and healing traps, but put the same 11% of purchases into clearly worse items, mostly counters.
5. **What to buy depends on the hero, starting with the build.** On spirit heroes like Baba, Apollo and Kelvin, weapon items lose 2 to 4 points; on gun heroes like Venator and Drifter, spirit items lose. Every hero has at least one clear must-buy (Torment Pulse on Victor, +3.7) and one popular trap (Swift Striker on Pocket, −3.2).
6. **A few items are bad on everyone.** Metal Skin is clearly worse on all 44 heroes; Spirit Resilience is clearly better on 35 and worse on none.
7. **Counter-buying rarely shows up in the results, but sometimes it does.** Players counter-buy heavily, and mostly it does nothing measurable. Metal Skin against Haze is the clear exception: still a losing matchup, but about 3 points better than expected.
8. **The adjusted measure agrees with the patch notes.** The items the developers nerfed lost value, and the ones they left alone didn't. That's the best evidence here that WPA measures what an item is actually worth.
""")

M(r"""
## Limits

- **Aggregated data.** Every number is a total over many purchases, so I can't follow players or control for their skill directly. WPA's comparison groups do most of that work, and it comes from the API rather than from me; I tested it rather than rebuilt it.
- **The enemy team.** WPA compares buyers in the same situation, but "situation" doesn't include who they're fighting. Items bought in response to the enemy (counters, armor) are probably undervalued by it.
- **One short window.** The main results cover 17 days of one patch. Item values move with every patch, so the specific rankings will go stale; the method won't.
- **Rank data.** Only about 18% of matches carry rank information, so the rank comparison rests on a smaller, possibly different, slice of matches. Ascendant and up is about 16,000 matches, too few for hero-by-hero results.
- **Hero results mix item and build.** Within a hero, WPA compares items with other items that hero bought, so for heroes with one clearly better build, single-item numbers mostly reflect the build.
- **Win-rate lifts aren't independent.** Several purchases in the same match share one result, so the effective sample is smaller than the purchase counts suggest. I only point to differences of a point or more.

The data can be refreshed with `scripts/fetch_analysis.py`; how it was gathered and checked is in `notebooks/01_items_exploration.ipynb`.
""")

nb = nbf.v4.new_notebook(cells=cells, metadata={"kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"}})
out = Path(__file__).resolve().parent.parent / "notebooks" / "deadlock_analysis.ipynb"
nbf.write(nb, out)
print(f"wrote {out}")
