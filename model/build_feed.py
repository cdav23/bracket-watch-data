"""Build the Bracket Watch feed: men's and women's projections from the hoops
model, one compact JSON per gender in ../feed/ (every team's odds, bracket
slot, sites, next game and today's stakes, plus its panel logos).

    python build_feed.py [m|w ...] [--force]

Each run first checks ESPN's scoreboards (yesterday and today, both genders)
and does the full build only when a game is live, a game changed state since
the last run, the NCAA posted a new NET, or the day's first build after 6 AM
Eastern hasn't happened yet. --force always builds.
"""
import json
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import bracket as B
import hoops_data as D
import hoops_eff as E
import hoops_model as M
import net as N
import server as SV
import viewcodec as VC

E.BOX_MIRROR = None   # this repo's box scores are the source the live app copies

ROOT = Path(__file__).resolve().parent.parent
FEED = ROOT / "feed"
LOGOS = ROOT / "logos.json"      # {team id: {"lg": 12px, "lb": 20px}} made by tools/make_logos.py
FEED_VERSION = 1
GATE = D.DATA / "gate.json"
MORNING_HOUR = 6

# games in progress start from their score and time left (see hoops_sim.LIVE_SIMS)
SV.S.LIVE_SIMS.update(m=True, w=True)
SV.S.SIM_WORKERS = max(2, os.cpu_count() or 2)   # GitHub's runners have 4 cores

# names too long for a tile: tried after the full name, before the abbreviation
SHORT = {"North Carolina": "N Carolina", "South Carolina": "S Carolina", "East Carolina": "E Carolina",
         "Boston College": "Boston Col", "Bowling Green": "Bowling Grn", "Mississippi St": "Miss St",
         "Northwestern": "N'western", "Northeastern": "N'eastern", "Saint Mary's": "St Mary's",
         "Saint Joseph's": "St Joseph's", "Saint Peter's": "St Peter's", "San Diego St": "SD State",
         "Georgia Tech": "Ga Tech", "Virginia Tech": "Va Tech", "West Virginia": "W Virginia",
         "Washington St": "Wash St", "Louisiana Tech": "La Tech", "Loyola Chicago": "Loyola Chi",
         "George Mason": "G Mason", "James Madison": "J Madison", "Grand Canyon": "Grand Cyn",
         "Old Dominion": "Old Dom", "Oral Roberts": "Oral Rob", "Rhode Island": "Rhode Isl",
         "St Bonaventure": "St Bona", "San Francisco": "San Fran", "UNC Wilmington": "UNCW",
         "UNC Greensboro": "UNCG", "UNC Asheville": "UNCA", "Youngstown St": "Youngstown",
         "Detroit Mercy": "Detroit", "New Mexico St": "NM State", "Long Beach St": "Long Beach",
         "Sacramento St": "Sac State", "Southern Miss": "S Miss", "South Florida": "USF",
         "Tennessee St": "Tenn St", "Tennessee Tech": "Tenn Tech", "UT Arlington": "UTA",
         "UT Rio Grande": "UTRGV", "Incarnate Word": "Incarnate W", "Cleveland St": "Cleveland",
         "Texas A&M-CC": "A&M-CC", "Abilene Chrstn": "Abilene Chr", "Hou Christian": "Hou Chr",
         "Charleston So": "Charl So", "CSU Northridge": "Northridge", "C Connecticut": "C Conn",
         "E Washington": "E Wash", "G Washington": "G Wash", "Gardner-Webb": "Gardner-W",
         "Jacksonville": "Jax", "LSU N Orleans": "New Orleans", "Miss Valley St": "MVSU",
         "Mount St Marys": "Mt St Mary's", "New Hampshire": "New Hamp", "North Alabama": "N Alabama",
         "North Dakota": "N Dakota", "North Florida": "N Florida", "Northern Iowa": "N Iowa",
         "Prairie View": "Prairie V", "Presbyterian": "Presby", "Robert Morris": "Robert Mor",
         "Sacred Heart": "Sacred Hrt", "SE Louisiana": "SE La", "Santa Barbara": "UCSB",
         "South Alabama": "S Alabama", "South Dakota": "S Dakota", "Southern Utah": "S Utah",
         "Texas Southern": "Texas So", "UC Riverside": "UCR", "UC San Diego": "UCSD", "UMass Lowell": "UML",
         "West Florida": "W Florida", "West Georgia": "W Georgia", "William & Mary": "W&M",
         "AR-Pine Bluff": "UAPB", "East Texas A&M": "E Texas A&M", "N'Western St": "N'west St",
         "Oklahoma St": "Okla St", "Florida St": "Fla St", "Michigan St": "Mich St", "Mississippi": "Ole Miss",
         "California": "Cal", "Kansas St": "K-State", "Iowa State": "Iowa St", "Ohio State": "Ohio St",
         "Penn State": "Penn St", "Providence": "Prov"}
CONF = {"Southeastern Conference": "SEC", "Atlantic Coast Conference": "ACC", "Big Ten Conference": "Big Ten",
        "Big 12 Conference": "Big 12", "Big East Conference": "Big East", "American Athletic Conference": "American",
        "Mountain West Conference": "Mountain West", "West Coast Conference": "WCC", "Atlantic 10 Conference": "A-10"}


def conf_short(name):
    return CONF.get(name, name.replace(" Conference", "").replace(" Athletic", ""))


def feed_for(v, logos):
    b, sim, teams = v["bracket"], v["sim"], v["teams"]
    sites = b["notes"]["sites"]
    seed_of, slot_opp = {}, {}
    for r, slots in b["regions"].items():
        for sd, ts in slots.items():
            for t in ts:
                seed_of[t] = (r, sd)
                slot_opp[t] = list(slots.get(17 - sd, ())) + [o for o in ts if o != t]
    or_site = {}
    for k, val in (b["notes"].get("opening_sites") or {}).items():
        for t in k.split("|"):
            or_site[t] = val.get("site", "")
    today_game = {}
    for x in v.get("today") or []:
        if x.get("st") == "off":
            continue
        for t in (x["h"], x["a"]):
            today_game.setdefault(t, x)
    stakes = {}
    for x in v["swings"]:
        gm = x["game"]
        for (t, d, now, ih, ia, solid) in x["deltas"]:
            home = t == gm["h"]
            stakes[t] = {"if_w": round(ih if home else ia, 2), "if_l": round(ia if home else ih, 2), "g": gm}
    out = {}
    for t, info in teams.items():
        s = sim[t]
        r, sd = seed_of.get(t, (None, None))
        # today's game first (any opponent, before, during or after it), else the next one
        ng = today_game.get(t) or (stakes[t]["g"] if t in stakes else None) or v["next_game"].get(t)
        nxt = None
        if ng:
            home = ng["h"] == t
            opp = ng["a"] if home else ng["h"]
            nxt = {"opp": opp, "on": ng["an"] if home else ng["hn"], "date": ng["date"],
                   "site": "N" if ng["neutral"] else ("H" if home else "A"),
                   "oa": teams.get(opp, {}).get("abbr", (ng["an"] if home else ng["hn"])[:4].upper())}
            if t in today_game:
                nxt["today"] = True
                nxt["st"] = ng["st"]
                if ng["st"] == "post" and ng.get("hs") is not None:
                    nxt["won"] = (ng["hs"] > ng["as"]) == home
                    nxt["score"] = [ng["hs"], ng["as"]] if home else [ng["as"], ng["hs"]]   # this team's first
            if t in stakes and ng.get("st") != "post":
                nxt.update({"if_w": stakes[t]["if_w"], "if_l": stakes[t]["if_l"]})
        lg = logos.get(t) or {}
        out[t] = {"n": info["short"], "s": SHORT.get(info["short"], ""), "a": info["abbr"],
                  "c": info.get("color") or "888888", "c2": info.get("alt") or "", "cf": info.get("conf_abbr", ""),
                  "cn": conf_short(info.get("conf_name", "")), "w": s["now_w"], "l": s["now_l"],
                  "mk": round(s["make"] * 100, 2), "au": round(s["auto"] * 100, 2), "one": round(s["one"] * 100, 2),
                  "t4": round(s["top4"] * 100, 2), "as": round(s["avg_seed"], 1) if s["avg_seed"] else None,
                  "pos": v["model_rank"].get(t), "net": v["net"].get(t), "ap": v["ap"].get(t),
                  "ln": b["line_of"].get(t), "pl": (v.get("prev_lines") or {}).get(t), "rg": r,
                  "pod": (sites["pod"].get(f"{r}|{B.SEED_POD[sd]}") or {}).get("site") if r else None,
                  "vs": slot_opp.get(t, []), "or": any(t in (a, c) for a, c, _ in b["opening"]),
                  "ors": or_site.get(t), "auto": t in b["auto"], "nx": nxt, "lg": lg.get("lg"), "lb": lg.get("lb"),
                  "pm": round((v.get("prev_make") or {}).get(t, s["make"] * 100), 2)}
    at = b["at_large"]
    in_or = {t for a, c, _ in b["opening"] for t in (a, c)}

    def by_at_large(ts):
        # bubble lists show at-large odds, so they read in that order (display only;
        # who's in and the seed lines come from the bracket above)
        return sorted(ts, key=lambda t: -(out[t]["mk"] - out[t]["au"]))
    return {"v": FEED_VERSION, "g": v["g"], "season": v["season"], "model": SV.MODEL_VERSION,
            "updated": datetime.now(timezone.utc).isoformat(timespec="minutes"),
            "sims": v["n"], "net_official": v["net_through"] is not None, "net_through": v["net_through"].isoformat() if v["net_through"] else None,
            "field": v["field"],
            "regions": {r: sites["label"][r].split("·")[-1].strip() for r in sites["label"]},
            "one": b["curve"][:4],
            "byes": by_at_large([t for t in at if t not in in_or][-4:]), "last_in": by_at_large([t for t in at if t in in_or][-4:]),
            "first_out": by_at_large(b["out"][:4]), "next_out": by_at_large(b["out"][4:8]),
            "dropped": [t for t in (v.get("prev_lines") or {}) if t not in b["line_of"] and t in teams],
            "rise": movers(out)[0], "fall": movers(out)[1],
            "r64": first_round(v), "opening": opening_round(v),
            "teams": out}


def movers(out):
    """(biggest rise, biggest drop) in make-field odds since the start of the day before,
    among teams that were or are at 10% or better; by the whole-percent figures shown."""
    ch = [(round(x["mk"]) - round(x["pm"]), -x["mk"], t) for t, x in out.items() if max(x["mk"], x["pm"]) >= 10]
    if not ch:
        return None, None
    up = max(ch)
    down = min(ch, key=lambda c: (c[0], c[1]))
    return (up[2] if up[0] > 0 else None), (down[2] if down[0] < 0 else None)


def gate(genders, force):
    """(build?, reason, gate state to save)."""
    today = date.today()
    season = D.season_of(today)
    states, nets = {}, {}
    for g in genders:
        for d in (today - timedelta(days=1), today):
            url = D.SCOREBOARD.format(sport=D.SPORT[g], ymd=d.strftime("%Y%m%d"))
            for e in json.loads(D.get(url)).get("events", []):
                states[f"{g}:{e['id']}"] = D._status(e)
        nets[g] = N.through(g, season)
    saved = D.read_json(GATE) or {}
    new = {"states": states, "net": nets, "last_full": saved.get("last_full", "")}
    if force:
        return True, "forced", new
    if any(s == "in" for s in states.values()):
        return True, "game live", new
    old = saved.get("states", {})
    changed = [k for k, s in states.items() if old.get(k) not in (None, s)]
    if changed:
        return True, f"{len(changed)} game(s) changed state", new
    if saved.get("last_full") != today.isoformat() and datetime.now().hour >= MORNING_HOUR:
        return True, "morning build", new
    if any(nets[g] and nets[g] != (saved.get("net") or {}).get(g) for g in genders):
        return True, "new NET", new
    return False, "nothing new", new


def run(genders, force):
    ok, why, g = gate(genders, force)
    print("gate:", why, flush=True)
    if ok:
        # only a build started after the morning hour counts as the morning build
        started = datetime.now()
        main(genders)
        if started.hour >= MORNING_HOUR:
            g["last_full"] = started.date().isoformat()
    else:
        print("BUILD=0", flush=True)
    D.write_json(GATE, g, fetched=False)


def main(genders):
    FEED.mkdir(exist_ok=True)
    logos = json.loads(LOGOS.read_text(encoding="utf-8")) if LOGOS.exists() else {}
    season = D.season_of(date.today())
    # the Track Record log lives on the feed branch, so it can't be published without the last copy:
    # a network error here soft-fails the run (nothing published, last feed kept)
    feed_sha = VC.heads().get("feed")
    # the full views (everything the Hoops '27 web pages show), which the web app reads instead of simulating
    status = {"v": 1, "built": None, "model": SV.MODEL_VERSION, "views": {}}
    for g in genders:
        t0 = time.time()
        games = D.season_games(g, season, pause=0.2)
        try:
            # the last published view: its pregame odds become each new game's tip-off snapshot
            prev = VC.latest_view(g, feed_sha)[0] if feed_sha else None
        except Exception as e:
            prev = None
            print(f"{g}: previous view unavailable: {e}", flush=True)
        v = SV.build_view(g, season, games, previous=prev)
        js = json.dumps(feed_for(v, logos), separators=(",", ":"))
        (FEED / f"feed_{g}.json").write_text(js, encoding="utf-8")
        picks = FEED / f"picks_{g}.json"
        picks.write_bytes(prior_picks(g, feed_sha))
        SV.log_picks(SV.pick_rows(v, games), picks)
        blob = VC.dumps(v)
        (FEED / f"view_{g}.json.gz").write_bytes(blob)
        built = datetime.now(timezone.utc).isoformat(timespec="seconds")
        status["views"][g] = {"built": built, "sims": v["n"], "secs": round(time.time() - t0)}
        status["built"] = built
        print(f"{g}: {len(games)} games, {v['n']} sims, feed {len(js) // 1024} KB, view {len(blob) // 1024} KB, "
              f"{time.time() - t0:.0f}s", flush=True)
    status["picks"] = sorted(status["views"])
    (FEED / "status.json").write_text(json.dumps(status), encoding="utf-8")
    print("BUILD=1", flush=True)


def prior_picks(g, feed_sha):
    """The Track Record log as last published; the first time, the web app's log
    (model/data/picks_seed_<g>.json). Any other failure stops the run."""
    import urllib.error
    if feed_sha:
        try:
            return VC.at(feed_sha, f"picks_{g}.json")
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
    seed = D.DATA / f"picks_seed_{g}.json"
    return seed.read_bytes() if seed.exists() else b"{}"



# ---------- Bracketeer: first-round and Opening Round games ----------

def _geo():
    try:
        return json.loads((D.DATA / "team_geo.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _win(v, a, b, home=None):
    """Chance a beats b: neutral floor, or `home` (a team id) gets the home edge."""
    r = v["ratings"]
    m = r.get(a, 0.0) - r.get(b, 0.0)
    if home == a:
        m += v["hca"]
    elif home == b:
        m -= v["hca"]
    return M.phi(m / v["sigma"])


def _reach(v, unit, home=None):
    """{team: chance it is the one in this slot}: 1 for a single team, its
    Opening Round game odds for a pair (played at the host site, neutral to both)."""
    if len(unit) == 1:
        return {unit[0]: 1.0}
    a, b = unit
    p = _win(v, a, b)
    return {a: p, b: 1 - p}


def _pod(v, region, seed, geo):
    """(site label, host team or None): men's pod city, women's host campus."""
    pod = v["bracket"]["notes"]["sites"]["pod"].get(f"{region}|{B.SEED_POD[seed]}") or {}
    if pod.get("site"):
        return pod["site"], None
    host = pod.get("host")
    g = geo.get(host) or {}
    return (f"{g['city']}, {g['state']}" if g.get("city") else ""), host


def first_round(v):
    """{region: [8 games in bracket order]}: seeds, the two slots (a pair = an
    Opening Round game still to play), the higher seed's win chance (over either
    Opening Round team, weighted by its odds) and the site."""
    geo = _geo()
    out = {}
    for rg, slots in v["bracket"]["regions"].items():
        games = []
        for hi, lo in B.MATCHUPS:
            ua, ub = slots.get(hi, ()), slots.get(lo, ())
            if not ua or not ub:
                continue
            site, host = _pod(v, rg, hi, geo)
            ra, rb = _reach(v, ua), _reach(v, ub)
            p = sum(pa * pb * _win(v, x, y, host) for x, pa in ra.items() for y, pb in rb.items())
            pair = {**(ra if len(ua) == 2 else {}), **(rb if len(ub) == 2 else {})}
            games.append({"s": [hi, lo], "a": list(ua), "b": list(ub), "p": round(p * 100, 2),
                          "orp": {t: round(q * 100, 2) for t, q in pair.items()}, "site": site})
        out[rg] = games
    return out


def opening_round(v):
    """The 12 Opening Round games: favorite first, its win chance, at-large or
    automatic-bid group, site, seed line and region, the first-round team the
    winner meets, and each side's chance against that team."""
    b = v["bracket"]
    geo = _geo()
    sites = (b["notes"].get("opening_sites") or {})
    out = []
    for a, c, kind in b["opening"]:
        sd = b["line_of"][a]
        rg = next((r for r, slots in b["regions"].items() if a in slots.get(sd, ())), None)
        if rg is None:
            continue
        nxt = list(b["regions"][rg].get(17 - sd, ()))
        site = (sites.get(f"{a}|{c}") or sites.get(f"{c}|{a}") or {}).get("site", "")
        host = None
        if not site:
            site, host = _pod(v, rg, sd, geo)
        p = _win(v, a, c)
        fav, dog = (a, c) if p >= 0.5 else (c, a)
        vs = {}
        if nxt:
            _, fr_host = _pod(v, rg, 17 - sd, geo)
            vs = {t: round(_win(v, t, nxt[0], fr_host) * 100, 2) for t in (fav, dog)}
        out.append({"a": fav, "b": dog, "p": round(max(p, 1 - p) * 100, 2), "kind": kind, "seed": sd,
                    "rg": rg, "site": site, "next": nxt, "vs_next": vs})
    return out


if __name__ == "__main__":
    import softfail
    softfail.run(lambda: run([a for a in sys.argv[1:] if a in ("m", "w")] or ["m", "w"], "--force" in sys.argv),
                 keep=[D.DATA], marker=D.DATA / "source_down.json")
