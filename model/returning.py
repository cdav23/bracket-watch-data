#!/usr/bin/env python3
"""Returning minutes and transfers: how much of last season's team is back.

For season S and each team:
  ret     share of last season's minutes (on last season's roster) played by
          players on this season's roster
  tr      minutes this season's newcomers played last season for OTHER
          Division I teams, as a share of the team's own minutes last season
  tr_q    minutes-weighted rating of the teams those transfers came from

Season rosters come from data/rosters_{g}_{season}.json (tools/fetch_rosters.py);
minutes from data/players_{g}_{season}.json (tools/fetch_player_minutes.py).

The starting rating then becomes
  conf avg x E + (last rating - conf avg) x (A + B x ret) + C x tr x (tr_q - conf avg) + K
with COEF fitted on 2024-25 and 2025-26 (tools/prior_test.py). Teams without
roster data keep the plain prior."""
import json

import hoops_data as D


def load(name):
    try:
        return json.loads((D.DATA / name).read_text(encoding="utf-8"))
    except Exception:
        return {}


def clean_roster(g, season, played_only):
    """{team: [ids]} with ESPN's stale listings removed: older season rosters
    keep players who left, so a player listed by two teams loses the team he
    was on the season before (if that leaves exactly one). played_only: keep
    only players with minutes that season (past seasons: drops listed players
    who never played, e.g. graduates still on the list)."""
    ros, before = load(f"rosters_{g}_{season}.json"), load(f"rosters_{g}_{season - 1}.json")
    if not ros:
        return {}
    mins = load(f"players_{g}_{season}.json") if played_only else {}
    where, prev_where = {}, {}
    for t, ids in ros.items():
        for a in ids:
            where.setdefault(a, set()).add(t)
    for t, ids in before.items():
        for a in ids:
            prev_where.setdefault(a, set()).add(t)
    out = {}
    for a, ts in where.items():
        if len(ts) > 1:
            ts = ts - prev_where.get(a, set())
            if len(ts) != 1:
                continue                                  # can't tell which team: leave the player out
        if played_only and (mins.get(a) or {}).get("min", 0) <= 0:
            continue
        out.setdefault(next(iter(ts)), []).append(a)
    return out


def membership(g, season, played_only):
    """{team: [ids]}: the box-score roster of the team's last game that season
    (tools/fetch_box_rosters.py), else ESPN's season roster, cleaned."""
    box = load(f"boxroster_{g}_{season}.json")
    if box:
        ros = clean_roster(g, season, played_only)
        return {t: box.get(t) or ros.get(t, []) for t in set(box) | set(ros)}
    return clean_roster(g, season, played_only)


def features(g, season, prev_rating, teams, now_played_only=True):
    """{team: {"ret", "tr", "tr_q", "cm", "r"}} for teams with roster data.
    now_played_only: this season's roster counts only players with minutes
    (for past seasons; the live season uses the roster as listed)."""
    ros_prev = membership(g, season - 1, True)
    ros_now = membership(g, season, now_played_only)
    mins = load(f"players_{g}_{season - 1}.json")
    if not ros_prev or not ros_now or not mins:
        return {}
    m = lambda a: (mins.get(a) or {}).get("min", 0.0)
    old_team = {}
    for t, ids in ros_prev.items():
        for a in ids:
            if m(a) > 0:
                old_team.setdefault(a, t)
    by_conf = {}
    for t, info in teams.items():
        if t in prev_rating:
            by_conf.setdefault(info["conf"], []).append(prev_rating[t])
    cmean = {c: sum(v) / len(v) for c, v in by_conf.items()}
    out = {}
    for t, info in teams.items():
        prev_ids, now_ids = set(ros_prev.get(t, [])), set(ros_now.get(t, []))
        total = sum(m(a) for a in prev_ids)
        if total <= 0 or not now_ids or t not in prev_rating:
            continue
        back = sum(m(a) for a in now_ids & prev_ids)
        tmin = tq = 0.0
        for a in now_ids - prev_ids:
            o = old_team.get(a)
            if o and o != t and o in prev_rating:
                tmin += m(a)
                tq += m(a) * prev_rating[o]
        cm = cmean.get(info["conf"], 0.0)
        out[t] = {"ret": min(1.0, back / total), "tr": min(1.5, tmin / total),
                  "tr_q": tq / tmin if tmin else cm, "cm": cm, "r": prev_rating[t]}
    return out


def predict(f, coef):
    E, A, B, C, K = coef
    return f["cm"] * E + (f["r"] - f["cm"]) * (A + B * f["ret"]) + C * f["tr"] * (f["tr_q"] - f["cm"]) + K
