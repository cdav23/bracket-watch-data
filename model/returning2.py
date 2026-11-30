#!/usr/bin/env python3
"""Roster turnover weighted by production, not just minutes.

Each player's season value is a Game-Score-style total from his box-score
stats (data/pstats_{g}_{season}.json, tools/fetch_player_stats.py):
  pts + 0.4 fgm - 0.7 fga - 0.4 (fta - ftm) + 0.5 reb + stl + 0.7 ast + 0.7 blk - 0.4 pf - to
(floored at 0). For season S and each team:
  ret_p   share of last season's team production by players on this season's roster
          (graduates, transfers out and pros all count as lost)
  tr_p    production this season's newcomers had last season at OTHER Division I
          teams, as a share of the team's own production last season
  tr_q    production-weighted rating of the teams those transfers came from
  fr      recruiting value of this season's freshmen (recruits.py), 0 if none
Starting rating:
  cm x E + (r - cm) x (A + B x ret_p) + C x tr_p + D x tr_p x (tr_q - cm) + F x fr + K"""
import json

import hoops_data as D
import returning as R


def load(name):
    try:
        return json.loads((D.DATA / name).read_text(encoding="utf-8"))
    except Exception:
        return {}


def value(s):
    v = (s.get("pts", 0) + 0.4 * s.get("fgm", 0) - 0.7 * s.get("fga", 0) - 0.4 * (s.get("fta", 0) - s.get("ftm", 0))
         + 0.5 * s.get("reb", 0) + s.get("stl", 0) + 0.7 * s.get("ast", 0) + 0.7 * s.get("blk", 0)
         - 0.4 * s.get("pf", 0) - s.get("to", 0))
    return max(0.0, v)


def season_team(g, season):
    """{player: team} for a finished season: the box-score roster of each team's
    last game (data/boxroster_{g}_{season}.json). ESPN's player stats feed lists
    players under their CURRENT team, so it can't be used for past seasons."""
    out = {}
    for t, ids in load(f"boxroster_{g}_{season}.json").items():
        for a in ids:
            out.setdefault(a, t)
    return out


def roster_now(g, season, live):
    """{team: set(ids)} for season S. Past seasons: box-score roster of the last
    game, players with minutes only. Live season: the stats feed (current team
    is right for the live season) plus the box-score/cleaned roster lists, so
    players who haven't played yet still count."""
    out = {}
    if live:
        for a, s in load(f"pstats_{g}_{season}.json").items():
            if s.get("team"):
                out.setdefault(s["team"], set()).add(a)
        for t, ids in R.membership(g, season, False).items():
            out.setdefault(t, set()).update(ids)
        return out
    played = load(f"pstats_{g}_{season}.json")
    for a, t in season_team(g, season).items():
        if (played.get(a) or {}).get("min", 0) > 0:
            out.setdefault(t, set()).add(a)
    return out


def features(g, season, prev_rating, teams, live=False, fresh=None):
    prev = load(f"pstats_{g}_{season - 1}.json")
    old_team = season_team(g, season - 1)
    now = roster_now(g, season, live)
    if not prev or not now or not old_team:
        return {}
    val = {a: value(prev[a]) for a in old_team if a in prev}
    team_prod = {}
    for a, t in old_team.items():
        team_prod[t] = team_prod.get(t, 0.0) + val.get(a, 0.0)
    by_conf = {}
    for t, info in teams.items():
        if t in prev_rating:
            by_conf.setdefault(info["conf"], []).append(prev_rating[t])
    cmean = {c: sum(v) / len(v) for c, v in by_conf.items()}
    fresh = fresh or {}
    out = {}
    for t, info in teams.items():
        total = team_prod.get(t, 0.0)
        ids = now.get(t, set())
        if total <= 0 or not ids or t not in prev_rating:
            continue
        back = sum(val.get(a, 0.0) for a in ids if old_team.get(a) == t)
        tp = tq = 0.0
        for a in ids:
            o = old_team.get(a)
            if o and o != t and o in prev_rating and val.get(a, 0.0) > 0:
                tp += val[a]
                tq += val[a] * prev_rating[o]
        cm = cmean.get(info["conf"], 0.0)
        out[t] = {"ret": min(1.0, back / total), "tr": min(1.5, tp / total), "tr_q": tq / tp if tp else cm,
                  "cm": cm, "r": prev_rating[t], "fr": fresh.get(t, 0.0)}
    return out


def row(f, use_fr=True):
    r = [f["cm"], f["r"] - f["cm"], f["ret"] * (f["r"] - f["cm"]), f["tr"], f["tr"] * (f["tr_q"] - f["cm"])]
    if use_fr:
        r.append(f["fr"])
    return r + [1.0]


def predict(f, coef):
    return sum(c * v for c, v in zip(coef, row(f, len(coef) == 7)))
