#!/usr/bin/env python3
"""Hoops '27 Predictor: college basketball (men's and women's) team
ratings, a season simulator with every conference tournament, and a
rough NCAA tournament field (76 teams from 2027), in the CFP '26
Predictor's style. Pages: Bracket Odds (chance to make the field, seeds),
Mock Bracket (one projected field by region, with movement since the day
before), Today (games in order of importance: how far each result moves
teams' chances of making the field), Conference Races, Power Ratings.

Run: python server.py  (serves http://127.0.0.1:8944/)
Stdlib only. The field uses the committee-fitted resume formula
(data/field_weights.json) with our NET stand-in until the NCAA's is out."""

import json
import math
import threading
import time
import traceback
import webbrowser
from datetime import date, datetime, timedelta, timezone
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import bracket as B
import conf_tourneys as C
import conf_dates as CD
import viewcodec as VC
import hoops_data as D
import hoops_eff as E
import hoops_model as M
import hoops_sim as S
import net as N
import recruits as RC
import returning as RET
import returning2 as RET2

PORT = 8944
LIVE_POLL = 60             # today's scores
FULL_POLL = 30 * 60        # the whole schedule
POLL_POLL = 30 * 60        # AP poll
SIMS = 10000      # split over the cores (hoops_sim.SIM_WORKERS)
SIM_SEED = 2027       # same data -> same numbers on every rebuild (no random wobble)
FIELD_WEIGHTS_FILE = Path(__file__).resolve().parent / "data" / "field_weights.json"


def field_weights(g):
    """Calibrated committee resume weights (tools/field_calibrate.py), or None."""
    try:
        return json.loads(FIELD_WEIGHTS_FILE.read_text(encoding="utf-8"))[g]["weights"]
    except (OSError, ValueError, KeyError):
        return None


def sim_net(g, season, teams, games, eff):
    """NET ranks for the sim's quadrants: the NCAA's once published, else the
    efficiency stand-in."""
    off = N.official(g, season, teams, games)
    return off[0] if off else N.stand_in(teams, eff, {})
MIN_REBUILD = 10 * 60      # re-rate + re-simulate at most this often per gender (game nights bring finals nonstop)
LIVE_REBUILD = 10 * 60     # games in progress (score/clock only): re-simulate at most this often per gender
SAFE_REBUILD = 60 * 60     # rebuild at least this often, whatever changed (keeps the view in step with the feed)
# The simulations run on GitHub (bracket-watch-data, every 10 minutes) and this
# app shows them. If GitHub hasn't checked in for REMOTE_STALE, this PC
# simulates on its own until it does.
REMOTE = True
REMOTE_STALE = 30 * 60
S.LIVE_SIMS.update(m=True, w=True)   # the sims start games in progress from their score and time left
PAGE_REFRESH = 60
MIN_RESULT_SIMS = 100      # finals: fewer simulated wins than this can't measure what the result did
UPSET_BREWING = 20.0       # live win chance (%) that moves a lopsided game's underdog up to a full card
RARE_UPSET = 0.05          # below this upset chance the "if the underdog wins" seasons are too few
MIN_SWING = 0.5            # percentage points; smaller rounds to 0 on the page
# Bump when the model changes: tip-off snapshots taken by an older model are
# ignored, so "tip-off -> now" never mixes two different models (11/2: George
# Washington showed +36 from a pre-tournament snapshot).
MODEL_VERSION = "2026-12-30 Summit quarterfinals over two days + Big 12 ties ranked at once + 2026-12-14 daily score-correction re-check + rebuild on schedule changes + hourly + 2026-12-12 fixed game order + team order for random draws + 2026-12-11 schedule-credit cut 0.5 (men + women) + women's rating spread x1.08 + neutral-site draws keyed to teams + committee noise 0.45 (was 0.2) + per-game random slots + all-quadrant resume + drift + men's tourney rest + per-sim quad re-grading"
# The arrows' baseline bracket is rebuilt when the model or the bracketing rules change.
BRACKET_RULES = "2026-11-30 conference separation (first round last resort) + geography + make + women's regionals by s-curve distance"
BASE_VERSION = MODEL_VERSION + " | " + BRACKET_RULES
LOGO = "https://a.espncdn.com/i/teamlogos/ncaa/500/{id}.png"
# logos too dark for dark mode: ESPN's own dark-background version is shown there instead
DARK_LOGOS = {"328": "Utah State", "277": "West Virginia", "245": "Texas A&M", "2132": "Cincinnati", "2294": "Iowa",
              "154": "Wake Forest", "2440": "Nevada", "25": "California", "2198": "E Kentucky", "257": "Richmond",
              "299": "Long Beach St",
              # dark blues and greens
              "213": "Penn State", "87": "Notre Dame", "258": "Virginia", "127": "Michigan St", "2184": "Duquesne",
              "198": "Oral Roberts", "242": "Rice", "2511": "Queens", "302": "UC Davis", "2272": "High Point",
              "2005": "Air Force", "239": "Baylor", "2429": "Charlotte"}
# ESPN's dark West Virginia logo is white; this is the same shape in the school's gold (#EAAA00)
DARK_LOGO_OWN = {"277": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAGAAAABgCAYAAADimHc4AAALbklEQVR42u2de6wcdRXHPzOztyjP1AoxPkAgWoPRSmiERGLQxKKtRJEYE0EgSl9UQSh92YCPiohYTRFatdYqqKGVIFSsFcUSUWtDUImIiUpBgQilthR7bWnv7vjH7xx6Mu693fnNb2Z35+4kk+7t7v525jy+5/2baPt6BkcXj3hAggEDBgwYHN07Gpm/IyAJsG4KtOTfOhyRCGsUYK2mpUujDeFGAmtYqwYo0RLClaYBkRD/WOCjBSX3v8AjwGa58KhETYgywlPG+ipAZwFvBI4ouN63gWeVLlkGvBL4YqCL3wqcDzxaoiakFUj+a4FbgTMDrbupHQP0GAkIQacDG4CpwP6AmhCZtTYAQ8AMea8V+DcOA+4EpgSky8hYXlAksBTiPACcAtwg+JkEuoFECP1J4L3A2cCiEn6jCSwT4h8ISJeoKjd0SLg9D3iPvE4CwEITOFGI05R1Py34HOI3ElnnbcB8ed3o1zggFkj4FjBJXscFoSEFVhpjGAETgDVm7aigUX+pWS+U+9k1BrTEuK+S13FBWDgfeLeRdpXY04ErC0KR/sZ1wGR5Hfd7JKwE+iBwoSdMqCa9HPhqG0ZazJ4svxF7XudZwOVVEL/KVIRqwo3ACR6aoP74VyRWyUKZQsRLBO4ic+aBtiPk++T8fl8wIAWOkUAkzXGDKt3TgI+MATEqwWcCl+WUYPWsbgBOrkr6q07GKYHeCVzVIVYrgw4Xw5segmnKrC8IITvRNL2uacDcwO5sz2VDlUCfB97cgT3Qz3+2Q4Jahq3ugGEKPUcD3+zg86UzIDXR8KHOZgE37zDgFokVRnMbVTKnAlfkgAX93js6kOjE2JYTPKEnNfFIJ2c6FgPyRHSJZz5GCTQFuHYUAkXms18370c5Mf16yeW00xy9jhnAxzwDrtSk8PPQ7v+yoUrEZ+WG6SCLerJIWeShugotC4CNwH3m/2zEexVwmgdx1Gs6CviGpCviNtAzUd5PPSVf7/nXwBNyzZqPSk0CspWh8Ys0jwoW5acB6wRD87ptmqr+h2jDHnNTKXAS8CeBK1+XUBl3iUS2idG4pmQ5L/AwvErYXcAHgF+FsgF5k3H3ABd5ppttuvdGeZ0YBqySlEARw6hQtBx4tbweEoKfK8T3CQxVY2YJ8RsmKk+KJOPyGOERuZkNYlATD8OsOHyRRMpq3C8E3hUguRaZ+GOVgYFjzd+xR0kxAdYDd5ikY9OcHRvhohCkF/8y4M+SKsjr3lp1fr2kfh8TfA7lKisUXQx8F7gdOM8DehTbd0v29ZnMPVC0KJ/3UNjYIa7i9z20QA3uJJHKPfI6ZECkkfgykf7zzLX73O9i4F+eWk9IDch6NT8BpnsSz2J92QGRz/p6T/cDbw9B/JCRsN7QPGDYs/yormOrROKnnuvrveyX4K7nUhEa6DwOLC1QhI9LTo9Enuur9F8vtq4Rqk0lCticGxms/S2uQFJpYqukQ9MTfwXeIlqQhurIiEtoEWkBs031P61JZ9xcYF/oPqe4BGlpAA8BXzKBUD9LfwKsxTWaNUJ3yEUlzAcoFA0Bf8SVCFv0XyOwCs4OXHvNrqI+f1X1AFXPfcCckmGoVaKGaZR8JfDvTJtizxdkFIruw9VYkxKaW1PjNaUlQc89ElwmZTXnxhV4DwslagzZH9oUidwo+ZgoIIE0ptkrcU2ZzcWlMkBvZBeuSB7qRlLThT0LV0zZGRAiVHA+B/y97Bb7uCIv4nZck2sIVdY1FwJPAc+JixiCUC3jxX25Ci+uCs9ENeEy4PmCmqC2ZTNws8m9r8cVVxoFu5g1wJpbVRwTV+TOxbiS3eICkqqEGMZVuCJTEI+BT+Cqa75Sq5q1EthShs/fzbYUvblVuPqpDxTpGouAbYbQqmG7xR5EHqkCFZInOZjLalLTKcnZkk/Jo94KPb800DNigj59/15ci0leBluY3J2BSS0zxoHOrjFAifQIrnOtU6hQ4uwBZmaIY9PLqiFLgIflt1o5NOtO4EeGeZFZt2mCvqJn6amITtIUCfB7XFnvUGkKLSfOE3y2jDsJ17i1zqzRAk7Fzagdqr9foWpYruXJNhB2DvB+4HizTlTAGbkEV3KNgVajYvixhY3ZYg/SMSpUFlos8RWClguBfgf803R1/AG4BtfnP1ZPka61VJyEhpnjnYRrNpgemAZHddsGqMr/po1Et5OY4Qz0xELUC4D3yd/fMZ+3xZP7x/Bm9HNbjV1RbZwA3C3EH2nT9VD07PpWBXqjS0Ty2rmm6l4uEJVNzHdfxcFeogO4oQrbca1adbHYjmzskZrfmJPxppqiEWeIpjba9P0UOaNeYIDe7PPAx9sQSKHnF+K6JoYhKa6TeaK8Vgm/loMd1+q9bMN1a2TdSoWe5biUeWJ+9xSJV5ocbB6u5WYdKq0bgB8aXFdG/GcU6JlpoCEx3soEgaIhkxdqSDb2LsMo1b5tuLb3OGODVsla1GlCphP/+zkh6AGT63k8492cKH5+tqdHmXOqELWZ0ZpZuKZYGz/Mk4SedTdn4lpOKqtlxz1QdYqBpyWVoJJ8Bwfb0u1+E2uAI0fxmpTgi3EzviPGBd2O2wOjKeuvxm0ZkJhY4hViuCut3jWgZ7oOvofbV+I4gaUo43JejmuHH82ttIN5a0Ub9hmC3i2G9XhTQ7DrrxC70qySAVEP7RnXzhPS/3uD+PZDHQxON81gx1yTIW23vmrNDGFQFdDzJonUY6AV91gRPMkYVo2c1+JGUDsxjCrRczLGumWi8CgzmnpTN+bDenHLsqaJRGOD6WfkbFVXz2Y1rnM7NZCj6ytTljH6GNO43TNOoWEK8BkPaLBbJKxs4zWplpzmMVPcTmC8ouBeZYBK6tFimIc8R5SUyB8CPtxGg2LPAUDapKrznHGveUGMsd3NpIIlQdWEm3CjRE/JugckQp7qOaShzFonxrvTUmsksU2wIb2yIWg6buagiHei3/0ZbpeVBHgNbgDw8JzapTHDftGsH9fVBijRNgK3FeymUCg6W6LfpqQbjvTwfNSWLBDiT/BI1EW9GgeM5skch+vJn1hgXFWhYSfwNTHseYmvhvphCfKi7B6gdds5V93CZ0TiihTKlXGTPIlv11lsCJ/Wfeti2x5+b4BWEd8RJb2OzQKLwbom+qFlPDUDEnsLNkv5jiiph7ModJo67pM+/Rj4Gy7VnFTVs5PB/tuAB0L/ftQnD3Cwm2c/gJvVqiJxpji/H9c18VjoOYF+mVpJzTYKswwB0oq0byWughb3w4RMmcRoiAasqACKlPg7ce0tpcwJxH06Mnq16ZRolWz8r8PNiSX9NKJUtkc0DFxa4vSKHTy/ucxm3biPR0c3Ud78ljJ6qbi+cVn2pl+fIWMnGHcE9kyUwQ+K6xkHfqpILRjQMt0O80ua41pU8sYhff8UJZXUW3DjpI2A82ebJPVRetDX74+xUqy+FNdkVSQ2sL2hi6sq0Pc7A9RbeRTXjl5EYnWtW3FTkpWMKUU1eJakTbBtxRXaffeC24trzn2irK0J6vgkPdtqPttIbeoR4K3ADXpU9vyzujzKUNvZH8Q94CFP1KrQsx03nF3pw+fq9CxJleJrcj67TGOKZbhtFeIqN5mqEwPsJhtzO0xTtMx2ZKurnA+u69NUFYp+jtug9VBekTLtU8ALVUt/XR9nq1I9X3B9NG9GPaUtuHb1UlMO440BEW6XqyvGkGoNtBZ2qzO6zg90Vun+AfDTNlCkBvsu/PeuGDAgR5piTybginD9oUu6JfnjgQG2qHK1kXKV/jXAX7rh+dQtFdHpbr5bgLeK5L8AvA7XdRd1c2/TmHofdjffWUL8IQnWnu6FR643qP+hkPMQ7pk3k3EP7ukq9IwXCGrXXkivtYCPlyM1m/z1zNFgfB3NgQYMjgEDBgwYHC8e/wNj6eQ6hyCDxwAAAABJRU5ErkJggg=="}
DARK_LOGO_CSS = "\n".join(f':root[data-theme="dark"] img[src$="/ncaa/500/{t}.png"] {{ content:url("{DARK_LOGO_OWN.get(t) or f"https://a.espncdn.com/i/teamlogos/ncaa/500-dark/{t}.png"}"); }}'
                          for t in DARK_LOGOS)
CONF_LOGO = "https://a.espncdn.com/i/teamlogos/ncaa_conf/500/{slug}.png"
# ESPN conference id -> logo file name (ESPN's numbered conference logo files are gone)
CONF_SLUG = {"1": "america_east", "2": "acc", "3": "atlantic_10", "4": "big_east", "5": "big_sky", "6": "big_south",
             "7": "big_ten", "8": "big_12", "9": "big_west", "10": "coastal", "11": "conference_usa", "12": "ivy",
             "13": "metro", "14": "mid_american", "16": "meac", "18": "missouri_valley", "19": "northeast",
             "20": "ohio_valley", "21": "pac_12", "22": "patriot_league", "23": "sec", "24": "southern",
             "25": "southland", "26": "swac", "27": "sun_belt", "29": "west_coast", "30": "uac",
             "44": "mountain_west", "45": "horizon", "46": "atlantic_sun", "47": "summit_league",
             "49": "summit_league", "62": "american"}

# Settings from the walk-forward tests on 2025-26 (tools/model_test.py, tools/round2.py)
PARAMS = {
    # men's: carry 1.0 ridge 2 cap 22.5 -> log loss 0.5335, 72.1% picked right (no carry-over: 0.5622)
    # women's: carry 1.0 ridge 2 cap 25 -> log loss 0.4662, 76.7% picked right (no carry-over: 0.5056)
    "m": M.Params(cap=22.5, ridge=2.0, carry=1.0, sigma=10.0),
    "w": M.Params(cap=25.0, ridge=2.0, carry=1.0, sigma=9.5),
}

# RATING SPREAD: the fitted ratings come out squeezed for women: in walk-forward
# 2024-25 / 2025-26, actual margins ran 1.08x the predicted ones in both seasons
# (men 1.01), and teams on a winning streak beat predictions by +0.66 pts
# (+0.13 after stretching). Ratings and home edge are stretched by this factor;
# SIGMA, PRIOR_SD and hoops_sim.DRIFT_SD are widened by the same factor, so
# win chances are unchanged and predicted margins come out the right size.
RATING_SPREAD = {"m": 1.0, "w": 1.08}

# How far a team's rating typically moves from one season to the next (sd, 2024-25 -> 2025-26):
# the starting uncertainty of each rating in the simulations.
PRIOR_SD = {"m": 4.6, "w": 5.6 * RATING_SPREAD["w"]}

# BLEND (11/3/2026, tools/eff_test.py on 2024-25 and 2025-26, men and women):
# the rating used everywhere is 65% efficiency rating (points per 100
# possessions from ESPN box scores, hoops_eff.py, converted to points per game
# at the average tempo) + 35% the margin rating above. Log loss improved in
# all four tests (m 2026 .5320 -> .5287, m 2025 .5296 -> .5281, w 2026 .4651
# -> .4604, w 2025 .4580 -> .4550), most in Nov-Dec; picks right ~unchanged.
# The blend's best game-to-game spread is wider: SIGMA below replaces each
# Params.sigma for win chances and the simulations.
EFF_WEIGHT = 0.65
EPARAMS = E.EParams(cap=50.0)
SIGMA = {"m": 11.0, "w": 11.0 * RATING_SPREAD["w"]}

# HOME EDGE: early-season home games are mostly big schools hosting small ones,
# so the fitted home edge opens at 5-7 points and takes a month to settle.
# Each fit now pulls it toward the usual value with HCA_W home games' worth of
# weight (was 20). Walk-forward on 2024-25 and 2025-26 (m and w), blend log loss:
# m25 .5277 -> .5272, m26 .5290 -> .5284, w25 .4539 -> .4530, w26 .4600 -> .4591,
# gains mostly in November; 600 beat 100/250 and a fixed edge.
# HOME_EDGE = (points per game for the margin rating, points per 100 possessions for efficiency).
HOME_EDGE = {"m": (2.8, 4.1), "w": (2.3, 3.3)}
HCA_W = 600.0

# CONFERENCE PULL: each team's starting rating (last season's final) is moved
# CONF_PULL of the way toward its current conference's average (offense and
# defense separately for efficiency). Walk-forward 2024-25 and 2025-26, blend
# log loss: m25 .5272 -> .5270, m26 .5284 -> .5279, w25 .4530 -> .4528,
# w26 .4591 -> .4576, mostly November; 20% was better than now in all four
# (30%+ slipped for w25).
CONF_PULL = 0.2


def conf_pull(prior, teams, idx=None):
    """Pull each team's prior CONF_PULL toward its conference average.
    idx: which parts of a tuple prior to pull (efficiency: offense, defense)."""
    by = {}
    for t, info in teams.items():
        if t in prior:
            by.setdefault(info["conf"], []).append(t)
    out = dict(prior)
    for mem in by.values():
        if idx is None:
            mu = sum(prior[t] for t in mem) / len(mem)
            for t in mem:
                out[t] = mu + (1 - CONF_PULL) * (prior[t] - mu)
        else:
            mu = [sum(prior[t][i] for t in mem) / len(mem) for i in range(len(prior[mem[0]]))]
            for t in mem:
                v = list(prior[t])
                for i in idx:
                    v[i] = mu[i] + (1 - CONF_PULL) * (v[i] - mu[i])
                out[t] = tuple(v)
    return out

ROOT = Path(__file__).resolve().parent

# ---------- state ----------

class State:
    def __init__(self):
        self.lock = threading.Lock()
        self.view = {}
        self.updated = {}
        self.checked = None
        self.error = None
        self.source = {}

    def store(self, g, view, when=None, source="this PC"):
        with self.lock:
            self.view[g] = view
            self.updated[g] = when or datetime.now()
            self.source[g] = source

    def mark(self, error=None):
        with self.lock:
            self.checked = datetime.now()
            self.error = error

    def snapshot(self, g):
        with self.lock:
            return self.view.get(g), self.updated.get(g), self.error, self.checked


state = State()
_prev_final = {}
_polls = {}


def load_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def prev_final(g, season, p):
    """Last season's final ratings (fitted once, kept in data/)."""
    if g in _prev_final:
        return _prev_final[g]
    path = D.DATA / f"final_{g}_{season - 1}.json"
    if path.exists():
        r = json.loads(path.read_text(encoding="utf-8"))
    else:
        games = D.season_games(g, season - 1, pause=0.2)
        r, _ = M.fit(games, {}, M.Params(cap=p.cap, ridge=p.ridge, carry=0, iters=300))
        path.write_text(json.dumps(r), encoding="utf-8")
    _prev_final[g] = r
    return r


_prev_eff = {}


def prev_eff_final(g, season):
    """Last season's final efficiency ratings (fitted once, kept in data/). If
    there are no box scores for last season, last season's margin rating split
    into offense and defense."""
    if g in _prev_eff:
        return _prev_eff[g]
    path = D.DATA / f"final_eff_{g}_{season - 1}.json"
    if path.exists():
        r = json.loads(path.read_text(encoding="utf-8"))
    else:
        poss = E.load_box(g, season - 1)
        if len(poss) > 3000:
            r, *_ = E.fit(E.rows_for(D.season_games(g, season - 1), poss), {},
                          E.EParams(ridge=EPARAMS.ridge, cap=EPARAMS.cap, carry=0, iters=150))
        else:
            r = {t: list(v) for t, v in E.prior_from_margin(prev_final(g, season, PARAMS[g]), 1.0).items()}
        path.write_text(json.dumps(r), encoding="utf-8")
    _prev_eff[g] = r
    return r


# RETURNING MINUTES (returning.py, tools/prior_test.py): each starting rating
# moves toward what last season's returning minutes and incoming transfers
# predict, at RETURNING_SCALE strength. Walk-forward 2024-25 / 2025-26 (each
# season fit on the other), blend log loss at half strength: m25 .5270 -> .5267,
# m26 .5279 -> .5279, w25 .4528 -> .4527, w26 .4576 -> .4571, gains in
# November; full strength hurt m26. Rosters = box scores of each team's last
# game (ESPN's season rosters are unreliable); computed once per season and
# kept in data/returning_shift_{g}_{season}.json.
#
# PRODUCTION + RECRUITS (returning2.py, recruits.py, tools/prior2_test.py),
# deployed 2026-11-10 in place of the minutes version: returning players,
# departures (graduates, transfers out, pros) and incoming transfers are
# weighted by box-score production (Game-Score-style, ESPN season stats; which
# team a player was on comes from box-score rosters, since ESPN's stats feed
# lists players under their CURRENT team), plus freshmen by ESPN 100 /
# SCNext 100 rank. Walk-forward log loss vs the minutes version at x0.5:
# m25 .5267 -> .5261, m26 .5279 -> .5277, w25 .4527 -> .4521, w26 .4571 -> .4568
# (x0.75; gains in November). Preseason error vs final rating (m26) 3.99 -> 3.81.
RETURNING_SCALE = 0.75
RETURNING_TEMPO = 69.0       # points per game per point per 100 possessions x 100 (average tempo)
_ret_shift = {}


def ensure_roster_data(g, season):
    """Fetch anything the production + recruits prior needs that isn't saved yet:
    last season's and this season's player stats, last season's box-score
    rosters, and this season's freshman class (recruiting class season - 1)."""
    import importlib.util
    tools = Path(__file__).resolve().parent / "tools"

    def tool(name):
        spec = importlib.util.spec_from_file_location(name, tools / f"{name}.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    try:
        for s in (season - 1, season):
            if not (D.DATA / f"pstats_{g}_{s}.json").exists():
                tool("fetch_player_stats").fetch(g, s)
        if not (D.DATA / f"boxroster_{g}_{season - 1}.json").exists():
            tool("fetch_box_rosters").fetch(g, season - 1)
        if not RC.load(g, season - 1):
            RC.fetch(g, season - 1)
    except Exception:
        traceback.print_exc()


_roster_feats = {}


def roster_feats(g, season):
    """{team: {"ret", "tr", "fr"}} behind the production + recruits prior (shown on
    Power Ratings); computed once per season, data/roster_feats_{g}_{season}.json."""
    key = (g, season)
    if key in _roster_feats:
        return _roster_feats[key]
    path = D.DATA / f"roster_feats_{g}_{season}.json"
    out = {}
    if path.exists():
        out = json.loads(path.read_text(encoding="utf-8"))
    else:
        try:
            ensure_roster_data(g, season)
            p, teams = PARAMS[g], D.teams(g, season)
            prev = prev_final(g, season, p)
            live = season >= D.season_of(date.today())
            feats = RET2.features(g, season, prev, teams, live=live, fresh=RC.team_values(g, season))
            out = {t: {"ret": round(f["ret"], 3), "tr": round(f["tr"], 3), "fr": round(f["fr"], 2)} for t, f in feats.items()}
            if out:
                path.write_text(json.dumps(out), encoding="utf-8")
        except Exception:
            traceback.print_exc()
    _roster_feats[key] = out
    return out


def roster_cell(v, t):
    f = roster_feats(v["g"], v["season"]).get(t)
    if not f:
        return '<td class="num muted">&ndash;</td>'
    sh = returning_shift(v["g"], v["season"]).get(t, 0.0)
    tip = (f"{f['ret']:.0%} of last season's production is back; transfers in bring {f['tr']:.0%} as much "
           f"production as the team had last season; freshman recruiting value {f['fr']:.2f} (No. 1 recruit = 1.0). "
           f"Starting rating moved {sh:+.1f} points for this.")
    return (f'<td class="num roster" title="{esc(tip)}">{f["ret"]:.0%} &middot; {f["tr"]:.0%} &middot; '
            f'{f["fr"]:.1f}</td>')


def returning_shift(g, season):
    """{team: points per game added to the starting rating}."""
    key = (g, season)
    if key in _ret_shift:
        return _ret_shift[key]
    path = D.DATA / f"returning_shift_{g}_{season}.json"
    if path.exists():
        _ret_shift[key] = json.loads(path.read_text(encoding="utf-8"))
        return _ret_shift[key]
    out = {}
    try:
        ensure_roster_data(g, season)
        coef = json.loads((D.DATA / "returning2_coef.json").read_text(encoding="utf-8"))[g]
        p, teams = PARAMS[g], D.teams(g, season)
        prev = prev_final(g, season, p)
        base = conf_pull(M.carry_prior(prev, p.carry), teams)
        live = season >= D.season_of(date.today())
        feats = RET2.features(g, season, prev, teams, live=live, fresh=RC.team_values(g, season))
        out = {t: RETURNING_SCALE * (RET2.predict(f, coef) - base.get(t, 0.0)) for t, f in feats.items()}
        if out:
            path.write_text(json.dumps(out), encoding="utf-8")
    except Exception:
        traceback.print_exc()
    _ret_shift[key] = out
    return out


def blended_ratings(g, season, games, margin_r, margin_hca):
    """65% efficiency + 35% margin, as one points-per-game rating per team."""
    E.update_box(g, season, games)
    eprior = conf_pull(E.carry_prior(prev_eff_final(g, season), EPARAMS.carry), D.teams(g, season), idx=(0, 1))
    k = RETURNING_TEMPO / 100.0
    for t, d in returning_shift(g, season).items():
        if t in eprior:
            o, de, tp = eprior[t]
            eprior[t] = (o + d / k / 2, de + d / k / 2, tp)
    ep = E.EParams(ridge=EPARAMS.ridge, carry=EPARAMS.carry, cap=EPARAMS.cap, hca0=HOME_EDGE[g][1],
                   iters=EPARAMS.iters, tempo_ridge=EPARAMS.tempo_ridge, hca_w=HCA_W)
    er, avg, tempo, eh = E.fit(E.rows_for(games, E.load_box(g, season)), eprior, ep)
    k = tempo / 100.0
    out = {}
    for t, mr in margin_r.items():
        if t == M.NON_D1 or t not in er:
            out[t] = mr
        else:
            out[t] = EFF_WEIGHT * (er[t][0] + er[t][1]) * k + (1 - EFF_WEIGHT) * mr
    f = RATING_SPREAD[g]
    if f != 1.0:
        out = {t: v * f for t, v in out.items()}
    return out, f * (EFF_WEIGHT * eh * k + (1 - EFF_WEIGHT) * margin_hca), {"avg": avg, "tempo": tempo, "eff": er, "hca": eh}


def get_polls(g):
    """AP poll, refreshed every half hour (kept if ESPN hiccups)."""
    old = _polls.get(g)
    if old and time.time() - old[2] < POLL_POLL:
        return old[0], old[1]
    try:
        ranks, label = D.polls(g)
        _polls[g] = (ranks, label, time.time())
        return ranks, label
    except Exception:
        return (old[0], old[1]) if old else ({}, "")


DAY_START_HOUR = 4    # the hoops day turns over at 4 AM Eastern, after late West Coast games


def game_day():
    """Today's date for games and swings: before 4 AM it is still yesterday."""
    return (datetime.now() - timedelta(hours=DAY_START_HOUR)).date()


def local_day(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone().date()

# ---------- tip-off snapshots ----------

def kickoff_file(g):
    return D.DATA / f"tipoff_{g}.json"


def game_reach(x, teams):
    """Teams a game can really move: the two teams, plus their conference
    mates in a conference game (elsewhere the effect is below sim noise)."""
    hid, aid = M.side_ids(x)
    reach = {hid, aid}
    if x.get("conf") and hid in teams:
        c = teams[hid]["conf"]
        reach |= {t for t, info in teams.items() if info["conf"] == c}
    return reach


def record_tipoffs(g, games, make_before, previous=None, teams=None):
    """Freeze each game's field chances as they stood just before tip-off:
    when a game is first seen live or final, store the chances from the
    previous model run (taken while it was still upcoming), plus that run's
    chances for each result of this game (so a final can show this game's
    own effect, apart from every other result that day)."""
    store = load_json(kickoff_file(g), {})
    changed = False
    raw_before = (previous or {}).get("swing_raw") or {}
    if make_before:
        for x in games:
            if x["st"] in ("in", "post") and x["id"] not in store and local_day(x["date"]) == game_day():
                snap = {"day": game_day().isoformat(), "make": make_before, "ver": MODEL_VERSION}
                sw = raw_before.get(x["id"])
                if sw and teams:
                    reach = game_reach(x, teams)
                    snap["swing"] = {t: [sw["if_home"].get(t, 0.0) * 100.0, sw["if_away"].get(t, 0.0) * 100.0] for t in reach}
                    snap["n"] = [sw["n_home"], sw["n_away"]]
                    t4 = (previous or {}).get("top4") or {}
                    snap["top4"] = {t: [t4.get(t, 0.0), sw["top4_if_home"].get(t, 0.0) * 100.0, sw["top4_if_away"].get(t, 0.0) * 100.0] for t in reach}
                store[x["id"]] = snap
                changed = True
    keep = (game_day() - timedelta(days=2)).isoformat()
    for k in [k for k, v in store.items() if v.get("day", "") < keep]:
        del store[k]
        changed = True
    if changed:
        kickoff_file(g).write_text(json.dumps(store), encoding="utf-8")
    return store

# ---------- the model run ----------

def resume(games, ratings, hca, sigma, proj, power):
    """Two of the committee's resume metrics, from our own ratings (Division I
    games only, as on the NCAA team sheets):
      WAB (wins above bubble): sum over games of (won - chance a bubble team
        would have won that game, same opponent and site). Bubble = average
        rating of the mock bracket's last four in and first four out.
      SOR (strength of record): chance a typical top-25 team (the 25th-best
        rating) would have at least this many wins against this schedule;
        lower is better; ranked 1 = hardest record to match."""
    at = proj.get("at_large") or []
    edge = at[-4:] + (proj.get("out") or [])[:4]
    bubble = sum(ratings.get(t, 0.0) for t in edge) / len(edge) if edge else 0.0
    top25 = ratings.get(power[24], 0.0) if len(power) > 24 else 0.0
    wab, probs, wins = {}, {}, {}
    for x in games:
        if x["st"] != "post" or not (x.get("hd1", True) and x.get("ad1", True)):
            continue
        for t, o, loc, won in ((x["h"], x["a"], 0 if x["neutral"] else 1, x["hs"] > x["as"]),
                               (x["a"], x["h"], 0 if x["neutral"] else -1, x["as"] > x["hs"])):
            ro = ratings.get(o, 0.0)
            wab[t] = wab.get(t, 0.0) + (1.0 if won else 0.0) - M.phi((bubble - ro + loc * hca) / sigma)
            probs.setdefault(t, []).append(M.phi((top25 - ro + loc * hca) / sigma))
            wins[t] = wins.get(t, 0) + (1 if won else 0)
    sor = {}
    for t, ps in probs.items():
        dist = [1.0]                                  # chance of k wins so far
        for p in ps:
            nxt = [0.0] * (len(dist) + 1)
            for k, q in enumerate(dist):
                nxt[k] += q * (1 - p)
                nxt[k + 1] += q * p
            dist = nxt
        sor[t] = sum(dist[wins[t]:])
    order = sorted(sor, key=lambda t: (sor[t], -wab.get(t, 0.0)))
    return {"wab": wab, "sor": sor, "sor_rank": {t: i + 1 for i, t in enumerate(order)},
            "wab_rank": {t: i + 1 for i, t in enumerate(sorted(wab, key=lambda t: -wab[t]))},
            "bubble": bubble, "top25": top25}


def games_as_of(games, day):
    """The schedule as it stood at the end of `day`: later results set back to upcoming."""
    out = []
    for x in games:
        if x["st"] in ("in", "post") and local_day(x["date"]) > day:
            x = {k: v for k, v in x.items() if k not in ("hs", "as", "ot")}
            x["st"] = "pre"
        out.append(x)
    return out


def baseline(g, season, games, teams, fp, priors, field, kind="base"):
    """The mock bracket as it stood before yesterday's games (kind "base") or
    before the season's first games (kind "season"), by the current model:
    ({team: seed line}, that day) for the movement arrows. Built once (a day,
    and again after a model change), then reused."""
    if kind == "season":
        first = min((local_day(x["date"]) for x in games if D.is_regular(x)), default=date.today())
        yday = first.isoformat()
        as_of = first - timedelta(days=1)
    else:
        yday = (game_day() - timedelta(days=1)).isoformat()
        as_of = game_day() - timedelta(days=2)
    got = B.load_base(g, yday, BASE_VERSION, kind)
    lines, make = got if got else (None, {})
    if lines is None:
        try:
            then = games_as_of(games, as_of)
            mr, mh = M.fit(then, priors, fp, start=None)
            ratings, hca, _ = blended_ratings(g, season, then, mr, mh)
            sim = S.simulate(then, teams, ratings, hca, SIGMA[g], sims=SIMS, prior_sd=PRIOR_SD[g], watch=[], g=g, field=field,
                             seed=SIM_SEED, net_rank=sim_net(g, season, teams, then, _["eff"]), field_weights=field_weights(g))
            lines = B.project(teams, sim["teams"], field, g, meets=B.meetings(games))["line_of"]
            make = {t: round(s["make"] * 100.0, 2) for t, s in sim["teams"].items()}
            B.save_base(g, yday, BASE_VERSION, lines, make, kind)
        except Exception:
            traceback.print_exc()
            return {}, None, {}
    return lines, yday, make


def swing_rows(if_home, if_away, now, n_home, n_away, reach):
    """(team, change, now, if home wins, if away wins, solid) for each team in
    `reach` whose chance moves at least MIN_SWING between the two results."""
    rows = []
    for t in (set(if_home) | set(if_away)) & reach:
        ih, ia = 100.0 * if_home.get(t, 0.0), 100.0 * if_away.get(t, 0.0)
        d = ih - ia
        if abs(d) >= MIN_SWING:
            # sampling noise of the difference; under two of those it may be luck
            a1, a2 = ih / 100.0, ia / 100.0
            se = 100.0 * ((a1 * (1 - a1) / n_home + a2 * (1 - a2) / n_away) ** 0.5)
            rows.append((t, d, now.get(t, 0.0), ih, ia, abs(d) >= 2.0 * max(se, 0.25)))
    return rows


def build_view(g, season, games, previous=None):
    games = sorted(games, key=D.game_order)    # list order must not change ratings or draws
    p = PARAMS[g]
    teams = D.teams(g, season)
    ap, ap_label = get_polls(g)
    priors = conf_pull(M.carry_prior(prev_final(g, season, p), p.carry), teams)
    for t, d in returning_shift(g, season).items():
        priors[t] = priors.get(t, 0.0) + d
    fp = M.Params(cap=p.cap, ridge=p.ridge, carry=p.carry, sigma=p.sigma, hca0=HOME_EDGE[g][0], iters=p.iters, hca_w=HCA_W)
    margin_r, margin_hca = M.fit(games, priors, fp, start=None)
    ratings, hca, effinfo = blended_ratings(g, season, games, margin_r, margin_hca)
    sigma = SIGMA[g]
    today = game_day()
    todays = [x for x in games if local_day(x["date"]) == today]
    watch = [x["id"] for x in todays if x["st"] in ("pre", "in") and D.is_regular(x)]
    field = S.field_size(season)
    sim = S.simulate(games, teams, ratings, hca, sigma, sims=SIMS, prior_sd=PRIOR_SD[g], watch=watch, g=g, field=field,
                     seed=SIM_SEED, net_rank=sim_net(g, season, teams, games, effinfo["eff"]), field_weights=field_weights(g))
    st = sim["teams"]
    proj = B.project(teams, st, field, g, meets=B.meetings(games))
    B.record(g, proj, ver=MODEL_VERSION)
    prev_lines, prev_day, prev_make = baseline(g, season, games, teams, fp, priors, field)
    season_lines, season_day, season_make = baseline(g, season, games, teams, fp, priors, field, kind="season")
    make = {t: s["make"] * 100.0 for t, s in st.items()}
    top4 = {t: s["top4"] * 100.0 for t, s in st.items()}
    make_before = (previous or {}).get("make")
    tipoff = record_tipoffs(g, games, make_before, previous, teams)
    gp = S.team_games_played(games)
    # strength of schedule so far: average rating of opponents played (non-D1 counts as its pooled rating)
    opp = {}
    for x in games:
        if x["st"] != "post":
            continue
        hid, aid = M.side_ids(x)
        opp.setdefault(hid, []).append(ratings.get(aid, 0.0))
        opp.setdefault(aid, []).append(ratings.get(hid, 0.0))
    sos = {t: sum(v) / len(v) for t, v in opp.items() if v}
    power = sorted(teams, key=lambda t: -ratings.get(t, 0.0))
    res = resume(games, ratings, hca, sigma, proj, power)
    # NET: the NCAA's once it is out for this season, our stand-in until then
    off = N.official(g, season, teams, games, log=print)
    if off:
        net_rank, net_through = off
    else:
        net_rank, net_through = N.stand_in(teams, effinfo["eff"], res["wab"]), None
    quads = N.quad_records(games, net_rank, g)
    model_order = sorted(teams, key=lambda t: (st[t]["avg_pos"], -ratings.get(t, 0.0)))
    swings = []
    for x in todays:
        if x["id"] not in sim["swing"]:
            continue
        sw = sim["swing"][x["id"]]
        hid, aid = M.side_ids(x)
        ph = M.win_prob(ratings, hca, hid, aid, x["neutral"], sigma)
        n_home, n_away = max(1, sw["n_home"]), max(1, sw["n_away"])
        # Only teams the game can really move: the two teams, plus their
        # conference mates in a conference game (the standings race). Its
        # effect on everyone else (bubble competition) is far smaller than
        # the simulations' sampling noise, which across ~150 teams with a
        # chance would otherwise show up as fake swings.
        reach = game_reach(x, teams)
        deltas = swing_rows(sw["if_home"], sw["if_away"], make, n_home, n_away, reach)
        top4_deltas = swing_rows(sw["top4_if_home"], sw["top4_if_away"], top4, n_home, n_away, reach)
        rare = min(ph, 1.0 - ph) < RARE_UPSET
        if rare:
            deltas, top4_deltas = [], []
        solid = lambda rows: sum(abs(d[1]) for d in rows if d[5])
        leverage = (solid(deltas) + TOP4_WEIGHT * solid(top4_deltas)) * 4.0 * ph * (1.0 - ph)
        order = lambda rows: sorted(rows, key=lambda d: (not d[5], -abs(d[1])))
        swings.append({"game": x, "p_home": ph * 100.0, "deltas": order(deltas), "top4_deltas": order(top4_deltas),
                       "leverage": leverage, "rare": rare})
    # For My Team: each of today's games' raw swings (every team), and every
    # team's next game after today.
    swing_raw = {x["id"]: sim["swing"][x["id"]] for x in todays if x["id"] in sim["swing"]}
    next_game = {}
    for x in games:
        if x["st"] == "pre" and local_day(x["date"]) > today:
            for t in M.side_ids(x):
                next_game.setdefault(t, x)
    return {"g": g, "season": season, "teams": teams, "ratings": ratings, "hca": hca, "effinfo": effinfo, "sim": st, "n": sim["n"],
            "swing_raw": swing_raw, "next_game": next_game, "top4": top4,
            "make": make, "gp": gp, "sos": sos, "power": power, "today": todays, "sigma": sigma,
            "swings": swings, "tipoff": tipoff, "ap": ap, "ap_label": ap_label,
            "model_rank": {t: i + 1 for i, t in enumerate(model_order)},
            "field": field, "bracket": proj, "prev_lines": prev_lines, "prev_day": prev_day,
            "season_lines": season_lines, "season_day": season_day,
            "prev_make": prev_make, "season_make": season_make,
            "ct_rounds": sim.get("ct_rounds", {}), "resume": res,
            "net": net_rank, "net_through": net_through, "quads": quads,
            "n_final": sum(1 for x in games if x["st"] == "post")}


def fingerprint(games):
    return tuple((x["id"], x["st"], x.get("hs"), x.get("as")) for x in games if x["st"] in ("post", "off"))


def schedule_fingerprint(games):
    # games still to play; a new, moved or cancelled game changes every sim
    return tuple(sorted((x["id"], x["date"], x["h"], x["a"], x.get("hd1"), x.get("ad1"), x.get("neutral"),
                         x.get("conf"), x.get("stype"), x.get("note")) for x in games if x["st"] == "pre"))


def live_fingerprint(games):
    return tuple((x["id"], x.get("hs"), x.get("as"), x.get("period"), x.get("clock")) for x in games if x["st"] == "in")


class Remote:
    """The latest views GitHub published, and whether GitHub is keeping up."""
    def __init__(self):
        self.shas, self.views, self.alive_at, self.asked = {}, {}, None, 0.0

    def refresh(self):
        if time.time() - self.asked > 5 * 60:
            # the last run that finished cleanly, built or skipped (GitHub's API allows 60 calls an hour)
            self.asked = time.time()
            ran = VC.last_good_run()
            if ran:
                self.alive_at = ran
        h = VC.heads()
        if h.get("feed") and h["feed"] != self.shas.get("feed"):
            status = json.loads(VC.at(h["feed"], "status.json"))
            for g, info in (status.get("views") or {}).items():
                if (self.views.get(g) or (None, None))[1] != info["built"]:
                    self.views[g] = (VC.loads(VC.at(h["feed"], f"view_{g}.json.gz")), info["built"])
            for g in status.get("picks") or []:
                self.take_picks(g, json.loads(VC.at(h["feed"], f"picks_{g}.json")))
            self.shas["feed"] = h["feed"]

    @staticmethod
    def take_picks(g, theirs):
        """GitHub keeps the Track Record log; games only this PC logged (while
        covering for GitHub) are kept too."""
        path = ROOT / "data" / f"picks_{g}.json"
        mine = load_json(path, {})
        merged = dict(theirs)
        for k, e in mine.items():
            if k not in merged:
                merged[k] = e
            elif "hs" in e and "hs" not in merged[k]:
                merged[k] = dict(merged[k], hs=e["hs"], **{"as": e["as"]})
        if merged != mine:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(merged), encoding="utf-8")

    def alive(self):
        if self.alive_at is None:
            return False
        return (datetime.now(timezone.utc) - self.alive_at).total_seconds() < REMOTE_STALE


remote = Remote()


def poll_loop():
    last_full, games, prints, built, lprints, built_day, built_net, sprints = {}, {}, {}, {}, {}, {}, {}, {}
    shown = {}
    while True:
        season = D.season_of(date.today())
        err = None
        if REMOTE:
            try:
                remote.refresh()
            except Exception as e:
                print("github check failed:", e, flush=True)
        for g in ("m", "w"):
            try:
                if g not in games or time.time() - last_full.get(g, 0) > FULL_POLL:
                    games[g] = D.season_games(g, season, pause=0.2)
                    last_full[g] = time.time()
                else:
                    # refresh just today (and yesterday, for late finishes)
                    fresh = {}
                    for d in (game_day() - timedelta(days=1), game_day()):
                        for x in D.day(g, d):
                            fresh[x["id"]] = x
                    games[g] = [fresh.get(x["id"], x) for x in games[g]]
                    known = {x["id"] for x in games[g]}
                    games[g] += [x for x in fresh.values() if x["id"] not in known]
                    games[g].sort(key=lambda x: x["date"])
                fp = fingerprint(games[g])
                lfp = live_fingerprint(games[g])
                sfp = schedule_fingerprint(games[g])
                v = state.snapshot(g)[0]
                started = v is not None and any(x["st"] != "pre" and x["id"] not in v["tipoff"]
                                                 for x in games[g] if local_day(x["date"]) == game_day())
                since = time.time() - built.get(g, 0)
                live_due = bool(lfp) and lfp != lprints.get(g) and since > LIVE_REBUILD
                # a new day needs its own games to watch, even with no new finals
                new_day = built_day.get(g) != game_day()
                # a new NET (posted each morning) changes quadrants even with no new finals
                net_th = N.through(g, season)
                new_net = g in built_net and net_th != built_net[g]
                rv = remote.views.get(g) if REMOTE and remote.alive() else None
                if rv is not None:
                    # GitHub's simulations: show each new build; between builds, live scores only
                    if shown.get(g) != rv[1]:
                        shown[g] = rv[1]
                        v = rv[0]
                        when = datetime.fromisoformat(rv[1]).astimezone().replace(tzinfo=None)
                        state.store(g, v, when=when, source="GitHub")
                    built[g] = time.time()
                    built_day[g], built_net[g] = game_day(), net_th
                    prints[g], lprints[g], sprints[g] = fp, lfp, sfp
                # GitHub just went quiet: re-simulate here now rather than keep its old numbers
                fallback = REMOTE and rv is None and g in shown
                if rv is None and (fallback or v is None or new_day or new_net or ((fp != prints.get(g) or sfp != sprints.get(g) or started) and since > MIN_REBUILD) or live_due or since > SAFE_REBUILD):
                    built[g] = time.time()
                    built_day[g] = game_day()
                    built_net[g] = net_th
                    v = build_view(g, season, games[g], previous=v)
                    prints[g], lprints[g], sprints[g] = fp, lfp, sfp
                    shown.pop(g, None)
                    state.store(g, v, source="this PC (GitHub delayed)" if REMOTE else "this PC")
                else:
                    # live scores only: keep the model, swap in today's games
                    today = game_day()
                    fresh = {x["id"]: x for x in games[g] if local_day(x["date"]) == today}
                    swings = [dict(s, game=fresh.get(s["game"]["id"], s["game"])) for s in v["swings"]]
                    v = dict(v, today=list(fresh.values()), swings=swings)
                    with state.lock:
                        state.view[g] = v
                if rv is None:
                    # GitHub logs the picks while it is running the sims
                    log_picks(pick_rows(v, games[g]), ROOT / "data" / f"picks_{g}.json")
            except Exception as e:
                traceback.print_exc()
                err = f"{D.GENDER_NAME[g]}: {e}"
        state.mark(err)
        time.sleep(LIVE_POLL)

# ---------- rendering helpers ----------

def esc(s):
    return escape(str(s))


def hexcol(c, fallback="555555"):
    c = (c or fallback).lstrip("#")
    return "#" + (c if len(c) == 6 else fallback)


def tinfo(v, t):
    return v["teams"].get(t) or {}


def team_name(v, t, fallback=""):
    return tinfo(v, t).get("short") or fallback or "Non-D1"


def abbr(v, t, fallback=""):
    return tinfo(v, t).get("abbr") or fallback or team_name(v, t)


def logo(t, size=20):
    if not t or t == M.NON_D1:
        return '<span class="logo"></span>'
    return f'<img class="logo" src="{LOGO.format(id=esc(t))}" width="{size}" height="{size}" alt="" loading="lazy">'


def pct(x, digits=0, sure=False):
    """x in percent. 100% only when `sure` (actually clinched): a team that made
    it in every simulated season still shows >99%, since it can still miss."""
    if x is None:
        return "&ndash;"
    if 99.5 <= x < 100 or (x >= 100 and not sure):
        return "&gt;99%"
    if 0 < x < 0.5:
        return "&lt;1%"
    if x == 0:
        return '<span class="zero">&ndash;</span>'
    # halves round up, as the GDN apps do (Python's format rounds them to even)
    q = 10 ** digits
    return f"{math.floor(round(x * q, 6) + 0.5) / q:.{digits}f}%"


def clinched(s):
    """A team whose automatic bid is won (its conference tournament is over)."""
    return s.get("auto", 0.0) >= 1.0


def heat(x):
    """x in percent: clear at 0, deep green at 100."""
    if not x:
        return ""
    a = min(1.0, x / 100.0) * 0.85 + 0.08
    return f'style="background:rgba(22,163,74,{a:.2f});color:{"#fff" if x > 55 else "inherit"}"'


def poll_rank(v, t):
    r = v["ap"].get(t)
    return f'<span class="prk" title="AP #{r}">{r}</span>' if r else ""


def model_rank(v, t):
    r = v["model_rank"].get(t)
    return (f' &middot; <span class="mrk" title="Our model: overall seed order of the projected field">model #{r}</span>'
            if r and r <= 25 else "")


def rec(v, t):
    s = v["sim"].get(t)
    return f'{s["now_w"]}-{s["now_l"]}' if s else ""


def full_rec(v, t):
    s = v["sim"].get(t)
    if not s:
        return ""
    return f'{s["now_w"]}-{s["now_l"]}, {s["now_cw"]}-{s["now_cl"]}'


def team_cell(v, t, fallback, logo_first=True, tag=False):
    name = (f'<span class="tn"><span class="tline">{poll_rank(v, t)}{esc(team_name(v, t, fallback))}{seed_tag(v, t) if tag else ""}</span>'
            f'<small class="trec">{full_rec(v, t)}{model_rank(v, t)}</small></span>')
    return f"{logo(t)}{name}" if logo_first else f"{name}{logo(t)}"


def conf_logo(v, x):
    """Conference logo on a light badge for a conference game, else ''."""
    if not x.get("conf"):
        return ""
    c = tinfo(v, x["h"]).get("conf")
    if not c:
        return ""
    name = esc(tinfo(v, x["h"]).get("conf_name", ""))
    src = CONF_LOGO.format(slug=CONF_SLUG.get(str(c), c))
    return f'<img class="cbadge" src="{src}" title="{name} game" alt="" onerror="this.remove()">'


def mid_cell(v, x, score):
    """Middle of the team row: the conference badge (conference games) above the score."""
    badge = conf_logo(v, x)
    return f'<span class="score{" has-badge" if badge else ""}">{badge}{f"<b>{score}</b>" if score else ""}</span>'


def period_label(g, n):
    regs = D.REG_PERIODS[g]
    if n <= regs:
        return ("H" if regs == 2 else "Q") + str(n)
    return "OT" if n == regs + 1 else f"{n - regs}OT"


def fmt_time(x):
    try:
        d = datetime.fromisoformat(x["date"].replace("Z", "+00:00")).astimezone()
        return d.strftime("%I:%M %p").lstrip("0")
    except Exception:
        return ""


def status_html(v, x):
    if x["st"] == "in":
        return f'<span class="live"><span class="blip"></span>{esc(x.get("clock", ""))} {period_label(v["g"], x.get("period", 0))}</span>'
    if x["st"] == "post":
        ot = x.get("ot", 0)
        return "Final" + (f"/{ot}OT" if ot > 1 else ("/OT" if ot else ""))
    if x["st"] == "off":
        return "Postponed"
    return esc(fmt_time(x))


def line_text(v, x):
    sp = x.get("spread")
    if sp is None:
        return ""
    sp = float(sp)
    if not sp:
        return "PK"
    fav = x["h"] if sp < 0 else x["a"]
    fb = x["hn"] if sp < 0 else x["an"]
    return f'{esc(abbr(v, fav, fb))} -{abs(sp):g}'


def tags_html(x):
    tags = []
    if x["neutral"]:
        tags.append("Neutral")
    if x["note"]:
        tags.append(esc(x["note"]))
    return "".join(f'<span class="dtag" title="{t}">{t}</span>' for t in tags)

# ---------- importance ----------

# Top-4 seed swings count fully in importance: they are far smaller than
# field swings and are the only stake when two safely-in teams meet.
TOP4_WEIGHT = 1.0
IMPORTANCE_TIERS = [(80, "Platinum", "t-plat"), (55, "Gold", "t-gold"), (30, "Silver", "t-silv"), (1, "Bronze", "t-brnz")]
IMPORTANCE_LEGEND = " ".join(f'<span class="imp {c}">{n} {lo}+</span>' for lo, n, c in IMPORTANCE_TIERS)


def importance(leverage):
    """1-100 on CFP '26's fixed scale: 30 points of expected swing scores
    about 53, 60 about 78."""
    return max(1, min(100, round(100 * (1 - math.exp(-leverage / 40.0)))))


def importance_badge(leverage, rank):
    score = importance(leverage)
    name, cls = next((n, c) for lo, n, c in IMPORTANCE_TIERS if score >= lo)
    return f'<span class="imp {cls}" title="{name} &middot; importance {score}/100 &middot; #{rank} today">{score}</span>'

def net_tag(v):
    """Small tag next to a page title: which games the NET in use counts; mouse-over = when it was posted."""
    th = v.get("net_through")
    if th:
        at = N.posted(v["g"], th)
        when = f"Picked up from ncaa.com {at:%a} {at:%b} {at.day}, {at:%I:%M %p}".replace(" 0", " ") if at else "From ncaa.com"
        return (f' <span class="nettag" title="NCAA NET counting games through {th:%a}, {th:%b} {th.day}. {when}. '
                f'The NCAA posts a new NET each morning; checked every 30 minutes.">NCAA NET &middot; games thru {th:%b} {th.day}</span>')
    return ' <span class="nettag stand" title="The NCAA has not published this season&rsquo;s NET yet">NET* = our stand-in</span>'


# ---------- pages ----------

def render_odds(v, show="field"):
    st = v["sim"]
    order = sorted(v["teams"], key=lambda t: (-st[t]["make"], st[t]["avg_pos"]))
    if show != "all":
        order = [t for t in order if st[t]["make"] >= 0.005]
    net = v.get("net", {})
    star = "" if v.get("net_through") else "*"
    rows = []
    for i, t in enumerate(order):
        s, info = st[t], tinfo(v, t)
        sep = '<tr class="sep"><td colspan="17">Outside the projected field</td></tr>' if i == v["field"] else ""
        rows.append(f"""{sep}<tr class="{'in-field' if i < v['field'] else ''}"><td class="rk">{i + 1}</td>
<td class="team">{logo(t)}{poll_rank(v, t)}<span class="nm">{esc(info.get('short', ''))}</span></td>
<td class="l cf">{esc(info.get('conf_abbr', ''))}</td><td>{s['now_w']}-{s['now_l']}</td><td class="num">{v['ratings'].get(t, 0):+.1f}</td><td class="netc">{net.get(t, '&ndash;')}</td>
<td>{s['w']:.1f}-{s['l']:.1f}</td><td>{s['cw']:.1f}-{s['cl']:.1f}</td>
<td {heat(s['make'] * 100)}><b>{pct(s['make'] * 100, sure=clinched(s))}</b></td><td class="chg">{make_move(v, t, "prev_make")}</td><td class="chg">{make_move(v, t, "season_make")}</td><td>{pct(s['auto'] * 100, sure=clinched(s))}</td><td>{pct(s['opening'] * 100)}</td>
<td>{'&ndash;' if s['avg_seed'] is None else f"{s['avg_seed']:.1f}"}</td>
<td {heat(s['top4'] * 100)}>{pct(s['top4'] * 100)}</td><td {heat(s['one'] * 100)}>{pct(s['one'] * 100)}</td>
<td class="cf">{v['model_rank'].get(t, '')}</td></tr>""")
    toggle = '<div class="seg">' + "".join(
        f'<a href="/?g={v["g"]}&show={k}" class="{"on" if show == k else ""}">{lab}</a>' for k, lab in (("field", "With a chance"), ("all", "All teams"))) + "</div>"
    return f"""<div class="title-row"><h2>NCAA tournament odds{net_tag(v)}</h2>{toggle}</div>
<p class="note">In each of {v['n']:,} simulated seasons every conference plays its tournament in its 2027 format (see Conference Races); the champion takes the automatic bid, and the best other teams take the {v['field'] - 32} at-large spots, ranked by a r&eacute;sum&eacute; score fitted to the committee&rsquo;s real 2022&ndash;26 picks: wins and losses by opponent quality (the NET quadrants), strength of schedule, winning percentage and team strength, all from that simulated season including its conference tournaments. {"The field is 76 teams from 2027: the 12 lowest at-large teams and the 12 lowest automatic qualifiers play in the new 12-game Opening Round (Opening Rd column). " if v['field'] > 68 else ""}{'Quadrants use the NCAA NET.' if v.get('net_through') else 'Until the NCAA releases its NET (usually the first week of December) our own stand-in sets the quadrants.'} Shaded = the {v['field']} most likely; numbers before names are the {esc(v['ap_label'] or 'AP')} AP poll; Model = overall seed order of the projected field.</p>
<div class="odds-wrap"><div class="odds-main"><table class="odds"><thead><tr><th>#</th><th class="l">Team</th><th class="l">Conf</th><th>Rec</th><th>Rating</th><th title="{'NCAA NET rank' if not star else 'Our stand-in NET until the NCAA publishes its first NET'}">NET{star}</th><th>Proj</th><th>Proj conf</th>
<th>Make field</th><th title="Change in the chance of making the field since the start of yesterday (percentage points)">Day</th><th title="Change since the season began (percentage points)">Szn</th><th title="Wins the conference tournament (automatic bid)">Auto bid</th><th title="Plays in the Opening Round">Opening Rd</th><th title="Average seed when in the field">Avg seed</th><th>Top 4 seed</th><th>1 seed</th><th>Model</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div>{top16_panel(v)}</div>"""


def top16_panel(v):
    """At a glance: the mock bracket's 1-4 seeds in each region."""
    b = v.get("bracket") or {}
    if not b.get("regions"):
        return ""
    sites = (b.get("notes") or {}).get("sites") or {"label": {}}
    boxes = []
    for r in B.REGIONS:
        slots = b["regions"][r]
        items = "".join(
            f'<div class="t16">{"<span class=sd>" + str(s) + "</span>"}{logo(slots[s][0], 16)}'
            f'<span class="nm">{esc(team_name(v, slots[s][0]))}</span>{day_tag(v, slots[s][0])}</div>'
            for s in (1, 2, 3, 4) if s in slots and len(slots[s]) == 1)
        boxes.append(f'<div class="t16r"><h4>{esc(sites["label"].get(r, r))}</h4>{items}</div>')
    return (f'<aside class="top16"><h3>Top 16 seeds &middot; mock bracket</h3><div class="t16g">{"".join(boxes)}</div>'
            f'<p class="note">Seeds 1&ndash;4 by region; arrows = seed-line move since the start of yesterday.</p></aside>')


def make_move(v, t, key):
    """Change in the chance of making the field (percentage points) vs a baseline:
    colored arrow for the day, gray for the season."""
    base = v.get(key) or {}
    if not base:
        return ""
    d = v["make"].get(t, 0.0) - base.get(t, 0.0)
    if abs(d) < 0.5:
        return '<span class="zero">&ndash;</span>'
    arrow, n = ("&#9650;", d) if d > 0 else ("&#9660;", -d)
    if key == "season_make":
        return f'<span class="szn">{arrow}{n:.0f}</span>'
    return f'<span class="mv {"up" if d > 0 else "down"}">{arrow}{n:.0f}</span>'


def move_tag(v, t):
    """Daily arrow plus a small gray season tag."""
    return f'<span class="td">{day_tag(v, t)}</span>{season_tag(v, t)}'


def season_tag(v, t):
    """Small gray tag: seed-line move since the season began (bracket before the first games)."""
    if not v.get("season_day"):
        return ""
    now = v["bracket"]["line_of"].get(t)
    was = (v.get("season_lines") or {}).get(t)
    if now is None:
        return ""
    if was is None:
        txt, tip = '<span class="mv new">N</span>', "Not in the field before the season began"
    elif was > now:
        txt, tip = f"&#9650;{was - now}", f"Up from a {was} seed when the season began"
    elif was < now:
        txt, tip = f"&#9660;{now - was}", f"Down from a {was} seed when the season began"
    else:
        txt, tip = "&ndash;", f"Same {now} seed as when the season began"
    return f'<span class="szn" title="{tip}">szn {txt}</span>'


REGION_ABBR = {"East": "E", "South": "S", "Midwest": "MW", "West": "W"}


def seed_code(v, t):
    """(seed, short tag) for a team in the mock bracket, e.g. (7, "7S"), (11, "11-R1 OR"); None if out."""
    b = v.get("bracket") or {}
    s, r = b.get("line_of", {}).get(t), b.get("region_of", {}).get(t)
    if s is None or r is None:
        return None
    if v["g"] == "w":
        lab = ((b.get("notes") or {}).get("sites") or {}).get("label", {}).get(r, "")
        num = lab.strip()[-1:] if lab.strip()[-1:].isdigit() else ""
        reg = f"-R{num}" if num else REGION_ABBR.get(r, r[:1])
    else:
        reg = REGION_ABBR.get(r, r[:1])
    opening = any(t in (a, c) for a, c, _ in b.get("opening", []))
    return s, f"{s}{reg}{' OR' if opening else ''}"


def seed_tag(v, t):
    """Small gray (seed+region) tag after a team name; the page script tints it when the seed moved."""
    c = seed_code(v, t)
    return f' <span class="sdt" data-tid="{t}" data-seed="{c[0]}">({c[1]})</span>' if c else ""


def day_tag(v, t):
    """Arrow for a seed-line move since the day before, or NEW."""
    if not v.get("prev_day"):
        return ""
    now = v["bracket"]["line_of"].get(t)
    was = (v.get("prev_lines") or {}).get(t)
    if now is None:
        return ""
    if was is None:
        return '<span class="mv new" title="New to the field">N</span>'
    if was > now:
        return f'<span class="mv up" title="Up from a {was} seed">&#9650;{was - now}</span>'
    if was < now:
        return f'<span class="mv down" title="Down from a {was} seed">&#9660;{now - was}</span>'
    return ""


def bteam(v, t, seed=None):
    aq = v["bracket"]["auto"].get(t)
    if aq:
        tag = f'<span class="aq aq-auto" title="Automatic bid ({esc(aq)})">{esc(aq)}</span>'
    else:
        cf = tinfo(v, t).get("conf_abbr", "")
        tag = f'<span class="aq aq-at" title="At-large ({esc(cf)})">{esc(cf)}</span>' if cf else ""
    sd = f'<span class="sd">{seed}</span>' if seed is not None else ""
    return (f'<div class="bt">{sd}{logo(t, 18)}<span class="nm">{poll_rank(v, t)}{esc(team_name(v, t))}</span>'
            f'<span class="rec">{rec(v, t)}</span><span class="tg"><span class="tq">{tag}</span>{move_tag(v, t)}</span></div>')


def bunit(v, u, seed):
    if len(u) == 1:
        return bteam(v, u[0], seed)
    a, b = u
    return (f'<div class="bt orpair"><span class="sd">{seed}<span class="ortag" title="Opening Round game">OR</span></span>'
            f'<div class="orteams">{bteam(v, a)}{bteam(v, b)}</div></div>')


def site_text(v, pod):
    """A pod's or game's site: a city, or "at <host team>" (women's campus sites)."""
    if not pod:
        return ""
    if pod.get("host"):
        return "at " + esc(team_name(v, pod["host"]))
    return esc(pod.get("site", ""))


def rules_note(v):
    """What the bracketing rules changed from the plain S-curve snake."""
    n = v["bracket"].get("notes") or {}
    ml, mr, un = n.get("moved_line", {}), n.get("moved_region", {}), n.get("unresolved", [])
    rule = ("Bracketing rules: conference mates never meet in the first round, not before the Sweet 16 if they "
            "meet twice this season, not before the regional final if three times (only the first-round rule for "
            "a league with 9+ teams in)")
    rule += ("; a conference's first four teams on the top four lines go to different regions; the No. 5 overall "
             "seed avoids the No. 1 overall seed's region; teams may move one seed line."
             if v["g"] == "m" else "; the top 16 are placed strictly by true seed (2027 rule), others may move one seed line.")
    lm = ", ".join(f"{esc(team_name(v, t))} ({a}&rarr;{b})" for t, (a, b) in sorted(ml.items(), key=lambda kv: kv[1]))
    out = f"{rule} This bracket: {len(mr)} team{'s' if len(mr) != 1 else ''} placed off the plain S-curve snake (rules or geography)"
    out += f", {len(ml)} moved a seed line ({lm})" if ml else ", none moved a seed line"
    if un:
        out += f"; {len(un)} placement{'s' if len(un) != 1 else ''} could not meet every rule"
    geo = (" Sites: the 1-seeds pick their regional in true-seed order, closest first; 2-4 seeds go to the closest "
           "region the rules allow; the top 16 pick first/second-round sites the same way (two pods per site, never "
           "a team's home arena); Opening Round games at Dayton or Wichita, six each, closest first."
           if v["g"] == "m" else
           " Sites: each pod plays at its top-16 seed's campus, Opening Round games included; the 1-seeds take the "
           "regionals (Philadelphia and Las Vegas, two regions each) in true-seed order, each the closer one with a "
           "region left; regions are numbered by their 1-seed's true seed, and the Final Four pairs 1 v 4 and 2 v 3.")
    return out + "." + geo


def render_bracket(v):
    b = v["bracket"]
    regions = []
    sites = (b.get("notes") or {}).get("sites") or {"label": {}, "pod": {}}
    for r in B.REGIONS:
        slots = b["regions"][r]
        games = ""
        for hi, lo in B.MATCHUPS:
            if hi not in slots or lo not in slots:
                continue
            if hi in (1, 5, 6, 7):
                games += f'<div class="podsite">{site_text(v, sites["pod"].get(f"{r}|{B.SEED_POD[hi]}"))}</div>'
            games += f'<div class="bgame">{bunit(v, slots[hi], hi)}{bunit(v, slots[lo], lo)}</div>'
        regions.append(f'<div class="region"><h3>{esc(sites["label"].get(r, r))}</h3>{games}</div>')
    at = b["at_large"]
    in_or = {t for a, c, _ in b["opening"] for t in (a, c)}
    def at_large(t):
        return v["sim"][t]["make"] - v["sim"][t]["auto"]

    def by_at_large(ts):
        # display order only: who's in and the seed lines come from the bracket
        return sorted(ts, key=lambda t: -at_large(t))
    byes = by_at_large([t for t in at if t not in in_or][-4:])
    last_in = by_at_large([t for t in at if t in in_or][-4:])
    first_out, next_out = by_at_large(b["out"][:4]), by_at_large(b["out"][4:8])
    prev = v.get("prev_lines") or {}
    dropped = [t for t in prev if t not in b["line_of"] and t in v["teams"]] if v.get("prev_day") else []

    def lst(title, ts):
        items = "".join(f'<li>{logo(t, 16)}<span class="nm">{poll_rank(v, t)}{esc(team_name(v, t))}</span>'
                        f'<span class="rec">{rec(v, t)} &middot; {pct(at_large(t) * 100)}</span></li>' for t in ts)
        return f'<div class="blist"><h3>{title}</h3><ul>{items or "<li class=quiet>none</li>"}</ul></div>'
    osites = (b.get("notes") or {}).get("opening_sites") or {}
    ors = "".join(f'<div class="orgame"><span class="cf">{"At-large" if k == "at-large" else "Automatic bids"} &middot; for a {b["line_of"][x]} seed'
                  f'{" &middot; " + site_text(v, osites.get(f"{x}|{y}")) if osites.get(f"{x}|{y}") else ""}</span>'
                  f'{bteam(v, x)}{bteam(v, y)}</div>' for x, y, k in b["opening"])
    multi = {}
    for t in b["line_of"]:
        c = v["teams"][t].get("conf_abbr", "")
        multi[c] = multi.get(c, 0) + 1
    multi_s = " &middot; ".join(f"{esc(c)} {n}" for c, n in sorted(multi.items(), key=lambda kv: -kv[1]) if n > 1)
    if v.get("prev_day"):
        d = date.fromisoformat(v["prev_day"])
        since = f"Arrows = seed-line moves since the start of {d.strftime('%b')} {d.day} (before that day's games, same model); N = new to the field (green), in the field now but not then. The small gray 'szn' tag is the move since the season began (the bracket before the first games, same model)."
    else:
        since = "Arrows start tomorrow: each day's bracket is compared with the day before."
    return f"""<div class="title-row"><h2>Mock bracket</h2></div>
<p class="note">One projected field, rebuilt with every model run: automatic bids go to each conference's likeliest tournament champion, at-large spots to the likeliest other teams, and everyone is ordered by average spot in the simulated fields (S-curve), four per seed line, snaked across the regions. {"76 teams: the 12 lowest at-large teams and 12 lowest automatic qualifiers meet in the Opening Round (OR), each game for one spot. " if v["field"] > 68 else ""}{since} Conference badges mark automatic bids; the percentages in the lists below are at-large chances (making the field without winning the conference tournament), and each list is in that order. Teams are then placed by the committee's bracketing rules and 2027 sites (regional and first/second-round sites shown in each region; details under the bracket).</p>
<div class="bracket">{''.join(regions)}</div>
<div class="blists">{lst("Last Four Byes", byes)}{lst("Last Four In", last_in)}{lst("First Four Out", first_out)}{lst("Next Four Out", next_out)}{lst("Dropped out", dropped) if dropped else ""}</div>
<h3 class="lop-h">Opening Round</h3><div class="orgrid">{ors}</div>
<p class="note" style="margin-top:14px"><span class="aq aq-auto">conf</span> automatic bid (the conference&rsquo;s likeliest tournament champion) &middot; <span class="aq aq-at">conf</span> at-large. Multi-bid conferences: {multi_s or "none"}.</p>
<p class="note">{rules_note(v)}</p>"""


def upset_brewing(v, s):
    """The underdog's live chance (%) if a lopsided game is turning into an upset, else None."""
    x = s["game"]
    if not s["rare"] or x["st"] != "in":
        return None
    ph = live_home_prob(v, x, *M.side_ids(x))
    dog = 100.0 - ph if s["p_home"] >= 50.0 else ph
    return dog if dog >= UPSET_BREWING else None


def render_today(v, sort="importance"):
    by_time = sort == "time"
    swings = v["swings"]
    ranked = sorted((s for s in swings if not s["rare"]), key=lambda s: -s["leverage"])
    rank = {s["game"]["id"]: i + 1 for i, s in enumerate(ranked)}
    order_key = (lambda s: (s["game"]["date"], -s["leverage"])) if by_time else \
        (lambda s: (upset_brewing(v, s) is None, s["game"]["st"] != "in", -s["leverage"], s["game"]["date"]))
    cards, lopsided = [], []
    for s in sorted(swings, key=order_key):
        x = s["game"]
        if x["st"] == "post":
            continue                 # shown below with tip-off -> now
        brewing = upset_brewing(v, s)
        if s["rare"] and not by_time and brewing is None:
            lopsided.append(s)
            continue
        hid, aid = M.side_ids(x)
        ph0 = s["p_home"]
        ph = live_home_prob(v, x, hid, aid) if x["st"] == "in" else ph0
        live = x["st"] == "in"
        hc, ac = hexcol(tinfo(v, hid).get("color")), hexcol(tinfo(v, aid).get("color"))
        ab = lambda t, fb: esc(abbr(v, t, fb))
        kick = tipoff_make(v, x) if x["st"] == "in" else None
        nowcls = lambda t, m: "" if kick is None else ("up" if m - kick.get(t, 0.0) >= 0.5 else ("down" if m - kick.get(t, 0.0) <= -0.5 else ""))
        nowcell = lambda t, m: (f'<span class="now">{pct(m)} now</span>' if kick is None else
                                f'<span class="now"><span class="kick">{pct(kick.get(t, 0.0))} &rarr;</span> <span class="{nowcls(t, m)}">{pct(m)}</span></span>')
        deltas = "".join(
            f'<div class="delta{"" if sure else " noise"}{" kicked" if kick is not None else ""}">{logo(t, 16)}<span class="nm">{poll_rank(v, t)}{esc(team_name(v, t))}{seed_tag(v, t)}</span>'
            f'{nowcell(t, m)}'
            f'<span class="out {"up" if ia > ih else "down"}">{ab(aid, x["an"])} win &rarr; {pct(ia)}</span>'
            f'<span class="out {"up" if ih >= ia else "down"}">{ab(hid, x["hn"])} win &rarr; {pct(ih)}</span></div>'
            for t, d, m, ih, ia, sure in [(t, d, (ph * ih + (100 - ph) * ia) / 100 if live else m, ih, ia, sure)
                                          for t, d, m, ih, ia, sure in s["deltas"][:6]])
        top4s = "".join(
            f'<div class="delta">{logo(t, 16)}<span class="nm">{poll_rank(v, t)}{esc(team_name(v, t))}{seed_tag(v, t)}</span>'
            f'<span class="now">{pct(m)} now</span>'
            f'<span class="out {"up" if ia > ih else "down"}">{ab(aid, x["an"])} win &rarr; {pct(ia)}</span>'
            f'<span class="out {"up" if ih >= ia else "down"}">{ab(hid, x["hn"])} win &rarr; {pct(ih)}</span></div>'
            for t, d, m, ih, ia, sure in [(t, d, (ph * ih + (100 - ph) * ia) / 100 if live else m, ih, ia, sure)
                                          for t, d, m, ih, ia, sure in s.get("top4_deltas", []) if sure][:4])
        if top4s and not s["rare"]:
            host = " (hosts the first two rounds)" if v["g"] == "w" else ""
            top4s = f'<div class="khead t4head">top-4 seed chance{host}</div>' + top4s
        else:
            top4s = ""
        if s["rare"]:
            deltas = '<div class="quiet">Too lopsided for the upset to be measured reliably.</div>'
            if brewing is not None:
                dog, fb = (aid, x["an"]) if s["p_home"] >= 50.0 else (hid, x["hn"])
                deltas = (f'<div class="khead">Upset brewing: {esc(team_name(v, dog, fb))} had a {pct(min(ph0, 100 - ph0))} chance '
                          f'at tip-off, {pct(brewing)} now</div>') + deltas
        elif kick is not None and deltas:
            deltas = '<div class="khead">field chance: tip-off &rarr; now</div>' + deltas
        score = f'{x["as"]}&ndash;{x["hs"]}' if x["st"] == "in" else ""
        badge = importance_badge(s["leverage"], rank[x["id"]]) if x["id"] in rank else ""
        cards.append(f"""<div class="gcard{' live-card' if x['st'] == 'in' else ''}" data-teams="{search_keys(v, hid, aid)}">
  <div class="gtop">{badge}{status_html(v, x)}{tags_html(x)}<span class="tv">{esc(x.get("tv") or "")}</span><span class="spread">{line_text(v, x)}</span></div>
  <div class="gteams"><span>{team_cell(v, aid, x['an'], tag=True)}</span>{mid_cell(v, x, score)}<span class="home">{team_cell(v, hid, x['hn'], False, tag=True)}</span></div>
  <div class="wpbar"><div style="flex:{100 - ph:.1f};background:{ac}"></div><div style="flex:{ph:.1f};background:{hc}"></div></div>
  <div class="wplab"><span>{100 - ph:.0f}%</span><span>{f'live win chance <span class="kick">(tip-off {100 - ph0:.0f}&ndash;{ph0:.0f})</span>' if live else 'win chance'}</span><span>{ph:.0f}%</span></div>
  <div class="deltas">{deltas or ("" if top4s else '<div class="quiet">No team&rsquo;s chance of making the field moves even half a point either way.</div>')}{top4s}</div>
</div>""")
    toggle = '<div class="seg">' + "".join(
        f'<a href="/today?g={v["g"]}&sort={k}" class="{"on" if sort == k else ""}">{lab}</a>' for k, lab in (("importance", "Importance"), ("time", "Start Time"))) + "</div>"
    n_final = sum(x["st"] == "post" for x in v["today"])
    if n_final:
        toggle += f'<div class="seg"><a href="#finals" title="Jump to today&rsquo;s finished games">Finals ({n_final})</a></div>'
    order_note = "Games in tip-off order, with live ones outlined in green. " if by_time else \
        "Games in order of importance; once games tip off, the live ones move to the top (still by importance) and are outlined in green. "
    n_all = len(v["today"])
    search = ('<div class="tsearch"><input id="tsearch" type="search" placeholder="Find a team&rsquo;s game&hellip;" autocomplete="off">'
              '<span id="tsearch-msg" class="tsmsg"></span></div>')
    return f"""<div class="title-row"><h2>Today: games that move the tournament picture</h2>{search}{toggle}</div>
<div id="tsearch-none" class="note tsnone" hidden></div>
<p class="note">{order_note}{LIVE_NOTE}The badge is each game's importance, 1&ndash;100: how far the result moves teams' chances of making the NCAA tournament and of earning a top-4 seed, weighted by how uncertain the game is (same fixed scale as CFP '26). {IMPORTANCE_LEGEND} Each line shows a team's chance of making the field now, and what it becomes with each result (green = the result that team should root for). Faded lines are swings small enough to be random noise in the simulations. Early in the season the field is rough (see Bracket Odds), so the swings are too. Numbers before team names are the AP poll; &ldquo;model #&rdquo; is our projected overall seed (top 25). {n_all} Division I games today.</p>
<div class="ggrid">{''.join(cards) or '<p class="note">No games left today.</p>'}</div>{render_finals(v)}{render_lopsided(v, lopsided)}
{search_script(v)}"""


def search_keys(v, *ids):
    """Lower-case names a team search matches (short name, full name, abbreviation)."""
    out = []
    for t in ids:
        i = tinfo(v, t)
        out += [i.get("short", ""), i.get("name", ""), i.get("abbr", "")]
    return esc(" | ".join(s.lower() for s in out if s))


def next_game_text(v, t):
    """'Fri 11/27, 7:00 PM vs Duke (62% to win)' for a team's next game after today."""
    x = v.get("next_game", {}).get(t)
    if not x:
        return "no more games scheduled"
    hid, aid = M.side_ids(x)
    home = t == hid
    opp = aid if home else hid
    where = "vs" if home or x["neutral"] else "at"
    ph = M.win_prob(v["ratings"], v["hca"], hid, aid, x["neutral"], v["sigma"])
    p = ph if home else 1.0 - ph
    d = datetime.fromisoformat(x["date"].replace("Z", "+00:00")).astimezone()
    return (f'{d.strftime("%a")} {d.month}/{d.day}, {fmt_time(x)} {where} '
            f'{team_name(v, opp, x["an"] if home else x["hn"])} ({100 * p:.0f}% to win)'
            + (f' on {x["tv"]}' if x.get("tv") else ""))


def search_script(v):
    """Today's team search: filters the cards as you type (kept across the
    page's auto-refresh); a team with no game today shows its next game."""
    playing = {t for x in v["today"] for t in M.side_ids(x)}
    idx = [[i.get("short", ""), i.get("name", ""), i.get("abbr", ""),
            "" if t in playing else next_game_text(v, t)]
           for t, i in v["teams"].items()]
    data = json.dumps(idx).replace("</", "<\\/")
    return """<script>
(function() {
  var teams = %s, box = document.getElementById('tsearch'), msg = document.getElementById('tsearch-msg'),
      none = document.getElementById('tsearch-none'), KEY = 'hoopsTodaySearch_%s';
  function esc(s) { return s.replace(/&/g, '&amp;').replace(/</g, '&lt;'); }
  function run() {
    var q = box.value.trim().toLowerCase(), shown = 0;
    try { sessionStorage.setItem(KEY, box.value); } catch (e) {}
    document.querySelectorAll('[data-teams]').forEach(function(el) {
      var hit = !q || el.getAttribute('data-teams').indexOf(q) >= 0;
      el.style.display = hit ? '' : 'none';
      el.classList.toggle('found', !!q && hit);
      if (hit) shown++;
    });
    document.querySelectorAll('.tsec').forEach(function(sec) {
      var any = false;
      sec.querySelectorAll('[data-teams]').forEach(function(el) { if (el.style.display !== 'none') any = true; });
      sec.style.display = any ? '' : 'none';
    });
    msg.textContent = q ? (shown ? shown + (shown === 1 ? ' game today' : ' games today') : '') : '';
    none.hidden = true;
    if (q && !shown) {
      var m = teams.filter(function(t) { return (t[0] + ' | ' + t[1] + ' | ' + t[2]).toLowerCase().indexOf(q) >= 0 && t[3]; }).slice(0, 6);
      none.innerHTML = m.length ? m.map(function(t) { return '<b>' + esc(t[0]) + '</b>: no game today. Next: ' + esc(t[3]); }).join('<br>')
                                : 'No team matches &ldquo;' + esc(box.value) + '&rdquo;.';
      none.hidden = false;
    }
  }
  try { box.value = sessionStorage.getItem(KEY) || ''; } catch (e) {}
  box.addEventListener('input', run); run();
})();
</script>""" % (data, v["g"])


MY_TEAM_ROWS = 10
STRICT_SE = 3.5      # games outside the team's conference: swing must clear this many standard errors


def swing_se(r, n_home, n_away):
    """Sampling noise (percentage points) of a swing_rows row's difference,
    pooled over both results so a side with zero hits can't shrink it to ~0."""
    pbar = (r[3] * n_home + r[4] * n_away) / (100.0 * (n_home + n_away))
    return 100.0 * (pbar * (1 - pbar) * (1.0 / n_home + 1.0 / n_away)) ** 0.5


def render_myteam(v, team=None):
    """My Team: pick a team (remembered per gender in the browser), see its
    odds, its game today (or next), and today's games ranked by how much they
    move its chances of making the field and of a top-4 seed."""
    g = v["g"]
    teams = sorted(v["teams"], key=lambda t: team_name(v, t).lower())
    if team not in v["teams"]:
        team = None
    opts = '<option value="">Pick a team&hellip;</option>' + "".join(
        f'<option value="{esc(t)}"{" selected" if t == team else ""}>{esc(team_name(v, t))}</option>' for t in teams)
    picker = f'<select id="myteam" class="mtsel">{opts}</select>'
    script = """<script>
(function() {
  var KEY = 'hoopsMyTeam_%s', sel = document.getElementById('myteam'), cur = %s;
  sel.addEventListener('change', function() {
    if (!sel.value) return;
    try { localStorage.setItem(KEY, sel.value); } catch (e) {}
    location.href = '/myteam?g=%s&team=' + encodeURIComponent(sel.value);
  });
  if (cur) { try { localStorage.setItem(KEY, cur); } catch (e) {} }
  else { var s = null; try { s = localStorage.getItem(KEY); } catch (e) {}
         if (s) location.replace('/myteam?g=%s&team=' + encodeURIComponent(s)); }
})();
</script>""" % (g, json.dumps(team or ""), g, g)
    head = f'<div class="title-row"><h2>My Team{net_tag(v)}</h2>{picker}</div>'
    if not team:
        return head + '<p class="note">Pick your team: this page then shows its chances, its next game, and which of today&rsquo;s games matter most to it. Your pick is remembered in this browser (separately for men&rsquo;s and women&rsquo;s).</p>' + script

    s, info = v["sim"].get(team, {}), tinfo(v, team)
    make, top4 = v["make"].get(team, 0.0), v.get("top4", {}).get(team, 0.0)
    line = v["bracket"]["line_of"].get(team)
    net = v.get("net", {}).get(team)
    tiles = [("Make the field", pct(make, sure=clinched(s))), ("Top-4 seed", pct(top4)),
             ("Projected seed", str(line) if line else "out"),
             ("Auto bid", pct(100.0 * s.get("auto", 0.0), sure=clinched(s))),
             ("NET" if v.get("net_through") else "NET (our stand-in)", str(net) if net else "&ndash;"),
             ("Model #", str(v["model_rank"].get(team, "&ndash;")))]
    tiles_html = "".join(f'<div class="mttile"><div class="mtv">{val}</div><div class="mtl">{lab}</div></div>' for lab, val in tiles)
    card = f"""<div class="mthead">{logo(team, 44)}<div><div class="mtname">{poll_rank(v, team)}{esc(team_name(v, team))}</div>
<div class="trec">{full_rec(v, team)} &middot; {esc(info.get('conf_name', ''))}</div></div></div>
<div class="mttiles">{tiles_html}</div>"""

    # its game today, else the next one
    mine = [x for x in v["today"] if team in M.side_ids(x)]
    if mine:
        parts = []
        for x in mine:
            hid, aid = M.side_ids(x)
            ph = M.win_prob(v["ratings"], v["hca"], hid, aid, x["neutral"], v["sigma"]) * 100.0
            if x["st"] == "in":
                ph = live_home_prob(v, x, hid, aid)
            p = ph if team == hid else 100.0 - ph
            score = f' &middot; {x["as"]}&ndash;{x["hs"]}' if x["st"] in ("in", "post") else ""
            opp = aid if team == hid else hid
            where = "vs" if team == hid or x["neutral"] else "at"
            chance = "" if x["st"] == "post" else f' &middot; <b>{p:.0f}%</b> to win'
            tv = f' &middot; {esc(x["tv"])}' if x.get("tv") else ""
            parts.append(f'<div class="mtgame">Today: {status_html(v, x)}{score} &middot; {where} {logo(opp, 18)}'
                         f'{esc(team_name(v, opp, x["an"] if team == hid else x["hn"]))}{chance}{tv}</div>')
        game_html = "".join(parts)
    else:
        game_html = f'<div class="mtgame">No game today. Next: {esc(next_game_text(v, team))}</div>'

    # today's games, by how much they move this team
    myconf = info.get("conf")
    rows = []
    for sw in v["swings"]:
        x = sw["game"]
        raw = v.get("swing_raw", {}).get(x["id"])
        if not raw or x["st"] == "post":
            continue
        hid, aid = M.side_ids(x)
        own = team in (hid, aid)
        if sw["rare"] and not own:
            continue
        # Like Today: only games that can really move this team - its own and
        # its conference's (the standings race). Anything else must clear a
        # much stricter bar, since ~100 games tested at 2 SE throw up a few
        # fake swings by luck alone.
        league = bool(x["conf"]) and myconf is not None and tinfo(v, hid).get("conf") == myconf
        nh, na = max(1, raw["n_home"]), max(1, raw["n_away"])
        fm = swing_rows(raw["if_home"], raw["if_away"], v["make"], nh, na, {team})
        f4 = swing_rows(raw["top4_if_home"], raw["top4_if_away"], v.get("top4", {}), nh, na, {team})
        if not fm and not f4 and not own:
            continue
        p = sw["p_home"] / 100.0
        dm = fm[0][1] if fm else 0.0
        d4 = f4[0][1] if f4 else 0.0
        solid = own or any(r[5] for r in fm + f4)
        if not own and not league:
            if not any(abs(r[1]) >= STRICT_SE * max(swing_se(r, nh, na), 0.25) for r in fm + f4):
                continue
        weight = (abs(dm) + TOP4_WEIGHT * abs(d4)) * 4.0 * p * (1.0 - p)
        root_home = dm > 0 if abs(dm) >= MIN_SWING else d4 >= 0
        if own:
            root_home = team == hid
        rows.append((own, solid, weight, x, fm, f4, root_home))
    rows.sort(key=lambda r: (not r[0], not r[1], -r[2]))
    rows = rows[:MY_TEAM_ROWS]
    lines = []
    for own, solid, weight, x, fm, f4, root_home in rows:
        hid, aid = M.side_ids(x)
        rt = hid if root_home else aid
        an, hn = esc(abbr(v, aid, x["an"])), esc(abbr(v, hid, x["hn"]))
        def outcome(r, label):
            if not r:
                return f'<span class="mto quiet">{label}: no change</span>'
            _, d, now, ih, ia, _ = r[0]
            return (f'<span class="mto">{label} {pct(now)} &rarr; <span class="{"up" if ia > ih else "down"}">{pct(ia)}</span> if {an} / '
                    f'<span class="{"up" if ih >= ia else "down"}">{pct(ih)}</span> if {hn}</span>')
        cls = "mtrow" + (" own" if own else "") + ("" if solid else " noise") + (" live-row" if x["st"] == "in" else "")
        lines.append(f"""<div class="{cls}">
  <div class="mtm">{status_html(v, x)} &middot; {logo(aid, 16)}{poll_rank(v, aid)}{esc(team_name(v, aid, x['an']))} {'vs' if x['neutral'] else 'at'} {logo(hid, 16)}{poll_rank(v, hid)}{esc(team_name(v, hid, x['hn']))}</div>
  <div class="mtroot">Root for {logo(rt, 16)}<b>{esc(abbr(v, rt, x["hn"] if root_home else x["an"]))}</b></div>
  <div class="mtouts">{outcome(fm, 'Field')}{outcome(f4, 'Top-4') if f4 or top4 >= 0.5 else ''}</div>
</div>""")
    nm = esc(team_name(v, team))
    if lines:
        games_html = "".join(lines)
    elif make < 0.5:
        games_html = f'<p class="quiet">{nm}&rsquo;s chance of making the field is under half a percent, so no game today moves it.</p>'
    else:
        games_html = f'<p class="quiet">No game left today moves {nm}&rsquo;s chances by half a point or more.</p>'
    return f"""{head}{card}{game_html}
<h3 class="lop-h">Today&rsquo;s games that matter to {nm}</h3>
<p class="note">Its own game first, then other games by how far they move {nm}&rsquo;s chance of making the field and of a top-4 seed (weighted by how uncertain each game is). Each line shows the chance now and with each result; &ldquo;root for&rdquo; is the result that helps. Faded lines are within the simulations&rsquo; noise ({v['n']:,} seasons): the direction is likely right but the size is not reliable. Only its own game and its conference&rsquo;s games are listed (plus any other game whose effect is far beyond the noise): other games do move bubble teams a little, but too little for {v['n']:,} simulated seasons to measure.</p>
<div class="mtlist">{games_html}</div>{script}"""


# Live win chance (live_home_prob), fit on play-by-play of 1,400 random
# 2025-26 games (score at every minute and the last 5 minutes): the old
# spread 11 / cushion 0.75 was too sure (shown 94% in the last 5 minutes won
# 88% men, 91% women). Log loss men .3909 -> .3831, women .3142 -> .3096.
LIVE_SPREAD = S.LIVE_SPREAD     # points: final-margin spread for a whole game
LATE_CUSHION = S.LATE_CUSHION   # minutes; see live_home_prob
LIVE_NOTE = ("Live games: the bar is the live win chance from the score, time left and pregame edge (tip-off chance in "
             "brackets), and each team's field chance blends its two outcomes by that live chance. ")


def clock_minutes(c):
    """ESPN display clock ("12:34", "45.2" in the last minute) -> minutes."""
    try:
        if ":" in c:
            m, sec = c.split(":")
            return int(m) + float(sec) / 60.0
        return float(c) / 60.0
    except (ValueError, AttributeError):
        return 0.0


def live_home_prob(v, x, hid, aid):
    """Live chance (%) the home team wins: the final margin is taken as the
    current lead plus the pregame expected margin for the share of the game
    left, give or take LIVE_SPREAD scaled by the square root of the share left. Halves for men, quarters for women, 5-minute overtimes.
    LATE_CUSHION minutes are added to the time left for the spread only: fouling
    and extra possessions keep late deficits alive longer than the clock says."""
    n = D.REG_PERIODS[v["g"]]
    plen = 40.0 / n
    per = x.get("period") or 1
    clk = clock_minutes(x.get("clock", ""))
    left = (n - per) * plen + clk if per <= n else clk
    share = max(0.0, left) / 40.0
    lead = (x.get("hs") or 0) - (x.get("as") or 0)
    if share <= 0:
        return 100.0 if lead > 0 else (0.0 if lead < 0 else 50.0)
    mu = M.margin(v["ratings"], v["hca"], hid, aid, x["neutral"])
    spread = LIVE_SPREAD[v["g"]] * math.sqrt((max(0.0, left) + LATE_CUSHION[v["g"]]) / 40.0)
    return 100.0 * M.phi((lead + mu * share) / spread)


def tipoff_make(v, x):
    """A game's field chances at tip-off, only if taken by the current model."""
    snap = v["tipoff"].get(x["id"]) or {}
    return snap.get("make") if snap.get("ver") == MODEL_VERSION else None


def finals_rows(v, x, snap):
    """(team, tip-off chance, chance after this result, now, solid) for a
    final: this game's own effect when its pregame swings were frozen at
    tip-off; otherwise (or when the winner won too few simulated games to
    measure) the two teams' change since tip-off. The two teams are listed
    even when they barely moved, anyone else from 1 point."""
    kick, make = snap["make"], v["make"]
    hid, aid = M.side_ids(x)
    home_won = (x.get("hs") or 0) > (x.get("as") or 0)
    rows = []
    nh, na = (max(1, n) for n in snap.get("n", [1, 1]))
    n_res = nh if home_won else na
    if snap.get("swing") and n_res >= MIN_RESULT_SIMS:
        for t, (ih, ia) in snap["swing"].items():
            if t not in v["teams"]:
                continue
            res, k = (ih if home_won else ia), kick.get(t, 0.0)
            se = 100.0 * ((res / 100.0) * (1 - res / 100.0) / n_res) ** 0.5
            rows.append((t, k, res, make.get(t, 0.0), t in (hid, aid) or abs(res - k) >= 2.0 * max(se, 0.25)))
    else:
        rows = [(t, kick.get(t, 0.0), make.get(t, 0.0), make.get(t, 0.0), True) for t in (hid, aid) if t in v["teams"]]
    rows.sort(key=lambda r: (not r[4], -abs(r[2] - r[1])))
    mine = [r for r in rows if r[0] in (hid, aid) and max(abs(r[2] - r[1]), abs(r[3] - r[1])) >= 0.5]
    mates = [r for r in rows if r[0] not in (hid, aid) and abs(r[2] - r[1]) >= 1.0]
    return sorted(mine + mates[:6 - len(mine)], key=lambda r: (not r[4], -abs(r[2] - r[1])))


def finals_top4(v, x, snap):
    """Top-4 seed lines for a final: this game's own effect (frozen at tip-off)."""
    if not snap.get("top4") or (x.get("hs") or 0) == (x.get("as") or 0):
        return []
    home_won = (x.get("hs") or 0) > (x.get("as") or 0)
    nh, na = (max(1, n) for n in snap.get("n", [1, 1]))
    n_res, now = (nh if home_won else na), v.get("top4", {})
    if n_res < MIN_RESULT_SIMS:
        return []
    rows = []
    for t, (k, ih, ia) in snap["top4"].items():
        if t not in v["teams"]:
            continue
        r = ih if home_won else ia
        se = 100.0 * ((r / 100.0) * (1 - r / 100.0) / n_res) ** 0.5
        rows.append((t, k, r, now.get(t, 0.0), abs(r - k) >= 2.0 * max(se, 0.25)))
    rows.sort(key=lambda r: (not r[4], -abs(r[2] - r[1])))
    return [r for r in rows if abs(r[2] - r[1]) >= 1.0][:6]


def render_finals(v):
    """Today's finished games: what this result did to field chances."""
    cards = []
    for x in sorted((x for x in v["today"] if x["st"] == "post"), key=lambda x: x["date"], reverse=True):
        snap = v["tipoff"].get(x["id"]) or {}
        saved = snap.get("ver") == MODEL_VERSION and bool(snap.get("make"))
        hid, aid = M.side_ids(x)
        moved = finals_rows(v, x, snap) if saved else []
        t4rows = finals_top4(v, x, snap) if saved else []
        rows = "".join(
            f'<div class="fmove{"" if solid else " noise"}">{logo(t, 16)}<span class="nm">{poll_rank(v, t)}{esc(team_name(v, t))}{seed_tag(v, t)}</span>'
            f'<span class="kick">{pct(k)}</span><span class="arr">&rarr;</span><span class="now">{pct(r)}</span>'
            + (f'<span class="{"up" if r > k else "down"}">{"+" if r > k else "&minus;"}{abs(r - k):.0f}</span>' if abs(r - k) >= 0.5 else "<span></span>")
            + (f'<span class="kick" title="field chance now, after every result since">now {pct(n)}</span>' if snap.get("swing") and abs(n - r) >= 1 else "")
            + '</div>'
            for t, k, r, n, solid in moved)
        if t4rows:
            rows += '<div class="khead">top-4 seed chance</div>' + "".join(
                f'<div class="fmove{"" if solid else " noise"}">{logo(t, 16)}<span class="nm">{poll_rank(v, t)}{esc(team_name(v, t))}{seed_tag(v, t)}</span>'
                f'<span class="kick">{pct(k)}</span><span class="arr">&rarr;</span><span class="now">{pct(r)}</span>'
                f'<span class="{"up" if r > k else "down"}">{"+" if r > k else "&minus;"}{abs(r - k):.0f}</span>'
                + (f'<span class="kick" title="top-4 chance now, after every result since">now {pct(n)}</span>' if abs(n - r) >= 1 else "")
                + '</div>' for t, k, r, n, solid in t4rows)
        if not rows:
            rows = ('<div class="quiet">Neither team&rsquo;s chance of making the field moved even half a point.</div>' if saved else
                    '<div class="quiet">No pregame odds were saved for this game.</div>')
        cards.append(f"""<div class="gcard" data-teams="{search_keys(v, hid, aid)}">
  <div class="gtop"><span>{status_html(v, x)}</span><span class="tv">{esc(x.get("tv") or "")}</span></div>
  <div class="gteams"><span>{team_cell(v, aid, x['an'], tag=True)}</span>{mid_cell(v, x, f"{x['as']}&ndash;{x['hs']}")}<span class="home">{team_cell(v, hid, x['hn'], False, tag=True)}</span></div>
  <div class="deltas">{rows}</div>
</div>""")
    if not cards:
        return ""
    return f"""<div class="tsec" id="finals" style="scroll-margin-top:calc(var(--tb, 60px) + 10px)"><h3 class="lop-h">Final: what each result did</h3>
<p class="note">Each team's chance of making the field at tip-off &rarr; with this result, from the simulations run just before the game: this game's own effect only. Every finished game is listed, latest tip-off first, with its two teams, plus conference mates that moved 1 point or more in a conference game (other teams' shifts from one game are below simulation noise). &ldquo;now&rdquo; (when different) also counts the final margin and every other result since. Top-4 lines: the same for each team&rsquo;s chance of a top-4 seed. Faded = small enough to be simulation noise. Upsets too rare to measure, and games whose pregame numbers weren't saved, show just the two teams' change since tip-off.</p>
<div class="ggrid">{''.join(cards)}</div></div>"""


def render_lopsided(v, swings):
    if not swings:
        return ""
    rows = []
    for s in sorted(swings, key=lambda s: s["game"]["date"]):
        x = s["game"]
        hid, aid = M.side_ids(x)
        ph = s["p_home"]
        rows.append(f"""<tr data-teams="{search_keys(v, hid, aid)}"><td class="l">{status_html(v, x)}</td>
<td class="team">{logo(aid, 16)}{poll_rank(v, aid)}{esc(team_name(v, aid, x['an']))}{seed_tag(v, aid)} <span class="trec">{rec(v, aid)}</span></td><td class="num">{100 - ph:.0f}%</td>
<td class="c">{'vs' if x['neutral'] else 'at'}</td><td class="team">{logo(hid, 16)}{poll_rank(v, hid)}{esc(team_name(v, hid, x['hn']))}{seed_tag(v, hid)} <span class="trec">{rec(v, hid)}</span></td><td class="num">{ph:.0f}%</td><td class="num">{line_text(v, x)}</td></tr>""")
    return f"""<div class="tsec"><h3 class="lop-h">Lopsided games ({len(rows)})</h3>
<p class="note">The underdog wins too rarely in the simulations to measure what an upset would do. Win chances shown. A game moves up to a full card if its underdog reaches a {UPSET_BREWING:.0f}% live chance.</p>
<table class="lop"><thead><tr><th class="l">Tip</th><th class="l">Visitor</th><th>Win</th><th></th><th class="l">Home</th><th>Win</th><th>Line</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div>"""


TB_STATUS = {"official": ("official", "The conference's own tiebreaker document"),
             "summary": ("summary", "Someone else's write-up of the rules, not the conference's own document"),
             "old": ("old document", "An old conference document; last season's real seeds still matched it"),
             "none": ("no document", "No document found: rules taken from how last season's real ties were broken")}


# Tournament formats taken straight from the league (its manual, bracket, schedule or release)
LEAGUE_DOC = ("official", "NEC 7/24/2026", "Big West 7/29/2026", "SWAC 6/11/2026", "WCC release", "OVC 2027 schedule",
              "SoCon 2027 bracket", "CUSA 2027 bracket", "MW announcement")


def fmt_official(f):
    src = f.get("src", "")
    return f.get("sure") and any(k.lower() in src.lower() for k in LEAGUE_DOC)


def fmt_badge(f):
    if not f.get("sure"):
        return ' <span class="assumed" title="Not yet announced for 2027: last season&rsquo;s format fitted to the current membership">assumed</span>'
    if fmt_official(f):
        return ' <span class="tbs tbs-official" title="From the league&rsquo;s own 2027 manual, bracket or announcement">official</span>'
    return ' <span class="tbs tbs-summary" title="From someone else&rsquo;s 2027 bracket, not the league&rsquo;s own document">unofficial</span>'


def verified_badge(conf_abbr, f):
    """Both the tournament format and the tiebreakers come from the league's own documents."""
    if fmt_official(f) and S.tiebreak_info(conf_abbr)[3] == "official":
        return ('<span class="verified" title="Tournament format and tiebreakers both come from the league&rsquo;s own documents">'
                '&#10003; Official</span>')
    return ""


def tb_line(conf_abbr):
    text, notes, src, status = S.tiebreak_info(conf_abbr)
    label, tip = TB_STATUS[status]
    more = f'<div class="cfmt tbnote">{esc("; ".join(notes))}</div>' if notes else ""
    return (f'<div class="cfmt">Tiebreakers: {esc(text)} &middot; <i>{esc(src)}</i> '
            f'<span class="tbs tbs-{status}" title="{esc(tip)}">{label}</span></div>{more}')


def render_conferences(v):
    sim, teams = v["sim"], v["teams"]
    confs = {}
    for t, info in teams.items():
        confs.setdefault(info["conf"], []).append(t)
    order = sorted(confs, key=lambda c: -sum(v["ratings"].get(t, 0) for t in confs[c]) / len(confs[c]))
    blocks = []
    for c in order:
        f = C.fmt(teams[confs[c][0]].get("conf_abbr", ""), v["g"]) or C.default_format(len(confs[c]))
        barred = {str(t) for t in f.get("exclude") or ()}
        n_in = round(sum(sim[t]["treach"][0] for t in confs[c]))
        members = sorted(confs[c], key=lambda t: (str(t) in barred, expected_seed(sim[t], n_in), -v["ratings"].get(t, 0)))
        cname = teams[members[0]]["conf_name"]
        n = len(members)
        rows = []
        for t in members:
            s = sim[t]
            top4 = sum(s["seed"][:4]) * 100
            rows.append(f"""<tr><td class="team">{logo(t)}{poll_rank(v, t)}<span class="nm">{esc(team_name(v, t))}{'*' if str(t) in barred else ''}</span></td>
<td>{s['now_w']}-{s['now_l']}</td><td>{s['now_cw']}-{s['now_cl']}</td>
<td class="num">{v['ratings'].get(t, 0):+.1f}</td>
<td><b>{s['w']:.1f}-{s['l']:.1f}</b></td><td><b>{s['cw']:.1f}-{s['cl']:.1f}</b></td>
<td {heat(s['title'] * 100)}>{pct(s['title'] * 100)}</td><td>{pct(s['outright'] * 100)}</td>
<td {heat(s['seed'][0] * 100)}>{pct(s['seed'][0] * 100)}</td><td {heat(top4) if n > 4 else ''}>{pct(top4) if n > 4 else '&ndash;'}</td>
<td {heat(s['ct'] * 100)}>{pct(s['ct'] * 100, sure=clinched(s))}</td><td {heat(s['make'] * 100)}>{pct(s['make'] * 100, sure=clinched(s))}</td></tr>""")
        clogo = f'<img class="clogo" src="{CONF_LOGO.format(slug=CONF_SLUG.get(str(c), c))}" alt="" onerror="this.remove()">'
        abbr = teams[members[0]].get("conf_abbr", "")
        badge = fmt_badge(f)
        blocks.append(f"""<div class="ccard"><div class="chead"><b>{clogo} {esc(cname)}{verified_badge(abbr, f)}</b><span>{n} teams</span></div>
<div class="cfmt">Tournament: {esc(f.get('src', ''))}{badge}</div>
{tb_line(teams[members[0]].get("conf_abbr", ""))}
<table class="ctab"><thead><tr><th class="l">Team</th><th>Now</th><th>Conf</th><th>Rating</th><th>Proj</th><th>Proj conf</th>
<th title="Wins or shares the regular-season title">Title</th><th>Outright</th><th title="Finishes 1st after tiebreakers">1 seed</th><th>Top 4</th><th title="Wins the conference tournament">Tourney</th><th>NCAA</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>{'<div class="cfmt">* Not allowed in the conference tournament, so listed last.</div>' if barred & {str(t) for t in members} else ''}</div>""")
    return f"""<div class="title-row"><h2>Conference races</h2></div>
<p class="note">Teams are listed by average conference tournament seed, the same order as the seeds on Conf Tournaments. From {v['n']:,} simulated seasons. "Title" = wins or shares the regular-season crown. Seeds use conference win %, then each conference's own tiebreakers, in order, shown on its card with where the rules came from: <span class="tbs tbs-official">official</span> the conference's own document, <span class="tbs tbs-summary">summary</span> someone else's write-up, <span class="tbs tbs-old">old document</span> an old document that last season's real seeds still matched, <span class="tbs tbs-none">no document</span> rules taken from how last season's real ties were broken. Metrics we can't get are stood in for by our own numbers (NET = our stand-in until the NCAA's is out). "Tourney" = wins the conference tournament, played in each conference's 2027 format (shown on each card; "assumed" = not announced yet, so last season's format fitted to the current membership; <span class="tbs tbs-official">official</span> = from the league's own 2027 manual, bracket or announcement; <span class="tbs tbs-summary">unofficial</span> = from someone else's 2027 bracket). <span class="verified">&#10003; Official</span> = the tournament format and the tiebreakers both come straight from the league. NCAA = chance of making the tournament. Strongest conferences first.</p>
<div class="cgrid">{''.join(blocks)}</div>"""


def round_labels(n):
    """Labels for 'still alive entering round k' (k = 1..n-1) and the title."""
    out = []
    for k in range(1, n):
        left = n - k
        out.append({1: "Final", 2: "Semis", 3: "Quarters"}.get(left, f"Rd {k + 1}"))
    return out


def expected_seed(s, n_in):
    """Average tournament seed; missing the tournament counts as one spot below the last seed."""
    ts = s["tseed"]
    return sum(i * p for i, p in enumerate(ts)) + (1 - sum(ts[1:])) * (n_in + 1)


def projected_seeds(members, sim, n_in):
    """Projected seeding: teams ordered by expected tournament seed (missing the
    tournament counts as one spot below the last seed), the top n_in seeded in
    that order. (A greedy 'likeliest team for each seed' pick dropped teams
    whose chances were spread over many seeds, like UNC in November.)"""
    order = sorted(members, key=lambda t: expected_seed(sim[t], n_in))[:n_in]
    return {k + 1: (t, sim[t]["tseed"][k + 1] if k + 1 < len(sim[t]["tseed"]) else 0.0) for k, t in enumerate(order)}


def render_ct_bracket(v, f, mem, n_in, wd=None):
    """The mock conference tournament as a left-to-right bracket tree (like
    the printed conference brackets), drawn from the simulations: teams seeded
    by average simulated seed, byes join where they enter, and at each junction
    the team that wins that round more often in the simulations advances, with
    that chance. The champion is the team that wins the tournament most often
    (the summary's favorite and, if eligible, the mock bracket's automatic bid)."""
    sim = v["sim"]
    ex = set(f.get("exclude") or ())
    seeds = projected_seeds([t for t in mem if t not in ex], sim, n_in)
    order = [seeds[k][0] for k in sorted(seeds)]
    order += sorted((t for t in mem if t not in ex and t not in order), key=lambda t: -v["ratings"].get(t, 0.0))
    drawn = [t for t in mem if t not in ex]
    champ = max(drawn, key=lambda t: (sim[t]["ct"], sim[t]["treach"][0], sum(sim[t]["treach"][1:]), v["ratings"].get(t, 0.0)))
    games = []

    def alive(t, r):
        tr = sim[t]["treach"]
        return sim[t]["ct"] if r >= len(tr) else tr[r]

    def game(x, y, x_home, **kw):
        r = log.get("rnd", 0) + 1          # round reached by the winner
        if champ in (x, y):
            w = champ
        else:
            w = max((x, y), key=lambda t: (alive(t, r), sim[t]["ct"], v["ratings"].get(t, 0.0)))
        games.append((x, y, alive(w, r), w))
        return w
    log = {}
    C.play(f, order, game, log=log, strength=lambda t: v["ratings"].get(t, 0.0))
    seed_of = log.get("seed", {})
    if not games:
        return ""
    last_win, nodes = {}, []
    for i, (x, y, p, w) in enumerate(games):
        nodes.append(([last_win.get(x, ("t", x)), last_win.get(y, ("t", y))], p, w))
        last_win[w] = ("g", i)

    def best(slot):
        if slot[0] == "t":
            return seed_of.get(slot[1], 99)
        kids = nodes[slot[1]][0]
        return min(best(kids[0]), best(kids[1]))

    rounds = log.get("rounds", 0)
    GAP = 16 if rounds >= 6 else 24     # space for the connector between columns
    ROW, BOX, PAD = 30, 24, 22          # leaf row height, box height, room above/below for the champion labels

    def ordered(slot):
        kids = nodes[slot[1]][0]
        kids = sorted(kids, key=lambda k: (k[0] != "g", best(k)))
        if all(k[0] == "g" for k in kids) or all(k[0] == "t" for k in kids):
            kids = sorted(kids, key=best)
        return kids

    def depth(slot):
        return 0 if slot[0] == "t" else 1 + max(depth(k) for k in nodes[slot[1]][0])

    root = ("g", len(games) - 1)
    cols = depth(root)                   # columns 0..cols, the champion in the last
    W = max(140, min(200, (1300 - cols * GAP) // (cols + 1)))   # boxes fill the card's width
    boxes, segs, row = [], [], [0]

    def x_of(c):
        return c * (W + GAP)

    def place(slot, c):
        # every box in column c lines up; a team joins in the column just before its first game
        if slot[0] == "t" or c == 0:
            t = slot[1] if slot[0] == "t" else nodes[slot[1]][2]
            y = PAD + row[0] * ROW + ROW // 2
            row[0] += 1
            boxes.append((c, y, t, None, False))
            return y
        kids, p, w = nodes[slot[1]]
        ys = [place(k, c - 1) for k in ordered(slot)]
        y = (ys[0] + ys[1]) // 2
        xr = x_of(c - 1) + W
        xm = xr + GAP // 2
        for yk in ys:
            segs.append(f"M{xr} {yk + 0.5}H{xm + 0.5}")
        segs.append(f"M{xm + 0.5} {ys[0]}V{ys[1] + 1}M{xm} {y + 0.5}H{x_of(c)}")
        boxes.append((c, y, w, p, slot == root))
        return y

    place(root, cols)
    width = x_of(cols) + W + 4
    height = PAD * 2 + row[0] * ROW
    # round name, day and (campus rounds) who hosts, over each column but the champion's
    wd = wd or {}
    days = wd.get("days") if len(wd.get("days") or []) == cols else None
    hosts = wd.get("hosts") if len(wd.get("hosts") or []) == cols else [wd.get("hosts_all")] * cols
    heads = []
    for c, name in enumerate(CD.round_names(cols)):
        sub = " &middot; ".join(x for x in ((days[c] if days else ""), esc(hosts[c] or "")) if x)
        heads.append(f'<div class="rh" style="left:{x_of(c)}px;width:{W}px"><b>{name}</b>'
                     f'{f"<span>{sub}</span>" if sub else ""}</div>')
    rhead = f'<div class="rhead{"" if any("<span>" in h for h in heads) else " slim"}" style="width:{width}px">{"".join(heads)}</div>'

    def team(t, extra, style, cls=""):
        return (f'<span class="ctt{cls}" style="{style}" title="{esc(team_name(v, t))}"><span class="sd">{seed_of.get(t, "")}</span>{logo(t, 16)}'
                f'<span class="nm">{esc(team_name(v, t))}</span>{extra}</span>')

    out = []
    for c, y, t, p, is_root in boxes:
        style = f"left:{x_of(c)}px;top:{y - BOX // 2}px;width:{W}px"
        extra = "" if p is None else f"<span class=cp>{p * 100:.0f}%</span>"
        out.append(team(t, extra, style, " champ" if is_root else ""))
        if is_root:
            out.append(f'<span class="ctlab" style="left:{x_of(c)}px;top:{y - BOX // 2 - 17}px">Champion</span>')
            out.append(f'<span class="ctlab" style="left:{x_of(c)}px;top:{y + BOX // 2 + 3}px">{pct(sim[t]["ct"] * 100, sure=clinched(sim[t]))} to win it all</span>')
    svg = (f'<svg class="ctlines" width="{width}" height="{height}" aria-hidden="true">'
           f'<path d="{"".join(segs)}"/></svg>')
    return (f'<div class="ctbr{" deep" if rounds >= 6 else ""}">{rhead}<div class="ctg" style="width:{width}px;height:{height}px">'
            f'{svg}{"".join(out)}</div></div>')


def place_line(wd):
    """Venue and dates under a tournament's title."""
    if not wd:
        return ""
    bits = [esc(wd.get("site") or "Site TBA"), esc(wd.get("span") or "dates TBA")]
    return f'<div class="csite">&#128205; {" &middot; ".join(bits)}</div>'


def render_tourneys(v):
    sim, teams, g = v["sim"], v["teams"], v["g"]
    confs = {}
    for t, info in teams.items():
        confs.setdefault(info["conf"], []).append(t)
    order = sorted(confs, key=lambda c: -sum(v["ratings"].get(t, 0) for t in confs[c]) / len(confs[c]))
    inel = C.ineligible(g)
    summary, blocks = [], []
    for c in order:
        mem = confs[c]
        info0 = teams[mem[0]]
        f = C.fmt(info0.get("conf_abbr", ""), g) or C.default_format(len(mem))
        n_rounds = v["ct_rounds"].get(c, 4)
        labels = round_labels(n_rounds)
        n_in = round(sum(sim[t]["treach"][0] for t in mem))
        seeds = projected_seeds(mem, sim, n_in)
        ranked = sorted(mem, key=lambda t: (-sim[t]["ct"], -sim[t]["treach"][0],
                                            -sum(sim[t]["treach"][1:]), -v["ratings"].get(t, 0)))
        fav = ranked[:2]
        # Auto bid differs from Champion only where an NCAA-ineligible school can win;
        # the column shows only where that moves a number by half a point or more
        show_auto = any(abs(sim[t]["ct"] - sim[t]["auto"]) >= 0.005 for t in mem)
        badge = fmt_badge(f)
        vb = verified_badge(info0.get("conf_abbr", ""), f)
        wd = CD.when(info0.get("conf_abbr", ""), g)
        clogo = f'<img class="clogo" src="{CONF_LOGO.format(slug=CONF_SLUG.get(str(c), c))}" alt="" onerror="this.remove()">'
        summary.append(f"""<tr><td class="l"><a href="#ct-{esc(c)}" class="clink">{clogo} {esc(info0.get('conf_name', ''))}</a>{vb}</td>
<td class="team">{logo(fav[0], 18)}{poll_rank(v, fav[0])}<span class="nm">{esc(team_name(v, fav[0]))}</span></td><td {heat(sim[fav[0]]['ct'] * 100)}>{pct(sim[fav[0]]['ct'] * 100, sure=clinched(sim[fav[0]]))}</td>
<td class="team">{logo(fav[1], 18)}{poll_rank(v, fav[1])}<span class="nm">{esc(team_name(v, fav[1]))}</span></td><td>{pct(sim[fav[1]]['ct'] * 100)}</td>
<td>{n_in} of {len(mem)}</td></tr>""")
        rows = []
        for t in ranked:
            st = sim[t]
            tr = st["treach"]
            if tr[0] < 0.005 and st["ct"] < 0.0005:
                continue
            ts = st["tseed"]
            q = tr[0]
            avg_sd = sum(i * p for i, p in enumerate(ts)) / q if q else None
            cells = "".join(f'<td {heat(tr[k] * 100)}>{pct(tr[k] * 100)}</td>' for k in range(1, n_rounds))
            note = ""
            if t in inel:
                note = ' <span class="inel" title="Not eligible for the NCAA tournament: if they win, the automatic bid goes to the highest-seeded eligible team">no NCAA bid</span>'
            rows.append(f"""<tr><td class="team">{logo(t)}{poll_rank(v, t)}<span class="nm">{esc(team_name(v, t))}</span>{note}</td>
<td>{st['now_cw']}-{st['now_cl']}</td><td>{'&ndash;' if avg_sd is None else f'{avg_sd:.1f}'}</td><td {heat(q * 100)}>{pct(q * 100)}</td>{cells}
<td {heat(st['ct'] * 100)}><b>{pct(st['ct'] * 100, sure=clinched(st))}</b></td>{f"<td>{pct(st['auto'] * 100, sure=clinched(st))}</td>" if show_auto else ""}</tr>""")
        out_n = len(mem) - len(rows)
        more = f'<div class="quiet">{out_n} more team{"s" if out_n != 1 else ""} with under 1% to make the tournament.</div>' if out_n else ""
        heads = "".join(f"<th>{lab}</th>" for lab in labels)
        blocks.append(f"""<div class="ccard" id="ct-{esc(c)}"><div class="chead"><b>{clogo} {esc(info0.get('conf_name', ''))} Tournament{vb}</b><span>{n_in} of {len(mem)} teams</span></div>
{place_line(wd)}<div class="cfmt">{esc(wd["fmt"] + " (" + wd["src"] + ")") if wd else esc(f.get('src', ''))}{badge}</div>
{render_ct_bracket(v, f, mem, n_in, wd)}
<details class="ctodds"><summary>Round-by-round odds</summary>
<table class="ctab"><thead><tr><th class="l">Team</th><th>Conf now</th><th title="Average tournament seed when in">Avg seed</th><th title="Qualifies for the tournament">In</th>{heads}<th title="Wins the tournament">Champion</th>{'<th title="Gets the automatic NCAA bid (the highest-seeded eligible team gets it if a school with no NCAA bid wins)">Auto bid</th>' if show_auto else ''}</tr></thead>
<tbody>{''.join(rows)}</tbody></table>{more}</details></div>""")
    return f"""<div class="title-row"><h2>Conference tournaments</h2></div>
<p class="note">Every conference tournament played {v['n']:,} times in its 2027 format, after the rest of the regular season is simulated (so the seeds are still open). Columns are each team's chance to still be alive at that round &mdash; byes count as alive &mdash; and to win it all. The champion gets the automatic NCAA bid; an "Auto bid" column appears only in conferences with a school not yet eligible for the NCAA tournament, whose bid would go to the highest-seeded eligible team. The mock bracket is drawn from the same simulations: teams are seeded by their average simulated seed, and at each junction the team that wins that round more often in the simulations advances (the percent = that team&rsquo;s chance to win that round, counted from today; byes join where they enter). The gold Champion box is the team that wins the tournament most often, the same team that gets the conference&rsquo;s automatic bid in the Mock Bracket (when it is eligible for the NCAA tournament). Open &ldquo;Round-by-round odds&rdquo; under any bracket for every team&rsquo;s chances. Real results are locked in once the tournaments start in March. Strongest conferences first; click a conference to jump to it.</p>
<table class="lop ctsum"><thead><tr><th class="l">Conference</th><th class="l">Favorite</th><th>Win</th><th class="l">Next</th><th>Win</th><th>Field</th></tr></thead><tbody>{''.join(summary)}</tbody></table>
<div class="cgrid ct1" style="margin-top:16px">{''.join(blocks)}</div>"""


def wab_cell(v, t):
    w = v.get("resume", {}).get("wab", {}).get(t)
    return "&ndash;" if w is None else f"{w:+.2f}"


def sor_cell(v, t):
    r = v.get("resume", {}).get("sor_rank", {}).get(t)
    return "&ndash;" if r is None else str(r)


def resume_note(v):
    r = v.get("resume") or {}
    return (f" WAB = wins above bubble: each Division I win counts 1 minus the chance a bubble team "
            f"(rating {r.get('bubble', 0):+.1f}, the mock bracket's last four in and first four out) would have won "
            f"the same game at the same site; a loss counts minus that chance. SOR = strength of record rank: how hard "
            f"the record is for a typical top-25 team (rating {r.get('top25', 0):+.1f}) to match against the same "
            f"schedule (1 = hardest). Both are on the committee's list of metrics; ours come from these ratings, so "
            f"they won't match ESPN's or the NCAA's exactly.")


# ---------- Track Record ----------
# Every game's last pregame win chance is logged, then graded once it's final.
TRACK_BUCKETS = [(50, 60), (60, 70), (70, 80), (80, 90), (90, 101)]


def log_picks(rows, path):
    """rows: [{id, date, home, away, hn, an, p (pregame home chance or None), final ((hs, as) or None)}]."""
    try:
        log = load_json(path, {})
        changed = False
        for r in rows:
            k = str(r["id"])
            e = log.get(k)
            if r["p"] is not None and r["final"] is None:
                new = {"date": r["date"], "home": r["home"], "away": r["away"], "hn": r["hn"], "an": r["an"], "p": round(r["p"], 4)}
                if e != new:
                    log[k] = new
                    changed = True
            elif e is not None and r["final"] is not None and "hs" not in e:
                e["hs"], e["as"] = r["final"]
                changed = True
        if changed:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(log), encoding="utf-8")
    except Exception:
        traceback.print_exc()


def render_track(v, path, since_note):
    log = load_json(path, {})
    done = sorted((e for e in log.values() if "hs" in e and e["hs"] != e["as"]), key=lambda e: e["date"] or "")
    pending = sum(1 for e in log.values() if "hs" not in e)
    head = '<div class="title-row"><h2>Track Record</h2></div>'
    note = (f'<p class="note">Every game&rsquo;s last pregame win chance from this model (betting lines where it uses them), '
            f'graded once the game is final. {since_note} {pending} game{"s" if pending != 1 else ""} logged and waiting on a result.</p>')
    if not done:
        return head + note + '<p class="quiet">No graded games yet: check back after the next games go final.</p>'
    fav_p = lambda e: max(e["p"], 1.0 - e["p"])
    fav_won = lambda e: (e["hs"] > e["as"]) == (e["p"] >= 0.5)
    n = len(done)
    hits = sum(fav_won(e) for e in done)
    exp = sum(fav_p(e) for e in done)
    brier = sum((e["p"] - (1.0 if e["hs"] > e["as"] else 0.0)) ** 2 for e in done) / n
    tiles = [("Games graded", str(n)), ("Favorite won", f"{hits}&ndash;{n - hits}"), ("Hit rate", f"{100.0 * hits / n:.0f}%"),
             ("Expected", f"{100.0 * exp / n:.0f}%"), ("Brier score", f"{brier:.3f}")]
    tiles_html = "".join(f'<div class="mttile"><div class="mtv">{val}</div><div class="mtl">{lab}</div></div>' for lab, val in tiles)
    rows = []
    for lo, hi in TRACK_BUCKETS:
        b = [e for e in done if lo <= 100.0 * fav_p(e) < hi]
        if not b:
            rows.append(f'<tr><td class="l">{lo}&ndash;{min(hi, 100)}%</td><td class="num">0</td><td class="num">&ndash;</td><td class="num">&ndash;</td><td class="num">&ndash;</td></tr>')
            continue
        w = sum(fav_won(e) for e in b)
        e_ = sum(fav_p(e) for e in b)
        diff = 100.0 * (w - e_) / len(b)
        rows.append(f'<tr><td class="l">{lo}&ndash;{min(hi, 100)}%</td><td class="num">{len(b)}</td><td class="num">{100.0 * e_ / len(b):.0f}%</td>'
                    f'<td class="num"><b>{100.0 * w / len(b):.0f}%</b></td><td class="num {"up" if diff >= 0 else "down"}">{"+" if diff >= 0 else "&minus;"}{abs(diff):.0f}</td></tr>')
    calib = ('<table class="mtsched"><thead><tr><th class="l">Favorite&rsquo;s chance</th><th>Games</th><th>Expected</th><th>Actual</th><th>Diff</th></tr></thead>'
             f'<tbody>{"".join(rows)}</tbody></table>')
    recent = []
    for e in reversed(done[-30:]):
        fav_home = e["p"] >= 0.5
        fav = e["hn"] if fav_home else e["an"]
        ok = fav_won(e)
        recent.append(f'<tr><td class="l">{esc(track_day(e["date"]))}</td><td class="l">{esc(e["an"])} {e["as"]} at {esc(e["hn"])} {e["hs"]}</td>'
                      f'<td class="l">{esc(fav)} {100.0 * fav_p(e):.0f}%</td><td class="num {"up" if ok else "down"}">{"&#10003;" if ok else "&#10007;"}</td></tr>')
    recent_html = ('<table class="mtsched"><thead><tr><th class="l">Date</th><th class="l">Final</th><th class="l">Our favorite</th><th>Right?</th></tr></thead>'
                   f'<tbody>{"".join(recent)}</tbody></table>')
    return f"""{head}{note}<div class="mttiles">{tiles_html}</div>
<h3 class="lop-h">Calibration</h3>
<p class="note">Games grouped by how sure the model was. A well-calibrated model&rsquo;s 70% favorites win about 70% of the time, so Actual should track Expected; small groups bounce around. Brier score: 0 is perfect, 0.250 is a coin flip on every game.</p>
{calib}
<h3 class="lop-h">Latest results</h3>
{recent_html}"""


def track_day(d):
    try:
        return datetime.fromisoformat((d or "").replace("Z", "+00:00")).astimezone().strftime("%a %m/%d").replace(" 0", " ").replace("/0", "/")
    except Exception:
        return d or ""


def pick_rows(v, games):
    p = {s["game"]["id"]: s["p_home"] / 100.0 for s in v["swings"] if s["game"]["st"] == "pre"}
    out = []
    for x in games:
        if x["id"] not in p and x["st"] != "post":
            continue
        hid, aid = M.side_ids(x)
        out.append({"id": x["id"], "date": x["date"], "home": hid, "away": aid, "hn": team_name(v, hid, x.get("hn")), "an": team_name(v, aid, x.get("an")),
                    "p": p.get(x["id"]), "final": (x["hs"], x["as"]) if x["st"] == "post" else None})
    return out


def render_trackrecord(v):
    return render_track(v, ROOT / "data" / f"picks_{v['g']}.json", "Logging began Dec 5, 2026.")


def render_power(v):
    rows = []
    for i, t in enumerate(v["power"]):
        info, s = v["teams"][t], v["sim"][t]
        sos = v["sos"].get(t)
        rows.append(f"""<tr><td class="rk">{i + 1}</td><td class="team">{logo(t)}{poll_rank(v, t)}<span class="nm">{esc(info['short'])}</span></td>
<td class="l cf">{esc(info['conf_abbr'])}</td><td>{s['now_w']}-{s['now_l']}</td>
<td class="num"><b>{v['ratings'].get(t, 0):+.1f}</b></td><td class="num">{'&ndash;' if sos is None else f'{sos:+.1f}'}</td>
<td class="num">{wab_cell(v, t)}</td><td class="num">{sor_cell(v, t)}</td>
<td>{s['w']:.1f}-{s['l']:.1f}</td><td {heat(s['make'] * 100)}>{pct(s['make'] * 100, sure=clinched(s))}</td><td>{v['gp'].get(t, 0)}</td>{roster_cell(v, t)}</tr>""")
    p = PARAMS[v["g"]]
    return f"""<div class="title-row"><h2>Power ratings</h2></div>
<p class="note">Points per game better (+) or worse than an average Division I team on a neutral floor. A blend: 65% efficiency rating (points per 100 possessions on offense and defense from ESPN box scores, at the average pace) and 35% scoring-margin rating (margins capped at {p.cap:g} points). Both start from last season's final ratings, which count as only a couple of games, so this season takes over quickly. Home edge: {v['hca']:+.1f} points. SOS = average rating of opponents played so far (all non-D1 teams share one rating, {v['ratings'].get(M.NON_D1, 0):+.1f}). Numbers before names are the AP poll. Roster = what the starting rating knew about this season's team: share of last season's production back (graduates, transfers out and pros count as lost) &middot; production the incoming transfers had last season, as a share of the team's own &middot; freshman recruiting value ({"ESPN 100" if v["g"] == "m" else "ESPN SCNext 100"}; No. 1 recruit = 1.0, No. 100 = 0.01). Hover a Roster cell for details.{resume_note(v)}</p>
<table class="power"><thead><tr><th>#</th><th class="l">Team</th><th class="l">Conf</th><th>Rec</th><th>Rating</th><th>SOS</th><th title="Wins above bubble">WAB</th><th title="Strength of record rank">SOR</th><th>Proj</th><th>NCAA</th><th>GP</th><th title="Production back &middot; transfers in &middot; recruits">Roster</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>"""


def quad_cell(v, t, i, strong=False):
    w, l = v.get("quads", {}).get(t, [[0, 0]] * 4)[i]
    if w + l == 0:
        return '<td class="zero">&ndash;</td>'
    return f'<td>{"<b>" if strong else ""}{w}-{l}{"</b>" if strong else ""}</td>'


def render_sheets(v):
    """Team sheets: every team by NET with its quadrant records, like the
    committee's nitty-gritty sheet."""
    net, quads, line = v.get("net", {}), v.get("quads", {}), v["bracket"]["line_of"]
    star = "" if v.get("net_through") else "*"
    rank_of = {t: i + 1 for i, t in enumerate(v["power"])}
    rows = []
    for t in sorted(net, key=net.get):
        info, s = v["teams"][t], v["sim"][t]
        q = quads.get(t, [[0, 0]] * 4)
        cls = ' class="in-field"' if t in line else ""
        rows.append(f"""<tr{cls}><td class="rk">{net[t]}</td><td class="team">{logo(t)}<span class="nm">{esc(info['short'])}</span></td>
<td class="l cf">{esc(info['conf_abbr'])}</td><td>{s['now_w']}-{s['now_l']}</td>{quad_cell(v, t, 0, True)}{quad_cell(v, t, 1)}
<td>{q[0][0] + q[1][0]}-{q[0][1] + q[1][1]}</td>{quad_cell(v, t, 2)}{quad_cell(v, t, 3)}
<td class="num">{wab_cell(v, t)}</td><td class="num">{sor_cell(v, t)}</td><td class="num">{rank_of.get(t, "&ndash;")}</td><td><b>{line.get(t, "&ndash;")}</b></td></tr>""")
    if v.get("net_through"):
        src = f"NET = the NCAA's NET through games of {v['net_through'].strftime('%b')} {v['net_through'].day} (ncaa.com, updated each morning, re-checked every 30 minutes)."
    else:
        src = ("NET* = our stand-in until the NCAA publishes this season's first NET (usually early December), then the real one "
               "replaces it automatically. The stand-in ranks teams by our efficiency rating (90%) and wins above bubble (10%); "
               "built that way it came within about 2 spots of the NCAA's final 2025-26 NET for top-100 teams.")
    cut = N.QUADS[v["g"]]
    rng = lambda site, q: f"{1 if q == 0 else cut[site][q - 1] + 1}&ndash;{cut[site][q]}"
    qtxt = ("Quadrants grade each Division I game by the opponent's NET rank and the site: "
            + "; ".join(f"Quad {q + 1} = home {rng('home', q)}, neutral {rng('neutral', q)}, away {rng('away', q)}" for q in range(3))
            + "; Quad 4 = the rest. Non-Division I games don't count.")
    return f"""<div class="title-row"><h2>Team sheets{net_tag(v)}</h2></div>
<p class="note">Every team by NET, like the committee's team sheets. {src} {qtxt} Rows shaded = in the mock bracket; Seed = its seed line there. Power = our power-rating rank.{resume_note(v)}</p>
<table class="power"><thead><tr><th>NET{star}</th><th class="l">Team</th><th class="l">Conf</th><th>Rec</th><th>Q1</th><th>Q2</th><th>Q1+2</th><th>Q3</th><th>Q4</th><th title="Wins above bubble">WAB</th><th title="Strength of record rank">SOR</th><th>Power</th><th>Seed</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table>"""

# ---------- page shell ----------

CSS = """
:root { --bg:#ffffff; --panel:#f4f5f7; --border:#dde1e6; --text:#000; --muted:#5f6b7a; --accent:#c2410c; }
:root[data-theme="dark"] { --bg:#0b0d10; --panel:#14171c; --border:#24282f; --text:#e8e8e8; --muted:#8a8f98; --accent:#fb923c; }
* { box-sizing:border-box; }
body { margin:0; padding:12px 20px 40px; background:var(--bg); color:var(--text); font-family:-apple-system,Segoe UI,Roboto,Arial,sans-serif; }
header { display:flex; align-items:center; justify-content:space-between; gap:8px; margin-bottom:10px; }
h1 { font-size:22px; margin:0; letter-spacing:.02em; } h1 span { color:var(--accent); }
h2 { font-size:18px; margin:0; } h3 { font-size:12px; letter-spacing:.06em; text-transform:uppercase; color:var(--muted); margin:0 0 6px; }
.meta { color:var(--muted); font-size:13px; margin-bottom:12px; }
.btn { background:var(--panel); color:var(--muted); border:1px solid var(--border); padding:3px 10px; border-radius:6px; font-size:14px; cursor:pointer; text-decoration:none; }
.btn.on { color:#000; background:var(--accent); border-color:var(--accent); font-weight:700; }
.hdr-r { display:flex; gap:6px; }
.page-nav { display:flex; gap:4px; margin-bottom:10px; border-bottom:1px solid var(--border); flex-wrap:wrap; }
.page-nav a { padding:6px 14px; font-size:14px; font-weight:600; color:var(--muted); text-decoration:none; border-bottom:2px solid transparent; margin-bottom:-1px; }
.page-nav a.active { color:var(--text); border-bottom-color:var(--accent); }
.mtsched { border-collapse:collapse; font-size:13px; min-width:420px; } .mtsched td, .mtsched th { padding:4px 10px; border-bottom:1px solid var(--border); }
.mtsched th { color:var(--muted); font-size:11.5px; text-transform:uppercase; } .mtsched .l { text-align:left; } .mtsched tr.done td { color:var(--muted); }
.mtsched .wc { padding:1px 6px; border-radius:4px; }
.mtsched td .logo { vertical-align:middle; margin:0 4px; }
.title-row { display:flex; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap; margin:8px 0 4px; }
.note { color:var(--muted); font-size:13px; margin:2px 0 12px; }
.nettag { display:inline-block; margin-left:10px; padding:2px 8px; border-radius:6px; border:1px solid var(--accent); color:var(--accent); font-size:12px; font-weight:600; vertical-align:middle; }
.nettag.stand { border-color:var(--border); color:var(--muted); }
.seg { display:inline-flex; border:1px solid var(--border); border-radius:8px; overflow:hidden; }
.seg a { padding:5px 12px; font-size:13px; font-weight:600; color:var(--muted); text-decoration:none; }
.seg a.on { background:var(--accent); color:#000; }
table { border-collapse:collapse; width:100%; font-size:14px; }
th { color:var(--muted); font-size:11.5px; text-transform:uppercase; letter-spacing:.04em; padding:4px 6px; border-bottom:2px solid var(--border); text-align:right; white-space:nowrap; }
th.l, td.l { text-align:left; }
td { padding:4px 6px; border-bottom:1px solid var(--border); text-align:right; white-space:nowrap; font-variant-numeric:tabular-nums; }
td.team { text-align:left; display:flex; align-items:center; gap:7px; font-weight:600; }
td.rk { font-weight:800; width:28px; }
.logo { width:20px; height:20px; object-fit:contain; flex:none; display:inline-block; }
.cf { color:var(--muted); font-weight:400; font-size:12px; }
.netc { color:var(--muted); font-variant-numeric:tabular-nums; }
.zero { color:var(--muted); opacity:.5; }
tr.in-field td { background:rgba(251,146,60,.09); }
tr.sep td { text-align:left; color:var(--muted); font-size:11.5px; text-transform:uppercase; letter-spacing:.05em; padding-top:12px; border-bottom:2px dashed var(--border); }
.up { color:#16a34a; font-weight:700; } .down { color:#dc2626; font-weight:700; }
table.odds { max-width:1150px; } table.power { max-width:950px; }
.ggrid { display:grid; grid-template-columns:repeat(3,1fr); gap:14px; }
@media (max-width:1250px) { .ggrid { grid-template-columns:repeat(2,1fr); } } @media (max-width:800px) { .ggrid { grid-template-columns:1fr; } }
.gcard { background:var(--panel); border:1px solid var(--border); border-radius:10px; padding:10px 12px; }
.gcard.live-card { border:2px solid #16a34a; box-shadow:0 0 0 1px rgba(22,163,74,.35); }
.imp { border-radius:4px; padding:0 6px; font-weight:800; font-size:12px; white-space:nowrap; }
.t-brnz { background:#8c4a22; color:#fff; } .t-silv { background:#c9ced6; color:#111; }
.t-gold { background:#ffc928; color:#000; }
.t-plat { background:linear-gradient(135deg,#f2fdff,#7fd8ff); color:#002a3a; box-shadow:0 0 6px rgba(127,216,255,.8); }
.gtop { display:flex; gap:8px; font-size:12px; color:var(--muted); font-weight:600; align-items:center; min-width:0; } .gtop .spread { margin-left:auto; white-space:nowrap; }
.dtag { font-size:10.5px; border:1px solid var(--border); border-radius:4px; padding:0 5px; max-width:200px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.gteams { display:grid; grid-template-columns:1fr auto 1fr; align-items:center; gap:6px; font-weight:700; font-size:15px; margin:8px 0 6px; }
.gteams > span:first-child { justify-content:flex-start; min-width:0; } .gteams > .home { justify-content:flex-end; min-width:0; }
.gteams span { display:flex; align-items:center; gap:6px; } .score { font-size:18px; }
.gteams .tn { display:flex; flex-direction:column; align-items:flex-start; gap:0; line-height:1.15; }
.gteams .home .tn { align-items:flex-end; }
.trec { font-size:11px; font-weight:600; color:var(--muted); }
.gteams .tline { gap:0; }
.mrk { white-space:nowrap; }
.prk { display:inline-flex; align-items:center; justify-content:center; min-width:22px; height:18px; padding:0 4px; border-radius:5px; background:var(--accent); color:#000; font-weight:800; font-size:11px; margin-right:4px; flex:none; }
.clogo { height:18px; width:auto; vertical-align:middle; background:#fff; border-radius:4px; padding:1px 3px; }
.gteams .score { flex-direction:column; justify-content:center; gap:3px; flex:none; }
.cbadge { height:30px; width:auto; max-width:64px; object-fit:contain; background:#fff; border-radius:8px; padding:4px 6px; box-shadow:0 0 0 1px rgba(0,0,0,.12); }
.score.has-badge b { line-height:1; } .score.has-badge:has(b) .cbadge { height:22px; padding:3px 5px; border-radius:6px; }

.wpbar { display:flex; height:7px; border-radius:4px; overflow:hidden; }
.wplab { display:flex; justify-content:space-between; font-size:11px; color:var(--muted); margin:2px 0 8px; }
.delta { display:grid; grid-template-columns:18px 1fr 58px 104px 104px; align-items:center; gap:6px; font-size:13px; padding:2px 0; }
.delta .nm { font-weight:600; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; display:flex; align-items:center; } .delta .now { color:var(--muted); font-size:12px; text-align:right; }
.delta.noise { opacity:.38; }
.delta.kicked { grid-template-columns:18px 1fr 80px 96px 96px; } .delta.kicked .now { white-space:nowrap; } .khead { font-size:11px; color:var(--muted); padding:0 0 2px 24px; }
.t4head { margin-top:6px; padding-top:4px; border-top:1px dashed var(--border); }
.delta .kick, .fmove .kick { color:var(--muted); font-size:12px; text-align:right; }
.fmove.noise { opacity:.38; }
.fmove { display:grid; grid-template-columns:18px 1fr 44px 14px 44px 36px 64px; align-items:center; gap:6px; font-size:13px; padding:2px 0; }
.fmove .nm { font-weight:600; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; display:flex; align-items:center; }
.fmove .now { text-align:right; font-weight:600; } .fmove .arr { color:var(--muted); text-align:center; } .fmove .up, .fmove .down { text-align:right; }
.delta .out { font-size:12px; text-align:right; font-variant-numeric:tabular-nums; }
.quiet { color:var(--muted); font-size:12.5px; font-style:italic; }
.live { color:#ef4444; display:inline-flex; align-items:center; gap:5px; }
.blip { width:8px; height:8px; border-radius:50%; background:#ef4444; animation:pulse 1.6s infinite; }
@keyframes pulse { 0% { box-shadow:0 0 0 0 rgba(239,68,68,.55);} 70% { box-shadow:0 0 0 7px rgba(239,68,68,0);} 100% { box-shadow:0 0 0 0 rgba(239,68,68,0);} }
.lop-h { margin-top:26px; } table.lop { max-width:900px; } table.lop td.l { text-align:left; color:var(--muted); } table.lop td.c { text-align:center; color:var(--muted); }
.cgrid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:16px; } @media (max-width:1300px) { .cgrid { grid-template-columns:1fr; } }
.ccard { background:var(--panel); border:1px solid var(--border); border-radius:10px; padding:10px 12px; min-width:0; overflow-x:auto; }
.chead { display:flex; justify-content:space-between; align-items:center; margin-bottom:6px; } .chead b { font-size:15px; display:flex; align-items:center; gap:7px; } .chead > span { color:var(--muted); font-size:12px; }
table.ctab { font-size:13px; }
table.ctab th { white-space:normal; letter-spacing:.02em; padding:4px 4px; vertical-align:bottom; }
table.ctab td { padding:4px 4px; }
.assumed { font-size:10.5px; border:1px solid var(--accent); color:var(--accent); border-radius:4px; padding:0 4px; margin-left:4px; }
.cfmt { color:var(--muted); font-size:12px; margin:-2px 0 6px; }
.tbnote { margin-top:-4px; font-style:italic; }
.tbs { font-size:10.5px; border:1px solid var(--muted); color:var(--muted); border-radius:4px; padding:0 4px; margin-left:2px; white-space:nowrap; font-style:normal; }
.tbs-official { border-color:#15803d; color:#15803d; }
.verified { font-size:11px; font-weight:700; background:#16a34a; color:#fff; border-radius:4px; padding:1px 6px; margin-left:8px; vertical-align:2px; white-space:nowrap; }
:root[data-theme="dark"] .tbs-official { border-color:#4ade80; color:#4ade80; }
.tbs-old, .tbs-none { border-color:var(--accent); color:var(--accent); }
.bracket { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:14px; } @media (max-width:1300px) { .bracket { grid-template-columns:repeat(2,minmax(0,1fr)); } } @media (max-width:750px) { .bracket { grid-template-columns:1fr; } }
.region { min-width:0; background:var(--panel); border:1px solid var(--border); border-radius:10px; padding:10px 10px 4px; }
.bgame { border:1px solid var(--border); border-radius:7px; margin-bottom:7px; background:var(--bg); }
.podsite { color:var(--muted); font-size:11px; text-transform:uppercase; letter-spacing:.04em; margin:8px 0 3px 2px; }
.podsite:empty { display:none; }
.bgame > .bt:first-child { border-bottom:1px solid var(--border); }
.bt { display:flex; align-items:center; gap:6px; padding:3px 7px; font-size:13px; min-width:0; }
.bt .nm { font-weight:600; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; display:flex; align-items:center; flex:1; min-width:0; }
.bt .rec { color:var(--muted); font-size:11px; white-space:nowrap; flex:none; width:28px; text-align:right; font-variant-numeric:tabular-nums; }
.odds-wrap { display:flex; gap:16px; align-items:flex-start; } .odds-main { flex:1; min-width:0; overflow-x:auto; }
.top16 { flex:none; width:290px; position:sticky; top:calc(var(--tb, 0px) + 10px); background:var(--panel); border:1px solid var(--border); border-radius:10px; padding:10px 10px 2px; }
.t16g { display:grid; grid-template-columns:1fr 1fr; gap:8px; } .t16r h4 { margin:0 0 4px; font-size:10.5px; letter-spacing:.04em; text-transform:uppercase; color:var(--muted); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.t16 { display:flex; align-items:center; gap:4px; font-size:12px; padding:2px 0; border-bottom:1px solid var(--border); min-width:0; } .t16:last-child { border-bottom:0; }
.t16 .sd { width:10px; flex:none; } .t16 .nm { font-weight:600; flex:1; min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
@media (max-width:1350px) { .odds-wrap { flex-direction:column; } .top16 { width:100%; position:static; } .t16g { grid-template-columns:repeat(4,1fr); } }
.bt .tg { flex:none; width:116px; display:flex; align-items:center; gap:4px; }
.bt .tq { flex:none; width:54px; display:flex; overflow:hidden; } .bt .tq .aq { letter-spacing:-.02em; } .bt .td { flex:none; width:24px; display:flex; }
.bt .tg .szn { flex:none; width:32px; margin-left:0; overflow:hidden; }
.sd { width:18px; text-align:right; font-weight:800; color:var(--muted); flex:none; }
.aq { font-size:9.5px; font-weight:800; border-radius:3px; padding:0 3px; background:var(--border); color:var(--text); text-transform:uppercase; white-space:nowrap; }
.aq.aq-auto { background:linear-gradient(135deg,#fbfcfd,#d3d9df 55%,#eef1f4); color:#1f2933; box-shadow:inset 0 0 0 1px #a9b3bd; }
.aq.aq-at { background:linear-gradient(135deg,#eaa77c,#c97a4b); color:#111; box-shadow:inset 0 0 0 1px #9a5530; }
.mv { font-size:10.5px; font-weight:800; white-space:nowrap; }
.szn { font-size:10px; color:var(--muted); white-space:nowrap; margin-left:4px; font-weight:600; } .mv.new { background:#16a34a; color:#fff; border-radius:3px; padding:0 4px; }
.orpair { padding:0 7px; } .orpair > .sd { display:flex; flex-direction:column; align-items:flex-end; line-height:1.1; }
.orteams { flex:1; min-width:0; } .orteams .bt { padding:2px 0; } .orteams .bt + .bt { border-top:1px dashed var(--border); }
.ortag { font-size:8.5px; font-weight:800; color:var(--accent); }
.blists { display:grid; grid-template-columns:repeat(5,1fr); gap:14px; margin-top:16px; } @media (max-width:1100px) { .blists { grid-template-columns:repeat(2,1fr); } }
.blist { background:var(--panel); border:1px solid var(--border); border-radius:10px; padding:8px 10px; }
.blist ul { list-style:none; margin:0; padding:0; } .blist li { display:flex; align-items:center; gap:6px; font-size:13px; padding:2px 0; }
.blist .nm { font-weight:600; flex:1; display:flex; align-items:center; } .blist .rec { color:var(--muted); font-size:11.5px; }
.orgrid { display:grid; grid-template-columns:repeat(4,1fr); gap:10px; } @media (max-width:1100px) { .orgrid { grid-template-columns:repeat(2,1fr); } }
.orgame { background:var(--panel); border:1px solid var(--border); border-radius:8px; padding:6px 8px; } .orgame .cf { display:block; margin-bottom:2px; }
.schips { display:flex; flex-wrap:wrap; gap:5px; align-items:center; margin:0 0 8px; font-size:12px; }
.schip { display:inline-flex; align-items:center; gap:3px; border:1px solid var(--border); border-radius:5px; padding:1px 5px; background:var(--bg); font-weight:600; }
.schip b { color:var(--accent); }
.inel { font-size:10px; font-weight:700; color:#dc2626; border:1px solid #dc2626; border-radius:3px; padding:0 3px; margin-left:4px; white-space:nowrap; }
table.ctsum { max-width:900px; } table.ctsum td.team { font-weight:600; } .clink { color:var(--text); text-decoration:none; display:inline-flex; align-items:center; gap:6px; font-weight:600; }
.ccard { scroll-margin-top:calc(var(--tb, 0px) + 10px); }
.ctbr { overflow-x:auto; padding:8px 0 4px; }
.ctg { position:relative; }
.rhead { position:relative; height:34px; margin:2px 0 2px; } .rhead.slim { height:20px; }
.rh { position:absolute; top:0; text-align:center; border-bottom:1px solid var(--border); padding-bottom:3px; }
.rh b { display:block; font-size:11px; text-transform:uppercase; letter-spacing:.05em; color:var(--text); white-space:nowrap; }
.rh span { display:block; font-size:11px; color:var(--muted); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.csite { font-size:12.5px; font-weight:600; margin:2px 0; }
.ctlines { position:absolute; left:0; top:0; fill:none; stroke:var(--muted); stroke-width:1; }
.ctt { position:absolute; box-sizing:border-box; height:24px; display:flex; align-items:center; gap:4px; border:1px solid var(--border); border-radius:5px; background:var(--bg); padding:0 6px; font-size:12.5px; white-space:nowrap; overflow:hidden; }
.ctt .nm { overflow:hidden; text-overflow:ellipsis; min-width:0; } .ctbr.deep .ctt { font-size:12px; gap:3px; padding:0 5px; }
.ctt .sd { font-size:11px; color:var(--muted); min-width:14px; text-align:right; } .ctt .nm { font-weight:600; }
.ctt .cp { margin-left:auto; padding-left:6px; font-size:11px; color:var(--muted); font-weight:600; }
.ctt.champ { border-color:#ca8a04; border-width:2px; } .ctlab { position:absolute; white-space:nowrap; font-size:10.5px; color:var(--muted); text-transform:uppercase; letter-spacing:.04em; }
.cgrid.ct1 { grid-template-columns:1fr; }
.ctodds { margin-top:6px; } .ctodds summary { cursor:pointer; color:var(--muted); font-size:12.5px; padding:4px 0; }
.tsearch { display:flex; align-items:center; gap:8px; flex:1; justify-content:flex-end; }
.tsearch input, .mtsel { background:var(--panel); color:var(--text); border:1px solid var(--border); border-radius:8px; padding:6px 10px; font-size:13.5px; width:240px; max-width:100%; }
.tsearch input:focus, .mtsel:focus { outline:none; border-color:var(--accent); }
.tsmsg { color:var(--muted); font-size:12px; white-space:nowrap; } .tsnone { margin:6px 0 12px; }
.gcard.found { border-color:var(--accent); box-shadow:0 0 0 1px var(--accent); }
.mthead { display:flex; align-items:center; gap:12px; margin:10px 0; } .mtname { font-size:20px; font-weight:800; display:flex; align-items:center; }
.mttiles { display:grid; grid-template-columns:repeat(6,1fr); gap:10px; margin:0 0 12px; } @media (max-width:900px) { .mttiles { grid-template-columns:repeat(3,1fr); } }
.mttile { background:var(--panel); border:1px solid var(--border); border-radius:10px; padding:8px 10px; } .mtv { font-size:20px; font-weight:800; } .mtl { color:var(--muted); font-size:11.5px; text-transform:uppercase; letter-spacing:.04em; }
.mtgame { background:var(--panel); border:1px solid var(--border); border-radius:10px; padding:8px 12px; display:flex; align-items:center; gap:6px; flex-wrap:wrap; font-size:14px; }
.mtlist { display:flex; flex-direction:column; gap:8px; }
.mtrow { background:var(--panel); border:1px solid var(--border); border-radius:10px; padding:8px 12px; display:grid; grid-template-columns:minmax(0,1.6fr) 150px minmax(0,1.6fr); gap:10px; align-items:center; font-size:13px; }
.mtrow.own { border-left:4px solid var(--accent); } .mtrow.live-row { border-color:#16a34a; } .mtrow.noise { opacity:.6; }
.mtm, .mtroot { display:flex; align-items:center; gap:4px; flex-wrap:wrap; } .mtouts { display:flex; flex-direction:column; gap:2px; font-variant-numeric:tabular-nums; }
.mto .up { color:#16a34a; font-weight:700; } .mto .down { color:#dc2626; }
@media (max-width:800px) { .mtrow { grid-template-columns:1fr; } }
footer { margin-top:30px; color:var(--muted); font-size:12px; }
.topbar { position:sticky; top:0; z-index:50; background:var(--bg); margin:-12px -20px 10px; padding:12px 20px 0; box-shadow:0 1px 0 var(--border); }
.topbar .meta { margin-bottom:0; padding-bottom:8px; }
@media (max-width:700px) { .topbar { margin:-10px -16px 10px; padding:10px 16px 0; } body { padding:10px 16px 30px; } table.odds, table.power, table.ctab { display:block; overflow-x:auto; } }
"""

PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><title>Hoops '27 Predictor &middot; {gname}</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>{css}</style></head>
<body>
<div class="topbar">
<header><h1>Hoops <span>'27</span> Predictor &middot; {gname}</h1>
<div class="hdr-r"><a class="btn {on_m}" href="{path}?g=m">Men's</a><a class="btn {on_w}" href="{path}?g=w">Women's</a><button class="btn" id="theme-toggle"></button></div></header>
<nav class="page-nav">
  <a href="/?g={g}" class="{a_odds}">Bracket Odds</a><a href="/bracket?g={g}" class="{a_bracket}">Mock Bracket</a><a href="/today?g={g}" class="{a_today}">Today</a><a href="/myteam?g={g}" class="{a_myteam}">My Team</a>
  <a href="/conf?g={g}" class="{a_conf}">Conference Races</a><a href="/tourneys?g={g}" class="{a_tourneys}">Conf Tournaments</a><a href="/power?g={g}" class="{a_power}">Power Ratings</a><a href="/sheets?g={g}" class="{a_sheets}">Team Sheets</a><a href="/track?g={g}" class="{a_track}">Track Record</a>
</nav>
<div class="meta">{meta} &middot; simulations run {updated} &middot; scores checked {checked} &middot; refreshing in <span id="countdown">{refresh}s</span> {error}</div>
</div>
<script>(function() {{ var tb = document.querySelector('.topbar');
  function setTb() {{ document.documentElement.style.setProperty('--tb', tb.offsetHeight + 'px'); }}
  setTb(); window.addEventListener('resize', setTb); }})();</script>
{body}
<footer>Data: ESPN (schedules, scores, conferences, lines, AP poll). Ratings tuned on every 2025&ndash;26 game. Rough in-house estimates, not official.</footer>
<script>
function applyTheme(t) {{ document.documentElement.setAttribute('data-theme', t);
  document.getElementById('theme-toggle').textContent = t === 'dark' ? 'Light' : 'Dark';
  try {{ localStorage.setItem('hoopsPredTheme', t); }} catch (e) {{}} }}
document.getElementById('theme-toggle').addEventListener('click', function() {{
  applyTheme((document.documentElement.getAttribute('data-theme') || 'light') === 'dark' ? 'light' : 'dark'); }});
var saved = null; try {{ saved = localStorage.getItem('hoopsPredTheme'); }} catch (e) {{}}
applyTheme(saved || 'dark');
(function() {{ var R = {refresh}; var el = document.getElementById('countdown'); var K = 'refreshAt';
  // one refresh time per app, kept in the browser, so changing tabs doesn't restart the count
  var at = 0; try {{ at = +localStorage.getItem(K) || 0; }} catch (e) {{}}
  var now = Date.now(); if (at <= now || at > now + R * 1000) {{ at = now + R * 1000; try {{ localStorage.setItem(K, at); }} catch (e) {{}} }}
  function tick() {{ var s = Math.max(0, Math.ceil((at - Date.now()) / 1000)); if (el) el.textContent = s + 's';
    if (s === 0) {{ try {{ localStorage.setItem(K, Date.now() + R * 1000); }} catch (e) {{}} location.reload(); }} }}
  tick(); setInterval(tick, 1000); }})();
</script></body></html>"""


FLASH_JS = r"""<style>
@keyframes hfUp { 0%, 65% { background:rgba(22,163,74,.65); color:#fff; } 100% { } }
@keyframes hfDn { 0%, 65% { background:rgba(220,38,38,.65); color:#fff; } 100% { } }
.hf-up { animation:hfUp 3s ease-out; } .hf-dn { animation:hfDn 3s ease-out; }
table.odds tr td.sl-up, .bt.sl-up { background:rgba(22,163,74,.20); box-shadow:inset 3px 0 0 #16a34a; }
table.odds tr td.sl-dn, .bt.sl-dn { background:rgba(220,38,38,.18); box-shadow:inset 3px 0 0 #dc2626; }
.movers { display:flex; flex-wrap:wrap; align-items:center; gap:3px 14px; font-size:13px; padding:5px 0 6px; border-top:1px solid var(--border); }
.movers b { white-space:nowrap; }
.movers a { font-weight:700; cursor:pointer; white-space:nowrap; text-decoration:none; }
.movers a.u { color:#16a34a; } .movers a.d { color:#dc2626; }
.movers .more, .movers .clr { color:var(--muted); cursor:pointer; font-size:12px; white-space:nowrap; }
.movers .clr { margin-left:auto; } .movers .quiet { color:var(--muted); }
.movers .extra { display:none; } .movers.open .extra { display:inline; }
</style>
<script>
(function() {
  // Quick flash: what moved since this page was last shown (about a minute ago).
  // Movers bar + lasting tint: what moved since the last Clear, kept across refreshes.
  // Bracket Odds tracks the chance of making the field; the mock bracket tracks seed lines.
  var q = new URLSearchParams(location.search), G = q.get('g') || 'm', ODDS = location.pathname === '/';
  var KEY = 'hoopsFlash:' + location.pathname + ':' + G, SEEN = 'hoopsSeen:' + location.pathname + ':' + G;
  var cur = {}, cells = {}, names = {}, marks = {};
  function tid(el) { var i = el.querySelector('img.logo'); if (!i) return null;
    var x = (i.getAttribute('src') || '').match(/\/(\d+)\.png/); return x ? x[1] : null; }
  function nm(el) { var n = el.querySelector('.nm'); if (!n) return '';
    return ((n.lastChild && n.lastChild.nodeType === 3) ? n.lastChild.textContent : n.textContent).trim(); }
  function add(id, k, val, el) { if (id == null || val == null || isNaN(val)) return; cur[id + '|' + k] = val; cells[id + '|' + k] = el; }
  function mark(id, el) { (marks[id] = marks[id] || []).push(el); }
  var tbl = document.querySelector('table.odds');
  if (tbl) {
    var hs = [].map.call(tbl.querySelectorAll('thead th'), function(t) { return t.textContent.trim(); });
    var mk = hs.indexOf('Make field');
    tbl.querySelectorAll('tbody tr').forEach(function(tr) {
      var id = tid(tr), td = tr.children; if (!id) return;
      if (mk >= 0 && td[mk]) add(id, 'make', parseFloat(td[mk].textContent.replace(/[<>]/g, '')), td[mk]);
      var rk = tr.querySelector('td.rk'); if (rk) add(id, 'rank', -parseFloat(rk.textContent), rk);
      names[id] = nm(tr);
      if (rk) mark(id, rk); var tm = tr.querySelector('td.team'); if (tm) mark(id, tm);
    });
  }
  document.querySelectorAll('.bt, .t16').forEach(function(b) {
    if (b.classList.contains('orpair')) return;
    var id = tid(b); if (!id) return;
    var sd = b.querySelector(':scope > .sd');
    if (!sd) { var p = b.closest('.orpair'); sd = p && p.querySelector(':scope > .sd'); }
    if (!sd) return;
    var t16 = b.classList.contains('t16');
    add(id, t16 ? 't16' : 'seed', -parseFloat(sd.textContent), b);
    if (!t16) { names[id] = names[id] || nm(b); if (!ODDS) mark(id, b); }
  });
  function load(k) { try { return JSON.parse(localStorage.getItem(k) || 'null'); } catch (e) { return null; } }
  function save(k, o) { try { localStorage.setItem(k, JSON.stringify(o)); } catch (e) {} }

  var prev = load(KEY);
  if (prev && prev.v) {
    Object.keys(cur).forEach(function(k) {
      if (!(k in prev.v)) { if (/\|(seed|t16)$/.test(k) && Object.keys(prev.v).some(function(x) { return /\|(seed|t16)$/.test(x); })) cells[k].classList.add('hf-up'); return; }
      var d = cur[k] - prev.v[k];
      if (Math.abs(d) >= 0.5) cells[k].classList.add(d > 0 ? 'hf-up' : 'hf-dn');
    });
  }
  save(KEY, { v: cur });

  var K = ODDS ? 'make' : 'seed';
  function snap() { var v = {}; Object.keys(cur).forEach(function(k) { if (k.slice(-K.length - 1) === '|' + K) v[k.split('|')[0]] = cur[k]; }); return v; }
  var now = snap(), seen = load(SEEN);
  if (!seen || !seen.v) { seen = { t: Date.now(), v: now, n: names }; save(SEEN, seen); }
  function esc(s) { return String(s).replace(/[&<>"]/g, function(c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  var movers = [];
  Object.keys(now).forEach(function(id) {
    var was = seen.v[id];
    if (ODDS) {
      var d = now[id] - (was == null ? 0 : was);
      if (Math.abs(d) >= 1) movers.push({ id: id, up: d > 0, size: Math.abs(d), txt: names[id] + ' ' + (d > 0 ? '+' : '') + Math.round(d) });
    } else if (was == null) {
      movers.push({ id: id, up: true, size: 20, txt: names[id] + ' new (' + (-now[id]) + ')' });
    } else if (now[id] !== was) {
      movers.push({ id: id, up: now[id] > was, size: Math.abs(now[id] - was), txt: names[id] + ' ' + (-was) + '&rarr;' + (-now[id]) });
    }
  });
  if (!ODDS) Object.keys(seen.v).forEach(function(id) {
    if (!(id in now)) movers.push({ id: null, up: false, size: 20, txt: ((seen.n || {})[id] || 'A team') + ' out (was ' + (-seen.v[id]) + ')' });
  });
  movers.sort(function(a, b) { return b.size - a.size; });
  movers.forEach(function(m) { if (m.id && marks[m.id]) marks[m.id].forEach(function(el) { el.classList.add(m.up ? 'sl-up' : 'sl-dn'); }); });

  var t = new Date(seen.t), td = new Date();
  var when = t.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  if (t.toDateString() !== td.toDateString()) when = t.toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' }) + ' ' + when;
  var what = ODDS ? 'chance of making the field, 1 point or more' : 'seed line';
  var SHOW = 10, bar = document.createElement('div'); bar.className = 'movers';
  var html = '<b title="Moves in the ' + what + ' since you last clicked Clear">Since ' + esc(when) + ':</b>';
  if (!movers.length) html += '<span class="quiet">no moves yet</span>';
  movers.forEach(function(m, i) {
    html += '<a class="' + (m.up ? 'u' : 'd') + (i >= SHOW ? ' extra' : '') + '" data-id="' + (m.id || '') + '">' + (m.up ? '&#9650; ' : '&#9660; ') + esc(m.txt).replace('&amp;rarr;', '&rarr;') + '</a>';
  });
  if (movers.length > SHOW) html += '<span class="more">+' + (movers.length - SHOW) + ' more</span>';
  html += '<span class="clr" title="Start a fresh look from now">Clear</span>';
  bar.innerHTML = html;
  var tb = document.querySelector('.topbar'); if (!tb) return;
  tb.appendChild(bar); window.dispatchEvent(new Event('resize'));
  bar.addEventListener('click', function(e) {
    var a = e.target.closest('a'), el;
    if (e.target.classList.contains('more')) { var o = bar.classList.toggle('open'); e.target.textContent = o ? 'fewer' : '+' + (movers.length - SHOW) + ' more'; window.dispatchEvent(new Event('resize')); return; }
    if (e.target.classList.contains('clr')) { save(SEEN, { t: Date.now(), v: now, n: names }); location.reload(); return; }
    if (!a || !a.dataset.id || !(el = (marks[a.dataset.id] || [])[0])) return;
    var tgt = el.closest('tr') || el;
    var top = tgt.getBoundingClientRect().top + window.scrollY - tb.offsetHeight - 80;
    window.scrollTo({ top: Math.max(0, top), behavior: 'smooth' });
    var up = a.classList.contains('u');
    (marks[a.dataset.id] || []).forEach(function(x) { x.classList.remove('hf-up', 'hf-dn'); void x.offsetWidth; x.classList.add(up ? 'hf-up' : 'hf-dn'); });
  });
})();
</script>"""


TODAY_JS = r"""<style>
@keyframes hfUp { 0%, 65% { background:rgba(22,163,74,.65); color:#fff; } 100% { } }
@keyframes hfDn { 0%, 65% { background:rgba(220,38,38,.65); color:#fff; } 100% { } }
.sdt { font-size:11px; font-weight:700; color:var(--muted); margin-left:4px; white-space:nowrap; border-radius:4px; }
.sdt.sl-up { background:rgba(22,163,74,.22); color:#16a34a; padding:0 3px; }
.sdt.sl-dn { background:rgba(220,38,38,.20); color:#dc2626; padding:0 3px; }
.sdt.hf-up { animation:hfUp 3s ease-out; padding:0 3px; } .sdt.hf-dn { animation:hfDn 3s ease-out; padding:0 3px; }
</style>
<script>
(function() {
  // Seed tags: quick flash if a seed changed since this page was last shown; lasting tint if it moved
  // since the last Clear on the Mock Bracket (the same "since your last look" as its movers bar).
  var S = __SEEDS__, G = new URLSearchParams(location.search).get('g') || 'm';
  var SEEN = 'hoopsSeen:/bracket:' + G, KEY = 'hoopsFlash:/today:' + G;
  function load(k) { try { return JSON.parse(localStorage.getItem(k) || 'null'); } catch (e) { return null; } }
  function save(k, o) { try { localStorage.setItem(k, JSON.stringify(o)); } catch (e) {} }
  var now = {}, names = {};
  Object.keys(S).forEach(function(id) { now[id] = -S[id][0]; names[id] = S[id][1]; });
  var seen = load(SEEN);
  if (!seen || !seen.v) { seen = { t: Date.now(), v: now, n: names }; save(SEEN, seen); }
  var t = new Date(seen.t), when = t.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  if (t.toDateString() !== new Date().toDateString()) when = t.toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' }) + ' ' + when;
  var prev = load(KEY);
  document.querySelectorAll('.sdt').forEach(function(el) {
    var id = el.dataset.tid, cur = -parseFloat(el.dataset.seed), was = seen.v[id];
    if (was == null) { el.classList.add('sl-up'); el.title = 'New to the field since ' + when; }
    else if (was !== cur) { el.classList.add(cur > was ? 'sl-up' : 'sl-dn'); el.title = 'Was a ' + (-was) + ' seed at ' + when + ' (since your last look; Clear on the Mock Bracket)'; }
    if (prev && prev.v && id in prev.v && prev.v[id] !== cur) el.classList.add(cur > prev.v[id] ? 'hf-up' : 'hf-dn');
  });
  save(KEY, { v: now });
})();
</script>"""


def render_page(active, fn, path, g, **kw):
    v, updated, error, checked = state.snapshot(g)
    src = state.source.get(g)
    err = f'&middot; <span style="color:#dc2626">last update error: {esc(error)}</span>' if error else ""
    if v is None:
        body = '<p class="note">Loading the season and running the first simulations&hellip; (about two minutes; the very first start also downloads last season)</p>'
        meta = "2026&ndash;27 season"
    else:
        body = fn(v, **kw)
        ap = f" &middot; AP: {esc(v['ap_label'])}" if v.get("ap_label") else ""
        meta = f"{v['season'] - 1}&ndash;{str(v['season'])[2:]} season &middot; {v['n_final']:,} games played &middot; {v['n']:,} simulations{ap}"
    t = lambda d: d.strftime("%I:%M:%S %p").lstrip("0") if d else "&ndash;"
    html = PAGE.format(css=CSS + DARK_LOGO_CSS, body=body, meta=meta, error=err, refresh=PAGE_REFRESH,
                       updated=t(updated) + (f" on {esc(src)}" if src else ""), checked=t(checked),
                       gname=D.GENDER_NAME[g], g=g, path=path, on_m="on" if g == "m" else "", on_w="on" if g == "w" else "",
                       **{f"a_{k}": ("active" if active == k else "") for k in ("odds", "bracket", "today", "myteam", "conf", "tourneys", "power", "sheets", "track")})
    if active in ("odds", "bracket") and v is not None:
        html = html.replace("</body></html>", FLASH_JS + "</body></html>")
    if active == "today" and v is not None:
        seeds = {t: [seed_code(v, t)[0], team_name(v, t)] for t in (v.get("bracket") or {}).get("line_of", {})}
        html = html.replace("</body></html>", TODAY_JS.replace("__SEEDS__", json.dumps(seeds).replace("</", "<\\/")) + "</body></html>")
    return html


ROUTES = {"/": ("odds", render_odds, "show"), "/bracket": ("bracket", render_bracket, None), "/today": ("today", render_today, "sort"),
          "/myteam": ("myteam", render_myteam, "team"),
          "/conf": ("conf", render_conferences, None), "/tourneys": ("tourneys", render_tourneys, None), "/power": ("power", render_power, None),
          "/sheets": ("sheets", render_sheets, None), "/track": ("track", render_trackrecord, None)}


def ratings_json(g):
    """Read-only ratings for other local apps (Best Bets): neutral-court margin
    ratings in points (ESPN team ids, prior + returning players included), home
    edge, game SD, the efficiency model's offense / defense / tempo for totals, and the
    bracket odds (make / top-4 seed / 1 seed, percent)."""
    v, updated, _, _ = state.snapshot(g)
    if v is None:
        return {"ready": False}
    eff = v.get("effinfo") or {}
    return {"ready": True, "g": g, "season": v["season"], "updated": updated.isoformat() if updated else None,
            "ratings": v["ratings"], "hca": v["hca"], "sigma": v["sigma"], "gp": v.get("gp", {}),
            "eff": {t: list(x) for t, x in (eff.get("eff") or {}).items()}, "avg": eff.get("avg"),
            "tempo": eff.get("tempo"), "eff_hca": eff.get("hca"), "net_through": str(v["net_through"]) if v.get("net_through") else None,
            "odds": {t: [round(100 * x["make"], 2), round(100 * x["top4"], 2), round(100 * x["one"], 2)]
                     for t, x in v["sim"].items()}}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/api/ratings.json":
            q = parse_qs(u.query)
            g = (q.get("g") or ["m"])[0]
            body = json.dumps(ratings_json(g if g in ("m", "w") else "m")).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if u.path not in ROUTES:
            self.send_response(404)
            self.end_headers()
            return
        q = parse_qs(u.query)
        g = (q.get("g") or ["m"])[0]
        g = g if g in ("m", "w") else "m"
        active, fn, opt = ROUTES[u.path]
        kw = {opt: q[opt][0]} if opt and q.get(opt) else {}
        try:
            body = render_page(active, fn, u.path, g, **kw).encode("utf-8")
        except Exception:
            traceback.print_exc()
            self.send_response(500)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass


def main(open_browser=True):
    threading.Thread(target=poll_loop, daemon=True).start()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://127.0.0.1:{PORT}/"
    print(f"Hoops '27 predictor at {url}")
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    server.serve_forever()


if __name__ == "__main__":
    main()
