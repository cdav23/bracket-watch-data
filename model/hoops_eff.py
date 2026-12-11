#!/usr/bin/env python3
"""Efficiency ratings (tempo-free), the KenPom / Torvik idea built from our
own ESPN box scores:

  possessions  = FGA - OREB + TO + 0.475 x FTA   (one side is enough: both
                 teams have almost the same number)
  efficiency   = points per 100 possessions

Each team gets an offense rating O (points per 100 better than average it
scores), a defense rating D (points per 100 better than average it holds
opponents to; positive = good) and a tempo T (possessions above average).
A game is predicted as

  home efficiency = avg + O_home - (-D_away) ... written out:
  home pts/100 = avg + O_h - D_a + hca/2
  away pts/100 = avg + O_a - D_h - hca/2
  possessions  = avg_tempo + T_h + T_a
  margin       = (home pts/100 - away pts/100) x possessions / 100

Fitted like hoops_model: ridge pull toward a prior (part of last season's
ratings), Gauss-Seidel sweeps, each game's efficiency gap capped so one
blowout of a weak team doesn't count too much. Only Division I vs Division I
games with a box score are used. Stdlib only."""

import json

import hoops_data as D

BOX = D.DATA / "box"
FT_WEIGHT = 0.475
# The GDN feed repo's box scores are the single source: the live app copies
# them so both rate teams from identical numbers (ESPN sometimes corrects a box
# score after the first download). build_feed.py sets this to None, since the
# feed's own file is the source there.
BOX_MIRROR = "https://raw.githubusercontent.com/cdav23/bracket-watch-data/main/model/data/box/{g}_{season}.jsonl"


class EParams:
    def __init__(self, ridge=2.0, carry=1.0, cap=35.0, hca0=4.0, iters=40, tempo_ridge=2.0, hca_w=20.0):
        self.ridge = ridge              # games' worth of pull toward the prior (offense/defense)
        self.carry = carry              # share of last season kept as the prior
        self.cap = cap                  # largest per-100 gap one game can count for (each side)
        self.hca0 = hca0                # starting home edge, points per 100 possessions
        self.iters = iters
        self.hca_w = hca_w      # home-court games' worth of pull toward hca0
        self.tempo_ridge = tempo_ridge


def load_box(g, season):
    """{game id: possessions} for the games we have box scores for."""
    path = BOX / f"{g}_{season}.jsonl"
    out = {}
    if not path.exists():
        return out
    for ln in path.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(ln)
            if None in (r["fga"], r["oreb"], r["to"], r["fta"]):
                continue
            poss = r["fga"] - r["oreb"] + r["to"] + FT_WEIGHT * r["fta"]
            if 40 <= poss <= 110:
                out[r["id"]] = poss
        except Exception:
            pass
    return out


def rows_for(games, poss):
    """(home, away, home pts/100, away pts/100, possessions, home court 0/1) for usable games."""
    rows = []
    for x in games:
        if x.get("st") != "post" or not (x.get("hd1") and x.get("ad1")):
            continue
        p = poss.get(x["id"])
        if not p:
            continue
        rows.append((x["h"], x["a"], 100.0 * x["hs"] / p, 100.0 * x["as"] / p, p, 0.0 if x.get("neutral") else 1.0))
    return rows


def fit(rows, prior, p, start=None):
    """prior / start = {team: (O, D, T)}. Returns (ratings {team: [O, D, T]}, avg eff, avg tempo, hca)."""
    r = {t: list(v) for t, v in (start or prior).items()}
    for t, v in prior.items():
        r.setdefault(t, list(v))
    by = {}
    for i, (h, a, eh, ea, ps, home) in enumerate(rows):
        by.setdefault(h, []).append(i)
        by.setdefault(a, []).append(i)
        r.setdefault(h, list(prior.get(h, (0.0, 0.0, 0.0))))
        r.setdefault(a, list(prior.get(a, (0.0, 0.0, 0.0))))
    if not rows:
        return r, 100.0, 68.0, p.hca0
    avg = sum(eh + ea for _, _, eh, ea, _, _ in rows) / (2 * len(rows))
    tempo = sum(ps for *_, ps, _ in rows) / len(rows)
    hca = p.hca0
    cap = p.cap

    def clip(v):
        return max(-cap, min(cap, v))
    for _ in range(p.iters):
        for t, idx in by.items():
            O0, D0, T0 = prior.get(t, (0.0, 0.0, 0.0))
            on = p.ridge * O0
            dn = p.ridge * D0
            tn = p.tempo_ridge * T0
            n = 0
            for i in idx:
                h, a, eh, ea, ps, home = rows[i]
                if t == h:
                    on += clip(eh - avg - hca * home / 2) + r[a][1]
                    dn += clip(avg - ea - hca * home / 2) + r[a][0]
                    tn += ps - tempo - r[a][2]
                else:
                    on += clip(ea - avg + hca * home / 2) + r[h][1]
                    dn += clip(avg - eh + hca * home / 2) + r[h][0]
                    tn += ps - tempo - r[h][2]
                n += 1
            r[t][0] = on / (p.ridge + n)
            r[t][1] = dn / (p.ridge + n)
            r[t][2] = tn / (p.tempo_ridge + n)
        # home edge (per 100), lightly pulled toward the usual value
        hn = hd = 0.0
        for h, a, eh, ea, ps, home in rows:
            if home:
                pred = (r[h][0] - r[a][1]) - (r[a][0] - r[h][1])
                hn += (eh - ea) - pred
                hd += 1.0
        if hd:
            hca = (hn + p.hca_w * p.hca0) / (hd + p.hca_w)
        # keep the averages centred
        for k in range(3):
            m = sum(v[k] for v in r.values()) / len(r)
            for v in r.values():
                v[k] -= m
    return r, avg, tempo, hca


def margin(r, avg, tempo, hca, h, a, neutral):
    O = lambda t: r.get(t, (0.0, 0.0, 0.0))  # noqa: E731
    gap = (O(h)[0] - O(a)[1]) - (O(a)[0] - O(h)[1]) + (0.0 if neutral else hca)
    poss = tempo + O(h)[2] + O(a)[2]
    return gap * poss / 100.0


def carry_prior(final, carry):
    return {t: (carry * v[0], carry * v[1], carry * v[2]) for t, v in final.items()}


def prior_from_margin(rating, carry, tempo=68.0):
    """When there's no box-score season before: split last season's margin rating
    (points per game) evenly into offense and defense per 100 possessions."""
    k = 100.0 / tempo / 2.0
    return {t: (carry * v * k, carry * v * k, 0.0) for t, v in rating.items() if t != "nonD1"}


# ---------- live: fetch box scores for newly finished games ----------

STATS_URL = ("https://sports.core.api.espn.com/v2/sports/basketball/leagues/{sport}/events/{gid}"
             "/competitions/{gid}/competitors/{tid}/statistics")
_WANT = ("fieldGoalsAttempted", "offensiveRebounds", "totalTurnovers", "turnovers", "freeThrowsAttempted", "points")
_failed = {}          # game id -> tries, so a game ESPN never fills doesn't get asked for forever


def _box_rows(text):
    rows = {}
    for ln in text.splitlines():
        try:
            r = json.loads(ln)
            rows[r["id"]] = r
        except Exception:
            pass
    return rows


def sync_box(g, season):
    """Replace the local box scores with BOX_MIRROR's copy. Local rows for games
    the mirror doesn't have yet are kept until it does. Returns how many local
    rows were kept, or None if the mirror couldn't be read."""
    if not BOX_MIRROR:
        return None
    try:
        mirror = _box_rows(D.get(BOX_MIRROR.format(g=g, season=season), tries=2))
    except Exception:
        return None
    if len(mirror) < 50:
        return None
    path = BOX / f"{g}_{season}.jsonl"
    local = _box_rows(path.read_text(encoding="utf-8")) if path.exists() else {}
    extra = [r for k, r in local.items() if k not in mirror]
    lines = [json.dumps(r) for r in mirror.values()] + [json.dumps(r) for r in extra]
    tmp = path.with_suffix(".tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    tmp.replace(path)
    return len(extra)


def update_box(g, season, games, max_new=400, pause=0.25):
    """Fetch the home team's FGA / OREB / TO / FTA for finished Division I vs
    Division I games not saved yet (ESPN's light team-stats feed, about 29 KB a
    game) and append them to data/box/{g}_{season}.jsonl. At most max_new per
    call, so one model run never stalls for long."""
    import time
    BOX.mkdir(parents=True, exist_ok=True)
    sync_box(g, season)
    path = BOX / f"{g}_{season}.jsonl"
    have = set()
    if path.exists():
        for ln in path.read_text(encoding="utf-8").splitlines():
            try:
                have.add(json.loads(ln)["id"])
            except Exception:
                pass
    todo = [x for x in games if x.get("st") == "post" and x.get("hd1") and x.get("ad1")
            and x["id"] not in have and _failed.get(x["id"], 0) < 3][:max_new]
    n = 0
    with open(path, "a", encoding="utf-8") as fh:
        for x in todo:
            try:
                d = json.loads(D.get(STATS_URL.format(sport=D.SPORT[g], gid=x["id"], tid=x["h"]), tries=2))
                st = {s["name"]: s.get("value") for c in d["splits"]["categories"] for s in c["stats"] if s["name"] in _WANT}
                if st.get("fieldGoalsAttempted") is None:
                    raise ValueError("no box yet")
                fh.write(json.dumps({"id": x["id"], "team": x["h"], "fga": st.get("fieldGoalsAttempted"),
                                     "oreb": st.get("offensiveRebounds"), "to": st.get("totalTurnovers", st.get("turnovers")),
                                     "fta": st.get("freeThrowsAttempted"), "pts": st.get("points")}) + "\n")
                fh.flush()
                n += 1
            except Exception:
                _failed[x["id"]] = _failed.get(x["id"], 0) + 1
            time.sleep(pause)
    return n
