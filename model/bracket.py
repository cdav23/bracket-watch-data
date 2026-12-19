#!/usr/bin/env python3
"""The mock bracket: one projected NCAA field from the simulations, the way
a bracketologist would post it, and how it moved since the day before.

  * automatic bids: in each conference, the eligible team most likely to
    win the automatic bid
  * at-large: the eligible teams most likely to get an at-large bid
    (chance of making the field minus the automatic-bid chance)
  * order (S-curve): average overall position across the simulations
  * 2027 (76 teams): the 12 lowest at-large and 12 lowest automatic
    qualifiers on that order play in the Opening Round, paired in order;
    each game holds one spot in the 64-team bracket
  * 4 per seed line, snaked across four regions (1-seeds 1-2-3-4, 2-seeds
    4-3-2-1, ...), then moved to follow the committee's bracketing rules
    (place() below; sources in data/ncaa_selection_2027.txt and
    data/ncaa_building_brackets.txt), and geography: regional and
    first/second-round sites (data/ncaa_2027_sites.txt, team locations in
    data/team_geo.json).

Snapshots are kept per day in data/bracket_{g}.json (history). Movement
compares with the bracket as it stood before yesterday's games, built by
the current model (data/bracket_base_{g}.json, server.py), so the arrows
show only what happened in the games, overnight results included. Stdlib only."""

import json
import math
from datetime import date
from itertools import permutations

import conf_tourneys as C
import hoops_data as D

REGIONS = ["East", "South", "Midwest", "West"]
MATCHUPS = [(1, 16), (8, 9), (5, 12), (4, 13), (6, 11), (3, 14), (7, 10), (2, 15)]
KEEP_DAYS = 21

# Where each seed sits in a region's bracket (1 v 16, 8 v 9, 5 v 12, ...):
# two seeds meet in round (POS xor POS).bit_length(): 1 = first round,
# 2 = second round, 3 = Sweet 16, 4 = regional final.
POS = {1: 0, 16: 1, 8: 2, 9: 3, 5: 4, 12: 5, 4: 6, 13: 7, 6: 8, 11: 9, 3: 10, 14: 11, 7: 12, 10: 13, 2: 14, 15: 15}
BIG_CONF = 9            # a conference with this many teams in the field: only the first-round rule holds


BALANCE = 6            # men: regions' top-16 true-seed totals preferably within this

# 2027 sites (data/ncaa_2027_sites.txt): (name, lat, lon) / (name, arena, lat, lon)
MEN_REGIONAL = {"East": ("New York", 40.7505, -73.9934), "South": ("San Antonio", 29.4270, -98.4375),
                "Midwest": ("Kansas City", 39.0975, -94.5800), "West": ("Los Angeles", 34.0430, -118.2673)}
MEN_PODS = [("Charlotte, NC", "Spectrum Center", 35.2251, -80.8392),
            ("Fort Worth, TX", "Dickies Arena", 32.7488, -97.3681),
            ("Louisville, KY", "KFC Yum! Center", 38.2577, -85.7537),
            ("Minneapolis, MN", "Target Center", 44.9795, -93.2761),
            ("Omaha, NE", "CHI Health Center", 41.2627, -95.9283),
            ("Pittsburgh, PA", "PPG Paints Arena", 40.4394, -79.9892),
            ("Sacramento, CA", "Golden 1 Center", 38.5802, -121.4997),
            ("Spokane, WA", "Spokane Veterans Memorial Arena", 47.6634, -117.4196)]
MEN_OPENING = [("Dayton, OH", 39.7395, -84.1793), ("Wichita, KS", 37.6844, -97.3378)]
WOMEN_REGIONAL = [("Philadelphia", 39.9012, -75.1720), ("Las Vegas", 36.1029, -115.1784)]
# first/second-round pods: the top-4 seed whose site each seed plays at
SEED_POD = {s: top for top, grp in {1: (1, 16, 8, 9), 4: (4, 13, 5, 12), 3: (3, 14, 6, 11),
                                       2: (2, 15, 7, 10)}.items() for s in grp}
_geo = None


def load_geo():
    """{team id: {city, state, venue, lat, lon}} (tools/build_team_geo.py)."""
    global _geo
    if _geo is None:
        try:
            _geo = json.loads((D.DATA / "team_geo.json").read_text(encoding="utf-8"))
        except Exception:
            _geo = {}
    return _geo


def miles(geo, t, ll):
    p = geo.get(t)
    if not p:
        return 0.0
    la1, lo1, la2, lo2 = map(math.radians, (p["lat"], p["lon"], ll[0], ll[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 3958.8 * 2 * math.asin(math.sqrt(h))


def at_home(geo, t, arena):
    """The team plays its home games in this arena (it can't play there)."""
    v = (geo.get(t) or {}).get("venue", "").lower()
    return bool(v) and v[:10] == arena.lower()[:10]


def meet_round(s1, s2):
    return (POS[s1] ^ POS[s2]).bit_length()


def meetings(games):
    """{(team, team): games played or scheduled this season} (regular season and
    conference tournaments, Division I teams only), keyed both ways round."""
    out = {}
    for x in games:
        if x.get("st") == "off" or x.get("stype") != 2 or not (x.get("hd1", True) and x.get("ad1", True)):
            continue
        for k in ((x["h"], x["a"]), (x["a"], x["h"])):
            out[k] = out.get(k, 0) + 1
    return out


# how much worse a conference first-round game is than a later too-early meeting
FIRST_ROUND_WEIGHT = 10


def _place(lines, teams, g, meets, pos, geo=None, rematch_first=True):
    """Bracket the 16 seed lines (4 units each, S-curve order) into the four
    regions following the committee's principles:
      * men: conference mates never meet in the first round; with 2 meetings
        this season not before the Sweet 16, with 3+ not before the regional
        final (only the first-round rule holds for a conference with 9+ in);
        women: conference mates kept apart until the regional semifinals
      * men: the first four teams of a conference on the top four lines go to
        four different regions (unless it has 5+ there), and the No. 5 overall
        seed is not in the No. 1 overall seed's region
      * a team may move up or down one seed line to make it work; women
        (2027 rule): the top 16 are bracketed strictly by true seed
      * men: the 1-seeds pick their regional in true-seed order, closest
        first; the 2-4 seeds go to the closest regional the rules allow, the
        regions' top-16 true-seed totals kept within BALANCE
      * otherwise stay as close to the S-curve snake as possible; avoid
        rematches of this season's games where it costs nothing: first round
        (men), first and second rounds (women, 2027 P&P)
    Returns (regions {region: {seed: unit}}, notes)."""
    conf = {t: teams[t]["conf"] for t in teams}
    in_field = {}
    for row in lines:
        for u in row:
            for t in u:
                in_field[conf[t]] = in_field.get(conf[t], 0) + 1
    top4 = {}
    if g == "m":
        cnt = {}
        for row in lines[:4]:
            for u in row:
                for t in u:
                    cnt[conf[t]] = cnt.get(conf[t], 0) + 1
        for row in lines[:4]:
            for u in sorted(row, key=lambda u: min(pos[t] for t in u)):
                for t in u:
                    c = conf[t]
                    if cnt[c] < 5 and len(top4.setdefault(c, [])) < 4:
                        top4[c].append(t)
    top4_of = {t for v in top4.values() for t in v}
    overall1 = lines[0][0][0]
    overall5 = lines[1][0][0]
    locked = 4 if g == "w" else 0
    lines = [list(row) for row in lines]
    true_line = {t: li + 1 for li, row in enumerate(lines) for u in row for t in u}

    def hard(u, seed, placed):
        bad = 0
        for s2, u2 in placed.items():
            r = meet_round(seed, s2)
            for a in u:
                for b in u2:
                    if conf[a] == conf[b]:
                        m = meets.get((a, b), 0)
                        if g == "w":
                            # women (2027 P&P): keep conference teams apart until the
                            # regional semifinals; first round only if nothing else works
                            need = 3
                        else:
                            need = 2 if in_field[conf[a]] >= BIG_CONF else (4 if m >= 3 else 3 if m == 2 else 2)
                        if r < need:
                            # a first-round meeting is the last resort ("permit two teams from
                            # the same conference to meet each other after the first round");
                            # a later early meeting is a smaller miss
                            bad += FIRST_ROUND_WEIGHT if r == 1 else 1
                        if a in top4_of and b in top4_of and seed <= 4 and s2 <= 4:
                            bad += 1
                    if g == "m" and {a, b} == {overall1, overall5}:
                        bad += 1
        return bad

    def soft(u, seed, placed):
        # conference mates are the hard rules' job; this is everyone else
        last = 2 if g == "w" else 1
        return sum(1 for s2, u2 in placed.items() if meet_round(seed, s2) <= last
                   for a in u for b in u2 if conf[a] != conf[b] and meets.get((a, b), 0))

    regions = {r: {} for r in REGIONS}
    rank = {t: pos[t] + 1 for row in lines for u in row for t in u}
    use_geo = g == "m" and bool(geo)

    def unit_miles(u, ll):
        return min(miles(geo, t, ll) for t in u)

    # Regions in the order of their 1-seeds' true seed. Men: the 1-seeds pick
    # their regional in true-seed order, closest first; women: S-curve order.
    order = list(REGIONS)
    if use_geo:
        free, order = list(REGIONS), []
        for u in lines[0]:
            r = min(free, key=lambda r: unit_miles(u, MEN_REGIONAL[r][1:]))
            free.remove(r)
            order.append(r)

    def best_perm(li, row):
        """perm[j] = index into `order` of the region for unit j of the line."""
        seed = li + 1
        snake = [j if li % 2 == 0 else 3 - j for j in range(4)]
        if li < locked or (li == 0 and use_geo):
            perm = snake if li < locked else list(range(4))
            return perm, sum(hard(row[j], seed, regions[order[perm[j]]]) for j in range(4))
        best = None
        for perm in permutations(range(4)):
            rs = [order[p] for p in perm]
            h = sum(hard(row[j], seed, regions[rs[j]]) for j in range(4))
            if use_geo and li < 4:
                # men's 2-4 seeds: closest regional, higher true seed first;
                # after the 4-seeds the regions' top-16 seed totals within BALANCE
                ex = 0
                if li == 3:
                    sums = {r: sum(rank[t] for u in regions[r].values() for t in u) for r in REGIONS}
                    for j in range(4):
                        sums[rs[j]] += min(rank[t] for t in row[j])
                    ex = max(0, max(sums.values()) - min(sums.values()) - BALANCE)
                sc = (h, ex, tuple(round(unit_miles(row[j], MEN_REGIONAL[rs[j]][1:])) for j in range(4)))
            else:
                moved = sum(1 for j in range(4) if perm[j] != snake[j])
                dist = sum(abs(perm[j] - snake[j]) for j in range(4))
                # seeds 5-16 on a line count the same (P&P), so avoiding a rematch
                # outranks staying on the snake; neither may break a hard rule
                rm = sum(soft(row[j], seed, regions[rs[j]]) for j in range(4))
                sc = (h, rm, moved * 10 + dist) if rematch_first else (h, 0, moved * 10 + dist + 3 * rm)
            if best is None or sc < best[0]:
                best = (sc, list(perm))
        return best[1], best[0][0]

    unresolved = []
    for li in range(16):
        row = lines[li]
        perm, h = best_perm(li, row)
        if h and li + 1 < 16 and li >= locked:
            # move a team one line: swap a unit of this line with one of the
            # next line (closest on the S-curve first); keep the best swap
            tries = []
            for j in range(4):
                for k in range(4):
                    a, b = row[j], lines[li + 1][k]
                    if (len(a) == 2) != (len(b) == 2):
                        continue                 # Opening Round slots keep their lines
                    p2, h2 = best_perm(li, row[:j] + [b] + row[j + 1:])
                    tries.append((h2, (3 - j) + k, j, k, p2))
            if tries:
                h2, _, j, k, p2 = min(tries)
                if h2 < h:
                    lines[li][j], lines[li + 1][k] = lines[li + 1][k], lines[li][j]
                    row, perm, h = lines[li], p2, h2
        for j, u in enumerate(row):
            if h and hard(u, li + 1, regions[order[perm[j]]]):
                unresolved.append(u)
            regions[order[perm[j]]][li + 1] = u

    moved_line = {t: (true_line[t], s) for r in REGIONS for s, u in regions[r].items() for t in u if true_line[t] != s}
    sites = place_sites(regions, g, geo, rank, order)
    return regions, {"moved_line": moved_line, "unresolved": unresolved, "sites": sites, "order": order}


def early_rematches(regions, teams, g, meets):
    """Games this season's opponents would replay too early: first round
    (men), first or second round (women); conference mates aside."""
    last = 2 if g == "w" else 1
    n = 0
    for slots in regions.values():
        for s1, u1 in slots.items():
            for s2, u2 in slots.items():
                if s1 < s2 and meet_round(s1, s2) <= last:
                    n += sum(1 for a in u1 for b in u2 if teams[a]["conf"] != teams[b]["conf"] and meets.get((a, b), 0))
    return n


def place(lines, teams, g, meets, pos, geo=None):
    """_place both ways: rematches avoided first, and the snake first. Avoiding
    rematches is an "if possible" consideration, so its bracket is kept only
    if it leaves no more rules unmet and moves no more teams off their lines."""
    out = []
    for rf in (True, False):
        regions, notes = _place([list(r) for r in lines], teams, g, meets, pos, geo, rematch_first=rf)
        key = (len(notes["unresolved"]), len(notes["moved_line"]), early_rematches(regions, teams, g, meets), not rf)
        out.append((key, regions, notes))
    best = min(out, key=lambda o: o[0])
    return best[1], best[2]


def place_sites(regions, g, geo, rank, order):
    """Regional names and first/second-round sites.
    Men: the top 16 pick from the eight first/second-round sites in true-seed
    order, closest first, two pods per site, never at their own home arena.
    Women: each pod is played at its top-16 seed's campus; the two regional
    sites hold two regions each, and the 1-seeds take them in true-seed order,
    each the closest site with a region left ("By order of the s-curve, the
    committee will assign each team to a regional ... taking into account
    distance", ncaa.com 2026-05-07, data/ncaa_selection_women_2027.txt).
    Regions are numbered by their 1-seed's true seed; the Final Four pairs
    regions 1 v 4 and 2 v 3."""
    out = {"label": {}, "pod": {}}
    if g == "m":
        for r in REGIONS:
            out["label"][r] = f"{r} · {MEN_REGIONAL[r][0]}"
        if geo:
            cap = {p[0]: 2 for p in MEN_PODS}
            tops = sorted((min(rank[t] for t in u), r, s, u) for r in REGIONS for s, u in regions[r].items() if s <= 4)
            for _, r, s, u in tops:
                open_ = [p for p in MEN_PODS if cap[p[0]] > 0]
                ok = [p for p in open_ if not any(at_home(geo, t, p[1]) for t in u)] or open_
                p = min(ok, key=lambda p: min(miles(geo, t, p[2:]) for t in u))
                cap[p[0]] -= 1
                out["pod"][f"{r}|{s}"] = {"site": p[0]}
    else:
        room = {w[0]: 2 for w in WOMEN_REGIONAL}
        for i, r in enumerate(order):
            one = regions[r][1][0]
            open_ = [w for w in WOMEN_REGIONAL if room[w[0]] > 0]
            site = min(open_, key=lambda w: miles(geo, one, w[1:])) if geo else open_[0]
            room[site[0]] -= 1
            out["label"][r] = f"{site[0]} {i + 1}"
        for r in REGIONS:
            for s in (1, 2, 3, 4):
                if s in regions[r]:
                    out["pod"][f"{r}|{s}"] = {"host": regions[r][s][0]}
    return out


def opening_sites(opening, region_of, line_of, sites, g, geo):
    """Where each Opening Round game is played: men at Dayton or Wichita (six
    each, closest first); women at the campus of the top-16 seed hosting the
    pod the winner joins."""
    out = {}
    if g == "m":
        cap = {o[0]: 6 for o in MEN_OPENING}
        games = []
        for a, b, _ in opening:
            d = {o[0]: (miles(geo, a, o[1:]) + miles(geo, b, o[1:])) / 2 for o in MEN_OPENING}
            games.append((-abs(d[MEN_OPENING[0][0]] - d[MEN_OPENING[1][0]]), a, b, d))
        for _, a, b, d in sorted(games):
            pick = min((o for o in d if cap[o] > 0), key=lambda o: d[o])
            cap[pick] -= 1
            out[f"{a}|{b}"] = {"site": pick}
    else:
        for a, b, _ in opening:
            r, s = region_of.get(a), line_of.get(a)
            pod = sites["pod"].get(f"{r}|{SEED_POD.get(s, 0)}")
            if pod:
                out[f"{a}|{b}"] = pod
    return out


# an Opening Round rematch of a game played this season costs as much as
# moving an opponent five spots on the seed list ("if possible": avoided when cheap)
REMATCH_COST = 25


def pair_up(ts, teams, pos=None, meets=None):
    """Opening Round games from the teams at the bottom of the seed list (best
    first). Conference mates never meet. Of the pairings that allow, the one
    that moves teams least wins: smallest total of squared seed-list gaps inside
    games (neighbours = 1 each), plus REMATCH_COST for a game the two already
    played this season, so a conflict is fixed by the nearest swap and no team
    is dragged far from its spot. Ties go to the pairing that keeps the better
    teams' games higher on the list."""
    pos = pos or {t: i for i, t in enumerate(ts)}
    meets = meets or {}
    conf = lambda t: teams[t]["conf"]
    best = [None, None]

    def search(left, pairs, cost):
        if best[0] is not None and cost > best[0][0]:
            return
        if not left:
            key = (cost, sorted(pos[a] + pos[b] for a, b in pairs))
            if best[0] is None or key < best[0]:
                best[0], best[1] = key, list(pairs)
            return
        a, rest = left[0], left[1:]
        for i, b in enumerate(rest):
            if conf(a) != conf(b):
                step = (pos[a] - pos[b]) ** 2 + (REMATCH_COST if meets.get((a, b), 0) else 0)
                search(rest[:i] + rest[i + 1:], pairs + [(a, b)], cost + step)

    ts = sorted(ts, key=lambda t: pos[t])
    if len(ts) % 2 == 0:
        search(ts, [], 0)
    if best[1] is not None:
        return sorted(best[1], key=lambda p: pos[p[0]] + pos[p[1]])
    return [(ts[i], ts[i + 1]) for i in range(0, len(ts) - 1, 2)]   # no clash-free pairing: neighbours


def project(teams, sim, field, g="m", meets=None):
    """Returns {"lines": [[unit, ...] x16], "regions": {region: {seed: unit}},
    "line_of": {team: seed}, "region_of": {team: region}, "auto": {team: conf abbr},
    "opening": [(a, b, kind)], "at_large": [...], "out": [...]}. A unit is a
    tuple of one team, or two for an Opening Round game."""
    by_conf = {}
    for t, info in teams.items():
        by_conf.setdefault(info["conf"], []).append(t)
    autos = {}
    for c, mem in by_conf.items():
        el = [t for t in mem if t not in C.ineligible(g)]
        if el:
            best = max(el, key=lambda t: (sim[t]["auto"], -sim[t]["avg_pos"]))
            autos[best] = teams[best].get("conf_abbr", "")
    rest = sorted((t for t in teams if t not in autos and t not in C.ineligible(g)),
                  key=lambda t: (-(sim[t]["make"] - sim[t]["auto"]), sim[t]["avg_pos"]))   # at-large chance: making it without the automatic bid
    n_at = field - len(autos)
    at_large, out = rest[:n_at], rest[n_at:]
    curve = sorted(list(autos) + at_large, key=lambda t: (sim[t]["avg_pos"], -sim[t]["make"]))
    pos = {t: i for i, t in enumerate(curve)}
    opening = []
    if field > 64:
        k = field - 64                       # 12 at-large teams + 12 automatic qualifiers = 12 games
        low_at = sorted(at_large, key=lambda t: pos[t])[-k:]
        low_auto = sorted(autos, key=lambda t: pos[t])[-k:]
        opening = [p + ("at-large",) for p in pair_up(low_at, teams, pos, meets)] + [p + ("auto",) for p in pair_up(low_auto, teams, pos, meets)]
    in_or = {t for a, b, _ in opening for t in (a, b)}
    units = [((t,), pos[t]) for t in curve if t not in in_or] + [((a, b), (pos[a] + pos[b]) / 2) for a, b, _ in opening]
    units.sort(key=lambda u: u[1])
    units = [u for u, _ in units][:64]
    true_rows = [units[li * 4:li * 4 + 4] for li in range(16)]
    geo = load_geo()
    regions, notes = place(true_rows, teams, g, meets or {}, pos, geo)
    lines, line_of, region_of = [[] for _ in range(16)], {}, {}
    for r in REGIONS:
        for seed, u in regions[r].items():
            lines[seed - 1].append(u)
            for t in u:
                line_of[t] = seed
                region_of[t] = r
    snake = {}
    for li, row in enumerate(true_rows):
        for j, u in enumerate(row):
            for t in u:
                snake[t] = notes["order"][j if li % 2 == 0 else 3 - j]
    notes["moved_region"] = {t: (snake[t], region_of[t]) for t in region_of
                             if snake.get(t) != region_of[t] and t not in notes["moved_line"]}
    notes["opening_sites"] = opening_sites(opening, region_of, line_of, notes["sites"], g, geo)
    return {"lines": lines, "regions": regions, "line_of": line_of, "region_of": region_of,
            "auto": autos, "opening": opening, "at_large": sorted(at_large, key=lambda t: pos[t]),
            "out": out, "curve": curve, "notes": notes}


def snapshot_path(g):
    return D.DATA / f"bracket_{g}.json"


def load_days(g):
    try:
        return json.loads(snapshot_path(g).read_text(encoding="utf-8"))
    except Exception:
        return {}


def base_path(g, kind="base"):
    """kind "base": before yesterday's games; "season": before the season's first games."""
    return D.DATA / f"bracket_{kind}_{g}.json"


def load_base(g, day, ver, kind="base"):
    """The saved baseline for `day` by model `ver`: ({team: seed line},
    {team: chance of making the field, %}), or None."""
    try:
        b = json.loads(base_path(g, kind).read_text(encoding="utf-8"))
    except Exception:
        return None
    if b.get("day") != day or b.get("ver") != ver or "make" not in b:
        return None
    return b["lines"], b["make"]


def save_base(g, day, ver, lines, make, kind="base"):
    base_path(g, kind).write_text(json.dumps({"day": day, "ver": ver, "lines": lines, "make": make}), encoding="utf-8")


def record(g, proj, today=None, ver=None):
    """Save today's projection; return the most recent earlier day's
    ({team: seed line}, date string) or ({}, None)."""
    today = (today or date.today()).isoformat()
    path = snapshot_path(g)
    days = load_days(g)
    days[today] = {"lines": proj["line_of"], "ver": ver}
    for d in sorted(days)[:-KEEP_DAYS]:
        del days[d]
    path.write_text(json.dumps(days), encoding="utf-8")
    earlier = [d for d in days if d < today]
    if not earlier:
        return {}, None
    d = max(earlier)
    return days[d]["lines"], d
