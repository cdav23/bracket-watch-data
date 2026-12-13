#!/usr/bin/env python3
"""NET and quadrant records for the committee model.

Until the NCAA publishes the season's first NET (early December), a
stand-in NET ranks teams from our own ratings (see stand_in). Quadrants
follow the NCAA team sheets: each Division I game is graded by the
opponent's NET rank and where it was played. Stdlib only."""

import difflib
import html
import json
import re
import time
from datetime import date, datetime

import hoops_data as D

# Highest opponent NET rank that still counts for each quadrant, by site
# (from the playing team's side): home, neutral, away. The women's cutoffs
# are tighter; they were read off ncaa.com's final 2025-26 quad records
# (tools/check_quads.py: 99% of quad cells match for both, the misses being
# games ESPN and the NCAA list at different sites).
QUADS = {"m": {"home": (30, 75, 160), "neutral": (50, 100, 200), "away": (75, 135, 240)},
         "w": {"home": (25, 55, 90), "neutral": (35, 65, 105), "away": (45, 80, 130)}}


def quad(opp_rank, site, g="m"):
    """1-4 for an opponent at this NET rank, played at home/neutral/away."""
    for q, top in enumerate(QUADS[g][site], start=1):
        if opp_rank <= top:
            return q
    return 4


def quad_records(games, ranks, g="m", upto=None):
    """{team: [[w, l] for Q1..Q4]} from finished Division I games.
    ranks = {team: NET rank}; games against unranked teams are skipped.
    upto: ISO date string; only games before it count."""
    out = {}
    for x in games:
        if x["st"] != "post" or not (x.get("hd1", True) and x.get("ad1", True)):
            continue
        if upto and x["date"] >= upto:
            continue
        h, a = x["h"], x["a"]
        for t, o, site, won in ((h, a, "neutral" if x["neutral"] else "home", x["hs"] > x["as"]),
                                (a, h, "neutral" if x["neutral"] else "away", x["as"] > x["hs"])):
            if o not in ranks:
                continue
            q = quad(ranks[o], site, g) - 1
            rec = out.setdefault(t, [[0, 0], [0, 0], [0, 0], [0, 0]])
            rec[q][0 if won else 1] += 1
    return out


# ---------- stand-in NET ----------

# tools/net_calibrate.py on 2025-26: ranking teams by our efficiency rating
# (offense + defense) plus 10% wins above bubble came closest to the NCAA's
# final NET (average miss 2.2 spots in the men's NET top 100, 2.3 women's;
# our blended site rating 2.5 / 3.1, WAB alone 10).
WAB_WEIGHT = 0.10


def _z(d):
    v = list(d.values())
    mu = sum(v) / len(v)
    sd = (sum((x - mu) ** 2 for x in v) / len(v)) ** 0.5 or 1.0
    return {k: (x - mu) / sd for k, x in d.items()}


def stand_in(teams, eff, wab):
    """{team: rank} for every Division I team. eff = {team: (O, D, T)}
    efficiency ratings, wab = {team: wins above bubble}."""
    ids = [t for t in teams if t in eff]
    ze = _z({t: eff[t][0] + eff[t][1] for t in ids})
    zw = _z({t: wab.get(t, 0.0) for t in ids})
    score = {t: (1 - WAB_WEIGHT) * ze[t] + WAB_WEIGHT * zw[t] for t in ids}
    order = sorted(score, key=lambda t: -score[t])
    out = {t: i + 1 for i, t in enumerate(order)}
    for t in teams:                       # no box scores yet: rank them last
        out.setdefault(t, len(out) + 1)
    return out

# ---------- the NCAA's NET (ncaa.com) ----------

NET_URL = {"m": "https://www.ncaa.com/rankings/basketball-men/d1/ncaa-mens-basketball-net-rankings",
           "w": "https://www.ncaa.com/rankings/basketball-women/d1/ncaa-womens-basketball-net-rankings"}
NET_TTL = 30 * 60       # how long a fetched NET page is kept


ALIAS = {"miami fl": "miami", "california baptist": "ca baptist", "saint marys ca": "saint marys", "st johns ny": "st johns", "southern california": "usc",
         "fiu": "florida international", "liu": "long island", "long island university": "long island",
         "pittsburgh": "pitt", "massachusetts": "umass", "uni": "northern iowa", "ulm": "ul monroe", "sfa": "stephen f austin",
         "sf austin": "stephen f austin", "army west point": "army", "umes": "maryland eastern shore", "md eastern": "maryland eastern shore",
         "uncw": "unc wilmington", "utrgv": "ut rio grande valley", "ut rio grande": "ut rio grande valley", "uiw": "incarnate word",
         "csun": "csu northridge", "cal st northridge": "csu northridge", "lmu ca": "lmu", "loyola marymount": "lmu",
         "col of charleston": "charleston", "college of charleston": "charleston", "middle tenn": "mtsu", "middle tennessee": "mtsu",
         "fla atlantic": "fau", "florida atlantic": "fau", "southern u": "southern", "lamar university": "lamar",
         "a and m corpus christi": "texas a and m cc", "texas a and m corpus christi": "texas a and m cc",
         "bethune cookman": "bethune", "alcorn": "alcorn st", "jacksonville st": "jax st", "cal st fullerton": "fullerton",
         "csu fullerton": "fullerton", "purdue fort wayne": "purdue fw", "coastal carolina": "coastal", "west ga": "west georgia",
         "nc state": "nc st", "niu": "n illinois", "southeast mo st": "se missouri", "southeast missouri st": "se missouri",
         "southeastern la": "se louisiana", "southeastern louisiana": "se louisiana", "south carolina st": "sc st",
         "mississippi val": "miss valley st", "mississippi valley st": "miss valley st", "hawaii": "hawaii",
         # ncaa.com spellings that differ from ESPN's short names
         "george washington": "g washington", "st thomas mn": "st thomas", "north dakota st": "n dakota st",
         "uc santa barbara": "santa barbara", "aandm corpus christi": "texas aandm cc", "queens nc": "queens",
         "south dakota st": "s dakota st", "new orleans": "lsu n orleans", "san jose st": "san josé st",
         "abilene christian": "abilene chrstn", "c connecticut st": "c connecticut", "houston christian": "hou christian",
         "northwestern st": "nwestern st", "usc upstate": "sc upstate", "arkansas pine bluff": "ar pine bluff",
         "loyola maryland": "loyola md", "csu bakersfield": "bakersfield"}
WORDS = {"eastern": "e", "western": "w", "northern": "n", "southern": "s", "central": "c",
         "ill": "illinois", "ky": "kentucky", "mich": "michigan", "wash": "washington", "ariz": "arizona", "colo": "colorado",
         "ark": "arkansas", "caro": "carolina", "conn": "connecticut", "ind": "indiana", "tenn": "tennessee", "ga": "georgia",
         "fla": "florida", "ala": "alabama", "la": "louisiana", "mo": "missouri", "miss": "mississippi", "ky.": "kentucky",
         "okla": "oklahoma", "neb": "nebraska", "mass": "massachusetts", "va": "virginia", "n.c.": "nc", "univ": ""}


def norm(s):
    s = s.lower().replace("&", "and").replace("'", "").replace(".", "")
    s = re.sub(r"[()\-,]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"\bstate\b", "st", s)
    s = ALIAS.get(s, s)
    if s.split()[0] in ("eastern", "western", "northern", "southern", "central") and len(s.split()) > 1:
        pass
    w = [WORDS.get(x, x) for x in s.split()]
    s = " ".join(x for x in w if x)
    return ALIAS.get(s, s)


def records(games):
    rec = {}
    for x in games:
        if x["st"] != "post" or not (x.get("hd1", True) and x.get("ad1", True)):
            continue
        for t, won in ((x["h"], x["hs"] > x["as"]), (x["a"], x["as"] > x["hs"])):
            w, l = rec.get(t, (0, 0))
            rec[t] = (w + won, l + (not won))
    return rec


def match(teams, games, net_rows, log=None):
    """{ncaa.com school name: ESPN team id}: same name first, then the same
    Division I record with the closest name."""
    rec = records(games)
    by_name = {}
    for t, info in teams.items():
        for k in (info["short"], info["name"]):
            by_name.setdefault(norm(k), t)
    out, left = {}, []
    for r in net_rows:
        t = by_name.get(norm(r["School"]))
        w, l = map(int, r["Record"].split("-"))
        if t and t not in out.values():
            out[r["School"]] = t
        else:
            left.append(r)
    used = set(out.values())
    for r in left:
        w, l = map(int, r["Record"].split("-"))
        cands = [t for t in teams if t not in used and rec.get(t) == (w, l)]
        if not cands:
            cands = [t for t in teams if t not in used]
        best = max(cands, key=lambda t: difflib.SequenceMatcher(None, norm(r["School"]), norm(teams[t]["short"])).ratio())
        score = difflib.SequenceMatcher(None, norm(r["School"]), norm(teams[best]["short"])).ratio()
        out[r["School"]] = best
        used.add(best)
        if log and (score < 0.75 or rec.get(best) != (w, l)):
            log(f"  check: {r['School']} ({r['Record']}) -> {teams[best]['short']} {rec.get(best)} sim {score:.2f}")
    return out




def _table(page):
    t = page[page.find("<table"):page.find("</table>")]
    cell = lambda c: html.unescape(re.sub(r"<[^>]+>", "", c)).strip()
    head = [cell(c) for c in re.findall(r"<th[^>]*>(.*?)</th>", t, re.S)]
    rows = []
    for tr in re.findall(r"<tr>(.*?)</tr>", t, re.S):
        cells = [cell(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if cells:
            rows.append(dict(zip(head, cells)))
    return rows


def _through(page):
    m = re.search(r"Through Games\s*([A-Z][a-z]{2})\.?\s*(\d{1,2}),?\s*(\d{4})", page)
    if not m:
        return None
    return datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}", "%b %d %Y").date()


def archive(g, season, page):
    """Keep every NET release of the season: data/net_history/{g}_{through}.json
    (rank, record and quadrant rows as ncaa.com lists them), for building
    Selection Sunday histories later. Last season's page is not kept."""
    th = date.fromisoformat(page["through"])
    if D.season_of(th) != season:
        return
    path = D.DATA / "net_history" / f"{g}_{page['through']}.json"
    if not path.exists():
        D.write_json(path, page, fetched=False)


def posted(g, th):
    """When this release was first picked up from ncaa.com (its archive file's time), or None."""
    path = D.DATA / "net_history" / f"{g}_{th.isoformat()}.json"
    try:
        return datetime.fromtimestamp(path.stat().st_mtime)
    except OSError:
        return None


def _cached(g, season, log=None):
    """The saved NET page for g, fetched again once older than NET_TTL."""
    path = D.DATA / f"net_{g}.json"
    cached = D.read_json(path)
    if not cached or D.file_age(path) > NET_TTL:
        try:
            page = D.get(NET_URL[g], tries=2)
            th = _through(page)
            rows = _table(page)
            if th and len(rows) > 300:
                cached = {"through": th.isoformat(), "rows": rows}
                D.write_json(path, cached)
                archive(g, season, cached)
        except Exception as e:
            if log:
                log(f"NET {g}: {e}")
    return cached


def through(g, season, log=None):
    """Date of the games the current NET counts (ISO string), or None."""
    cached = _cached(g, season, log)
    return cached["through"] if cached else None


def official(g, season, teams, games, log=None):
    """The NCAA's current NET as ({team: rank}, through date), or None while
    ncaa.com still shows last season's (before the first release, ~December).
    The page is cached in data/net_{g}.json for NET_TTL."""
    cached = _cached(g, season, log)
    if not cached:
        return None
    th = date.fromisoformat(cached["through"])
    if D.season_of(th) != season:
        return None
    ids = match(teams, games, cached["rows"], log=log)
    return {ids[r["School"]]: int(r["Rank"]) for r in cached["rows"] if r["School"] in ids}, th
