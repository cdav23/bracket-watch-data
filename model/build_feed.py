"""Build the Bracket Watch feed: men's and women's projections from the hoops
model, one compact JSON per gender in ../feed/ (every team's odds, bracket
slot, sites, next game and today's stakes, plus its panel logos).

    python build_feed.py [m|w ...]
"""
import json
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

import bracket as B
import hoops_data as D
import server as SV

ROOT = Path(__file__).resolve().parent.parent
FEED = ROOT / "feed"
LOGOS = ROOT / "logos.json"      # {team id: {"lg": 12px, "lb": 20px}} made by tools/make_logos.py
FEED_VERSION = 1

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
            stakes[t] = {"if_w": round(ih if home else ia, 1), "if_l": round(ia if home else ih, 1), "g": gm}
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
                  "mk": round(s["make"] * 100, 1), "au": round(s["auto"] * 100, 1), "one": round(s["one"] * 100, 1),
                  "t4": round(s["top4"] * 100, 1), "as": round(s["avg_seed"], 1) if s["avg_seed"] else None,
                  "pos": v["model_rank"].get(t), "net": v["net"].get(t), "ap": v["ap"].get(t),
                  "ln": b["line_of"].get(t), "pl": (v.get("prev_lines") or {}).get(t), "rg": r,
                  "pod": (sites["pod"].get(f"{r}|{B.SEED_POD[sd]}") or {}).get("site") if r else None,
                  "vs": slot_opp.get(t, []), "or": any(t in (a, c) for a, c, _ in b["opening"]),
                  "ors": or_site.get(t), "auto": t in b["auto"], "nx": nxt, "lg": lg.get("lg"), "lb": lg.get("lb"),
                  "pm": round((v.get("prev_make") or {}).get(t, s["make"] * 100), 1)}
    at = b["at_large"]
    in_or = {t for a, c, _ in b["opening"] for t in (a, c)}
    return {"v": FEED_VERSION, "g": v["g"], "season": v["season"], "model": SV.MODEL_VERSION,
            "updated": datetime.now(timezone.utc).isoformat(timespec="minutes"),
            "sims": v["n"], "net_official": v["net_through"] is not None, "net_through": v["net_through"],
            "field": v["field"],
            "regions": {r: sites["label"][r].split("·")[-1].strip() for r in sites["label"]},
            "one": b["curve"][:4],
            "byes": [t for t in at if t not in in_or][-4:], "last_in": [t for t in at if t in in_or][-4:],
            "first_out": b["out"][:4], "next_out": b["out"][4:8],
            "dropped": [t for t in (v.get("prev_lines") or {}) if t not in b["line_of"] and t in teams],
            "rise": movers(out)[0], "fall": movers(out)[1],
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


def main(genders):
    FEED.mkdir(exist_ok=True)
    logos = json.loads(LOGOS.read_text(encoding="utf-8")) if LOGOS.exists() else {}
    season = D.season_of(date.today())
    for g in genders:
        t0 = time.time()
        games = D.season_games(g, season, pause=0.2)
        v = SV.build_view(g, season, games)
        js = json.dumps(feed_for(v, logos), separators=(",", ":"))
        (FEED / f"feed_{g}.json").write_text(js, encoding="utf-8")
        print(f"{g}: {len(games)} games, {v['n']} sims, feed {len(js) // 1024} KB, {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main([a for a in sys.argv[1:] if a in ("m", "w")] or ["m", "w"])
