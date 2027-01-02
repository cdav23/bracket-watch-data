#!/usr/bin/env python3
"""Season simulator for the college basketball predictor: plays out every
remaining regular-season game many times from the ratings, then each
conference tournament, then picks a rough NCAA tournament field in each
simulated season.

Each simulated season first nudges every team's rating by a random amount
that starts at how much ratings typically change from one season to the
next (4.6 points men's, 5.6 women's, 2024-25 -> 2025-26) and shrinks as
the team plays more games,
then plays each game with that season's ratings. Conference standings use
conference win %, then the head-to-head record among the tied teams, then
the record against the other teams from the top of the standings down,
then a coin flip (stand-in for the NET / coin-flip steps).

CONFERENCE TOURNAMENTS: each conference's 2027 format (conf_tourneys.py) is
played from those seeds; games already played count as they finished. The
tournament champion takes the automatic bid (if a reclassifying school
wins, the bid goes to the highest-seeded eligible team).

ROUGH FIELD (until NET and the committee model are built):
  * at-large = the best remaining eligible teams by a resume score: the
    team's strength in that simulated season plus a bonus for winning %
    (stand-in for NET + resume)
  * 2027 field = 76 teams: the 12 lowest at-large teams and the 12 lowest
    automatic qualifiers play in the Opening Round (12 games) for 12 spots
    in the 64-team bracket. Everything is seeded by the same score, four
    per line, each Opening Round game holding one spot.

Games in `watch` (today's) are tracked so the page can show how each
result moves every team's chance of making the field. Stdlib only."""

import itertools
import math
import random
from collections import Counter
from datetime import date as _date

import conf_tourneys as C
import hoops_data as D
import hoops_model as M
import net as N

FIELD = 68            # through 2026
FIELD_2027 = 76       # 2027 on: 64 + a 12-game Opening Round
RESUME_WIN = 12.0     # old rough field: points for going from .500 to 1.000 (used only without field weights)
BUBBLE_RANK = 45      # NCAA WAB reference bubble team (NET 45)


class Resume:
    """Committee resume score, as calibrated on the 2022-2026 fields
    (tools/field_calibrate.py, data/field_weights.json): wins above bubble,
    wins and losses in each quadrant (NCAA site ranges, opponents graded by NET),
    D1 winning %, strength of schedule and the predictive rating. Every
    game adds a fixed amount for a win and a smaller one for a loss, so a
    win can never lower a team's score."""

    def __init__(self, weights, ratings, hca, sigma, net_rank, g):
        self.w = weights
        self.r = ratings
        self.hca = hca
        self.sigma = sigma
        self.rank = net_rank
        self.g = g
        order = sorted(net_rank, key=lambda t: net_rank[t])
        self.bubble = ratings.get(order[BUBBLE_RANK - 1], 0.0) if len(order) >= BUBBLE_RANK else 0.0
        self.cache = {}
        # quadrant -> (win value, loss value); older files: Q3 and Q4 losses as one "q34l"
        self.qv = {q: (weights.get(f"q{q}w", 0.0),
                       weights.get(f"q{q}l", weights.get("q34l", 0.0) if q >= 3 else 0.0)) for q in (1, 2, 3, 4)}

    def game(self, t, o, loc):
        """(score if t wins, score if t loses) for t vs o; loc +1 home, 0 neutral, -1 away."""
        key = (t, o, loc)
        if key not in self.cache:
            w = self.w
            pb = M.phi((self.bubble - self.r.get(o, 0.0) + loc * self.hca) / self.sigma)
            q = N.quad(self.rank.get(o, 999), "home" if loc > 0 else ("away" if loc < 0 else "neutral"), self.g)
            qw, ql = self.qv[q]
            win = w["wab"] * (1.0 - pb) + qw
            lose = -w["wab"] * pb + ql
            self.cache[key] = (win, lose)
        return self.cache[key]


def _day_number(iso):
    """Days since 1 AD of a game's (UTC) date, for spacing drift steps."""
    y, m, d = (int(v) for v in iso[:10].split("-"))
    return _date(y, m, d).toordinal()


def field_size(season):
    return FIELD_2027 if season >= 2027 else FIELD


def team_games_played(games):
    n = {}
    for g in games:
        if g["st"] == "post":
            for t in (g["h"], g["a"]):
                n[t] = n.get(t, 0) + 1
    return n


# Conference seeding tiebreakers, one recipe per league, from the published
# procedures (source in the comment; "generic" = no document found, the
# common modern pattern). Steps:
#   h2h      win % in games among the tied teams (two teams: head-to-head)
#   topdown  win % against the highest-placed teams outside the tie, working
#            down the standings (positions above already broken count one by
#            one, tied teams below as one group); only opponents every tied
#            team played
#   topdownw the same, but equal percentages go to more wins, then fewer
#            losses (MW, MAAC: "2-0 is better than 1-0")
#   road     conference road win %
#   roadtopdown  conference road win % against the highest-placed teams,
#            working down (only opponents every tied team played on the road)
#   overall  win % against Division I opponents
#   equalopp (3+ teams) win % against the other opponents every tied team
#            played the same number of times (Southland 3.03.04.02 b)
#   topdownu like topdown, but unequal games: most wins count only if no other
#            team could reach that total with the extra games (American 2.8)
#   h2hpts   point differential in the games among the tied teams (SWAC)
#   h2hw     h2h, but equal percentages go to more wins, then fewer losses (MEAC: "3-0 is better than 2-0")
#   margin   two teams: point margin between them; 3+: point margin vs. the
#            conference opponents every tied team played (MEAC)
#   nonconf  win % in non-conference games against Division I (MEAC)
#   confwins total conference wins (differs only when games were cancelled)
#   topdownwins  total wins (not %) against the top of the standings down
#   net      better NET rank (the NCAA's once out, else the stand-in)
#   coin     coin flip / draw
# Once a step separates the tied teams, the best ones are placed and the rest
# start over from the first step (every document says this in some form).
TIEBREAK = {
    "acc":    ["h2h", "topdown", "coin"],                     # ACC tournament tiebreaker & seedings procedure (current, theacc.com)
    "big12":  ["h2h", "topdown", "road", "roadtopdown", "coin"],  # Phillips 66 Big 12 seeding & tiebreaker procedures (2023-24)
    "sec":    ["h2h", "topdown", "h2hpts", "net"],            # SEC Commissioner's Regulations 2026-27 (eff. 9/1/2026), men + women
    "big10":  ["h2h", "topdown", "overall", "net"],           # Big Ten MBB/WBB tournament seeding procedures (2025-26 PDF; NET of the previous week)
    "bige":   ["h2h", "topdown", "confwins", "topdownwins", "net", "coin"],  # Big East men's tiebreakers & seeding (Feb 2025 PDF)
    "atl10":  ["h2h", "topdownw", "coin"],                    # A-10 MBB tiebreaker procedures (atlantic10.com, men + women; no metric step)
                                                              # topdownw despite the page's "0-2 is the same as 0-4": the 2026 WBB
                                                              # seeds used 0-2 over 0-4 (SBU over GW) and 0-2 over 0-3 (DUQ over VCU);
                                                              # 2025 WBB went the other way (GW 0-2 = LUC 0-1 vs. GMU)
    "belt":   ["h2h", "topdown", "net", "coin"],              # Sun Belt basketball tiebreaking procedures (A-F)
    "hor":    ["h2h", "topdown", "net"],                      # Horizon League tie-breaker policy
    "col":    ["h2h", "topdown", "net"],                      # CAA (2022 rules; matches all 2026 MBB seeding scenarios PDF, 3/2/2026)
    "Metro":  ["h2h", "topdownw", "road", "net", "coin"],     # MAAC basketball tiebreaker policy (Oct 2024)
    "mwest":  ["h2h", "topdownw", "net"],                     # Mountain West tiebreaking guidelines (May 2026, men + women)
    "mvc":    ["h2h", "net"],                                 # MVC tournament tiebreaker (2024): split -> NET
    "aeast":  ["h2h", "topdown", "road", "net", "coin"],      # America East tiebreak procedures (2024)
    "ivy":    ["h2h", "topdown", "net", "coin"],              # Ivy seeding procedure & tie-breakers
    "swac":   ["h2h", "h2hpts", "topdown", "coin"],           # SWAC tiebreaker policy (rev. June 2026; 2026 seeds: UAPB +18 vs JSU)
    "land":   ["h2h", "equalopp", "topdown", "net", "coin"],  # Southland 3.03.04 (rev. 6/24, 2025 graphic); later steps 2015 procedure
    "midam":  ["h2h", "topdown", "coin"],                     # MAC basketball tiebreakers (2023)
    "ovc":    ["h2h", "topdown", "net", "coin"],              # OVC basketball tiebreaker (Jan 2024)
    "south":  ["h2h", "topdown", "net"],                      # SoCon tie-breaking criteria (NET last)
    "ASUN":   ["h2h", "topdown", "net"],                      # ASUN standings-page procedure (2025-26 MBB; tied group above as group)
    "bsky":   ["h2h", "topdown", "net", "coin"],              # Big Sky 2014-15 championship policies (RPI -> NET; tied group as group)
    "bsou":   ["h2h", "topdown", "net"],                      # Big South basketball tiebreaker policy (2015; RPI -> NET; tied group as group)
    "wcc":    ["h2h", "topdown", "net", "coin"],              # WCC (head-to-head, descending standings, NET)
    "pat":    ["h2h", "topdown", "net", "coin"],              # Patriot League tiebreaking procedures (2026-27 standings page): h2h, top-down, NET; common-opponent step never reached
    "summ":   ["h2h", "topdown", "net", "coin"],              # Summit (head-to-head, vs top seed outside tie, NET)
    "American": ["h2h", "topdownu", "topdown", "coin"],       # American 2.8 seeding/tie-breaking (2024 PDF; 2026 seeds check)
    "pac12":  ["h2h", "topdown", "overall", "coin"],          # Pac-12 2026-27 (h2h, vs 1st place down, D-I win %, coin)
    "usa":    ["h2h", "topdown", "net", "coin"],              # C-USA (conferencecentralsports.cloud 2026-27 + 2026 seeds; unofficial)
    "bigw":   ["h2h", "topdown", "net"],                      # Big West MBB handbook 6.21 (rev. 8/23/23); its road-record step
                                                              # applies only to the last tournament spot and is not modeled
    "meac":   ["h2hw", "topdown", "margin", "nonconf", "coin"],  # MEAC 2027 basketball tournament manual (11/13/2026, unchanged)
    "neast":  ["h2h", "topdown", "net"],                      # NEC basketball tiebreaker procedure (2025-26 page)
}
# generic (no document found): UAC (seeded by metrics anyway)
# In a 3+ team tie, teams left after one separates are NOT re-sorted by
# head-to-head among themselves (they go to the next step); two left do use it.
NO_H2H_RESTART = set()
# Big 12: in a 3+ team head-to-head, a team that did not play all the others
# is not ranked ("0-0 is not better than 0-2"), so the step is skipped.
H2H_SKIP_UNPLAYED = {"big12"}
# A tied group above counts as one group even after it is broken. Big 12
# (True): except two teams separated by head-to-head (then seed by seed).
# ACC (False): always as a group (2025-26 procedure, item d).
# (Big East not here: its 2026 men's and women's seeds both count teams above one by one.)
GROUP_ABOVE = {"big12": True, "acc": False, "atl10": False, "big10": False, "ASUN": False, "bsky": False,
               "bsou": False,
               "American": False,
               "belt": False,       # Sun Belt C   # "team or tied teams (before ties are broken)"
               "neast": False}      # NEC 2026 seeds: Stonehill 3-1 vs Mercyhurst/Le Moyne as a group
# Big East "mini-conference": in a 3+ team tie, head-to-head ranks ALL the
# tied teams at once; each group left level is then broken on its own
# (two teams back to the two-team steps, three or more as a new mini-conference).
# A-10: in a 3+ team tie every step orders all the tied teams at once; only
# teams still level start over (2024 MBB seeds: SBU 1-1, GMU 1-3, SJU 0-3 vs. Richmond/Loyola).
RANK_ALL_STEPS = {"atl10"}
# Big Ten B.1.b: teams still level after the mini round-robin skip head-to-head
# among themselves and go straight to the next step (2025-26 procedures)
H2H_NO_REPEAT = {"big10"}
MINI_CONFERENCE = {"bige", "American", "ASUN", "midam", "ovc", "sec",
                   "big12",   # Big 12 step 1: "ranking the tied teams by winning percentage from highest to lowest"
                   "big10",   # Big Ten B.1: seeds go to teams that emerge from the top, middle or bottom
                   "meac"}    # MEAC: after the top team, the rest go by their record among the original tied teams
# 2026 seeds: American (Tulane 2-2 over Temple 1-2), ASUN men (JU 2-2 over Stetson 1-3),
# MAC men (NIU 1-1 over EMU 1-2), OVC women (SEMO 2-1 over Tennessee Tech 0-3)
# SEC women (Tennessee 2-1, then Ole Miss and Georgia 2-2 over Kentucky 1-2 at 8-8)
# Sun Belt F: teams still level go on down the same step until one is ahead;
# only then do the rest start over. Two left go back to the two-team steps
# (2026 seeds: Coastal over Texas State by head-to-head after both beat Marshall).
CONTINUE_STEP = {"belt"}
# Sun Belt F: in a 3+ team tie only the single highest seed is placed each
# round; everyone else (even the team it just beat) starts over.
HIGHEST_ONLY = {"belt", "usa", "neast"}   # neast: NEC 3-way steps ("removed from the tie and seeded highest"; the rest begin again); usa: Towel Rack write-up ("start at the top of the tiebreak list again"); 2026 WBB seeds (SHSU over LIB)
# SoCon: teams below that were tied count one by one, by their final seed
# (2026 seeds: Samford over Mercer on record vs No. 5 Western Carolina alone).
LOWER_INDIVIDUAL = {"south"}
# Southland: a 3+ team head-to-head counts only if every tied team played
# every other one the same number of times.
H2H_EQUAL_GAMES = {"land"}
# Sun Belt: a 3+ team head-to-head counts only "if all teams have played each other".
H2H_ALL_PLAYED = {"belt"}
# Big West (championships manual + handbook 6.21): only for the last spot in the
# tournament field (top 8, conf_tourneys), two teams still level after
# head-to-head and common opponents go by conference road win %.
LAST_SPOT_ROAD = {"bigw": 8}
TIEBREAK_DEFAULT = ["h2h", "topdown", "net", "coin"]

# --- plain-English version for the Conference Races page -------------------
TIEBREAK_STEP_TEXT = {
    "h2h": "head-to-head", "topdown": "record vs. 1st place on down",
    "topdownw": "record vs. 1st place on down (equal %: more wins, then fewer losses)",
    "topdownu": "wins vs. 1st place on down (only if no one could catch up)",
    "road": "conference road record", "roadtopdown": "road record vs. 1st place on down",
    "overall": "win % vs. Division I", "equalopp": "record vs. opponents all played equally",
    "h2hpts": "head-to-head point margin", "confwins": "total conference wins",
    "h2hw": "head-to-head (equal %: more wins, then fewer losses)", "margin": "point margin",
    "nonconf": "non-conference win % vs. Division I",
    "topdownwins": "total wins vs. 1st place on down", "net": "NET rank", "coin": "coin flip",
}
# (source, status) - status: official = the conference's own document;
# summary = someone else's write-up; old = an old document the 2026 seeds
# still matched; none = no document, rules read from how the real 2026 ties
# were broken.
TIEBREAK_SOURCE = {
    "acc": ("ACC tournament tiebreaker & seedings procedure", "official"),
    "big12": ("Phillips 66 Big 12 seeding & tiebreaker procedures (as of 2023-24; still linked from the 2027 tournament page)", "official"),
    "sec": ("SEC Commissioner's Regulations 2026-27 (effective 9/1/2026)", "official"),
    "big10": ("Big Ten MBB tournament seeding procedures, 2025-26", "official"),
    "bige": ("Big East tiebreakers & seeding, Feb 2025", "official"),
    "atl10": ("A-10 tiebreaker procedures; unequal games follow the 2026 seeds (0-2 over 0-4), not the page's wording", "official"),
    "belt": ("Sun Belt basketball tiebreaking procedures", "official"),
    "hor": ("Horizon League tie-breaker policy", "official"),
    "col": ("CAA tiebreakers (2026 seeding scenarios, 3/2/2026)", "official"),
    "Metro": ("MAAC basketball tiebreaker policy, Oct 2024", "official"),
    "mwest": ("Mountain West tiebreaking guidelines, May 2026", "official"),
    "mvc": ("MVC tournament tiebreaker, 2024", "official"),
    "aeast": ("America East tiebreak procedures, 2024", "official"),
    "ivy": ("Ivy League seeding procedure & tie-breakers", "official"),
    "swac": ("SWAC tiebreaker policy, rev. June 2026", "official"),
    "land": ("Southland 3.03.04, rev. 6/24", "official"),
    "midam": ("MAC basketball tiebreakers, Feb 2023 page (latest posted)", "official"),
    "ovc": ("OVC basketball tiebreaker, Jan 2024", "official"),
    "south": ("SoCon tie-breaking criteria (2026-27 media guide)", "official"),
    "ASUN": ("ASUN standings-page procedure, 2025-26", "official"),
    "bsky": ("Big Sky championship policies, 2014-15 (latest posted)", "old"),
    "bsou": ("Big South tiebreaker policy, 2015 (latest posted)", "old"),
    "wcc": ("Wikipedia, 2027 WCC tournament page", "summary"),
    "pat": ("Patriot League tiebreaking procedures, 2026-27 (multi-team revised Feb 2024)", "official"),
    "summ": ("Summit League championship tiebreakers, 2017 page (RPI -> NET); 2026 seeds matched", "old"),
    "American": ("American 2.8 seeding & tie-breaking, 2024", "official"),
    "pac12": ("Pac-12 2026-27 rules", "summary"),
    "usa": ("C-USA write-ups (unofficial: 2026-27 preview, Towel Rack Feb 2025); restart detail matches 2026 seeds", "summary"),
    "bigw": ("Big West men's basketball handbook 6.21, rev. 8/23/23", "official"),
    "meac": ("MEAC basketball tournament manual, Nov 2026", "official"),
    "neast": ("NEC basketball tiebreaker procedure (2025-26 page)", "official"),
    "UAC": ("Wikipedia, 2026 UAC page (WAC Resume Seeding System)", "summary"),
}


def tiebreak_info(conf_abbr):
    """(steps text, [special-rule notes], source, status) for one conference."""
    steps = TIEBREAK.get(conf_abbr, TIEBREAK_DEFAULT)
    text = " → ".join(TIEBREAK_STEP_TEXT.get(x, x) for x in steps)
    notes = []
    if conf_abbr in H2H_SKIP_UNPLAYED:
        notes.append("head-to-head is skipped when a tied team didn't play all the others")
    if conf_abbr in H2H_ALL_PLAYED:
        notes.append("head-to-head counts only if all the tied teams played each other")
    if conf_abbr in H2H_EQUAL_GAMES:
        notes.append("head-to-head counts only if the tied teams played each other equally often")
    if conf_abbr in MINI_CONFERENCE:
        notes.append("3+ team ties: everyone ranked at once by record against each other")
    if conf_abbr in NO_H2H_RESTART:
        notes.append("after one team is placed, the rest go on to the next step")
    if conf_abbr in CONTINUE_STEP:
        notes.append("teams still level keep going down the same step")
    if conf_abbr in HIGHEST_ONLY:
        notes.append("3+ team ties: one seed placed per round")
    if conf_abbr in GROUP_ABOVE:
        notes.append("teams tied above count as one group"
                     + (" (unless two were split by head-to-head)" if GROUP_ABOVE[conf_abbr] else ""))
    if conf_abbr in LOWER_INDIVIDUAL:
        notes.append("tied teams below count one by one")
    if conf_abbr == "UAC":
        notes.append("only for who gets in; seeds come from team metrics (our rating stands in)")
    src, status = TIEBREAK_SOURCE.get(conf_abbr, ("no document found", "none"))
    return text, notes, src, status


def rank_conference(members, cw, cl, h2h, rnd, conf_abbr=None, road=None, overall=None, net=None, rh2h=None,
                    pts=None):
    """Order one conference: win %, then the league's tiebreakers.
    rh2h[(t, o)] = (won, lost) for t's conference road games at o."""
    recipe = TIEBREAK.get(conf_abbr, TIEBREAK_DEFAULT)
    road = road or {}
    rh2h = rh2h or {}
    pts = pts or {}                  # (t, o) -> t's points minus o's in their conference games
    overall = overall or {}
    net = net or {}

    def pct(t):
        gp = cw[t] + cl[t]
        return cw[t] / gp if gp else 0.0

    def rec(t, opps):
        w = sum(h2h.get((t, o), 0) for o in opps)
        l = sum(h2h.get((o, t), 0) for o in opps)
        return w / (w + l) if w + l else None

    def frac(d, t):
        a, b = d.get(t, (0, 0))
        return a / (a + b) if a + b else 0.0

    groups = {}
    for t in members:
        groups.setdefault(round(pct(t), 9), []).append(t)
    tiers = [groups[k] for k in sorted(groups, reverse=True)]     # ties unbroken
    # Ties are broken top to bottom; teams above whose tie is already broken
    # count as separate positions, tied teams below as one group (MW, CAA,
    # Horizon, SEC documents).
    positions = [list(t) for t in tiers]
    done = []          # HIGHEST_ONLY: teams of the tie being broken already seeded, in order

    def own_tier(tier, inT):
        # the tie being broken: its seeded teams count one by one, the rest as a group
        if conf_abbr in HIGHEST_ONLY and inT & set(tier):
            rest = [o for o in tier if o not in inT and o not in done]
            return [[o] for o in done if o in tier] + ([rest] if rest else [])
        return [tier]

    def step(name, T):
        if name == "h2hw":
            sc = {t: rec(t, [o for o in T if o != t]) for t in T}
            if any(v is None for v in sc.values()) and len(T) == 2:
                return None                          # never met
            sc = {t: (-1.0 if sc[t] is None else sc[t],
                      sum(h2h.get((t, o), 0) for o in T if o != t),
                      -sum(h2h.get((o, t), 0) for o in T if o != t)) for t in T}
        elif name == "margin":
            if len(T) == 2:
                a, b = T
                sc = {a: pts.get((a, b), 0.0), b: pts.get((b, a), 0.0)}
            else:
                inT = set(T)
                opps = {o for (x, y) in h2h for o in (x, y) if o not in inT}
                common = [o for o in opps if all(h2h.get((t, o), 0) + h2h.get((o, t), 0) > 0 for t in T)]
                if not common:
                    return None
                sc = {t: sum(pts.get((t, o), 0.0) for o in common) for t in T}
        elif name == "nonconf":
            sc = {}
            for t in T:
                ow, ol = overall.get(t, (0, 0))
                nw, nl = ow - cw[t], ol - cl[t]
                sc[t] = nw / (nw + nl) if nw + nl > 0 else 0.0
        elif name == "h2h":
            if len(T) >= 3 and conf_abbr in H2H_ALL_PLAYED:
                if any(h2h.get((a, b), 0) + h2h.get((b, a), 0) == 0 for a in T for b in T if a < b):
                    return None
            if len(T) >= 3 and conf_abbr in H2H_EQUAL_GAMES:
                n = {h2h.get((a, b), 0) + h2h.get((b, a), 0) for a in T for b in T if a < b}
                if len(n) > 1 or 0 in n:
                    return None
            sc = {t: rec(t, [o for o in T if o != t]) for t in T}
            if any(v is None for v in sc.values()):
                if len(T) == 2 or conf_abbr in H2H_SKIP_UNPLAYED:
                    return None                      # never met
                sc = {t: (-1.0 if v is None else v) for t, v in sc.items()}
        elif name == "equalopp":
            if len(T) < 3:
                return None
            inT = set(T)
            opps = {o for (a, b) in h2h for o in (a, b) if o not in inT}
            meet = lambda t, o: h2h.get((t, o), 0) + h2h.get((o, t), 0)
            common = [o for o in opps if len({meet(t, o) for t in T}) == 1 and meet(T[0], o) > 0]
            if not common:
                return None
            sc = {t: rec(t, common) for t in T}
        elif name == "topdownu":
            inT = set(T)
            for tier in positions:
                opps = [o for o in tier if o not in inT]
                if not opps:
                    continue
                wn = {t: (sum(h2h.get((t, o), 0) for o in opps),
                          sum(h2h.get((t, o), 0) + h2h.get((o, t), 0) for o in opps)) for t in T}
                N = max(n for _, n in wn.values())
                if N == 0:
                    continue
                lo = {t: wn[t][0] for t in T}                       # wins now
                hi = {t: wn[t][0] + N - wn[t][1] for t in T}        # wins if the extra games were all won
                ranked = sorted(T, key=lambda t: -lo[t])
                for k in range(1, len(T)):
                    if min(lo[t] for t in ranked[:k]) > max(hi[t] for t in ranked[k:]):
                        return {t: (1 if t in ranked[:k] else 0) for t in T}
            return None
        elif name == "h2hpts":
            sc = {t: sum(pts.get((t, o), 0.0) for o in T if o != t) for t in T}
        elif name == "confwins":
            sc = {t: cw[t] for t in T}
        elif name in ("topdown", "topdownw", "topdownwins"):
            inT = set(T)
            for tier in [x for p_ in positions for x in own_tier(p_, inT)]:
                opps = [o for o in tier if o not in inT]
                common = [o for o in opps if all(h2h.get((t, o), 0) + h2h.get((o, t), 0) > 0 for t in T)]
                if not common:
                    continue
                sc = {t: rec(t, common) for t in T}
                if name == "topdownwins":
                    sc = {t: sum(h2h.get((t, o), 0) for o in common) for t in T}
                if name == "topdownw":
                    sc = {t: (sc[t], sum(h2h.get((t, o), 0) for o in common), -sum(h2h.get((o, t), 0) for o in common)) for t in T}
                if len(set(sc.values())) > 1:
                    return sc
            return None
        elif name == "road":
            sc = {t: frac(road, t) for t in T}
        elif name == "roadtopdown":
            inT = set(T)
            for tier in positions:
                common = [o for o in tier if o not in inT
                          and all(sum(rh2h.get((t, o), (0, 0))) > 0 for t in T)]
                if not common:
                    continue
                sc = {}
                for t in T:
                    rw = sum(rh2h.get((t, o), (0, 0))[0] for o in common)
                    rl = sum(rh2h.get((t, o), (0, 0))[1] for o in common)
                    sc[t] = rw / (rw + rl)
                if len(set(sc.values())) > 1:
                    return sc
            return None
        elif name == "overall":
            sc = {t: frac(overall, t) for t in T}
        elif name == "net":
            sc = {t: -net.get(t, 999) for t in T}
        else:
            sc = {t: rnd.random() for t in T}
        return sc if len(set(sc.values())) > 1 else None

    def order_tied(T, skip_h2h=False, start=None, depth=0):
        out = []
        T = list(T)
        for _ in range(4 * len(T) + 4):
            if len(T) <= 1:
                return out + T
            sc = None
            steps = [x for x in recipe if not (skip_h2h and x in ("h2h", "h2hw") and len(T) >= 3)]
            if start in steps:
                steps = steps[steps.index(start):]
            start = None
            for name in steps + ["coin"]:
                sc = step(name, T)
                if sc:
                    break
            if len(T) >= 3 and ((name in ("h2h", "h2hw") and conf_abbr in MINI_CONFERENCE)
                                or conf_abbr in RANK_ALL_STEPS):
                nxt = None
                if conf_abbr in H2H_NO_REPEAT and name in ("h2h", "h2hw") and len(set(sc.values())) > 1:
                    i = recipe.index(name) + 1
                    nxt = recipe[i] if i < len(recipe) else "coin"
                for v in sorted(set(sc.values()), reverse=True):
                    grp = [t for t in T if sc[t] == v]
                    out += grp if len(grp) == 1 else order_tied(grp, start=nxt)
                return out
            best = max(sc.values())
            top = [t for t in T if sc[t] == best]
            if conf_abbr in HIGHEST_ONLY and len(T) >= 3:
                first = top[0] if len(top) == 1 else (
                    order_tied(top, start=name, depth=depth + 1) if len(top) >= 3 and name not in ("h2h", "h2hw")
                    else order_tied(top, depth=depth + 1))[0]
                out.append(first)
                if depth == 0:
                    done.append(first)
                T = [t for t in T if t != first]
                continue
            if len(top) == 1:
                out += top
            elif conf_abbr in CONTINUE_STEP and name not in ("h2h", "h2hw") and len(top) >= 3:
                out += order_tied(top, start=name)
            else:
                out += order_tied(top)
            T = [t for t in T if t not in top]
            if conf_abbr in NO_H2H_RESTART:
                skip_h2h = True
        return out + T

    order = []
    for i, tier in enumerate(tiers):
        done.clear()
        placed = order_tied(tier) if len(tier) > 1 else list(tier)
        order.extend(placed)
        # this tier is now resolved: later comparisons see its teams one by one
        k = positions.index(tier)
        if conf_abbr in GROUP_ABOVE and not (GROUP_ABOVE[conf_abbr] and len(tier) == 2
                                             and rec(tier[0], [tier[1]]) not in (None, 0.5)):
            continue                                 # stays one group
        positions[k:k + 1] = [[t] for t in placed]
    if conf_abbr in LOWER_INDIVIDUAL:
        for _ in range(3):                           # redo each tie with every seed known
            positions[:] = [[t] for t in order]
            again = []
            for tier in tiers:
                again.extend(order_tied(tier) if len(tier) > 1 else list(tier))
            if again == order:
                break
            order = again
    cut = LAST_SPOT_ROAD.get(conf_abbr)
    if cut and len(order) > cut:
        x, y = order[cut - 1], order[cut]
        if round(pct(x), 9) == round(pct(y), 9) and step("h2h", [x, y]) is None and step("topdown", [x, y]) is None:
            if frac(road, y) > frac(road, x):
                order[cut - 1], order[cut] = y, x
    return order


def place_field(ordered, autos, at_large, score, field):
    """Seed line of every team in the field; and the Opening Round teams."""
    line_of, in_or = {}, set()
    if field > 64:
        k = field - 64                       # 12: the 12 lowest at-large + the 12 lowest automatic qualifiers (12 games)
        low_at = sorted(at_large, key=lambda t: score[t])[:k]
        low_auto = sorted(autos, key=lambda t: score[t])[:k]
        pairs = [tuple(low_at[i:i + 2]) for i in range(0, len(low_at), 2)] + \
                [tuple(low_auto[i:i + 2]) for i in range(0, len(low_auto), 2)]
        in_or = {t for p in pairs for t in p}
        units = [((t,), score[t]) for t in ordered if t not in in_or] + \
                [(p, sum(score[t] for t in p) / len(p)) for p in pairs]
        units.sort(key=lambda u: -u[1])
        for i, (u, _) in enumerate(units):
            for t in u:
                line_of[t] = min(16, i // 4 + 1)
    else:
        for i, t in enumerate(ordered):
            line_of[t] = min(16, i // 4 + 1)
    return line_of, in_or


# COMMITTEE JUDGMENT: the committee is noisier than any resume formula. Each
# sim adds a random amount (normal, this sd, in resume-score units) to every
# team's selection score before the field and seed lines are picked.
# Size from the 2024-25 / 2025-26 replays (Dec 1 - Mar 1 snapshots vs the real
# fields): with DRIFT_SD below, 0.2 made top-4 odds honest at every date.
# Raised to 0.45. Selection Sunday replays of 2022-26
# (both genders) showed 0.2 too confident on the bubble: 5-30% teams got in
# ~3x as often as forecast, 60-90% teams missed too often. Best log loss was
# 0.5 for men and 0.5-0.7 for women, for both at-large and top-4 odds. Those
# replays used a stand-in NET (noisier than the real one), so 0.45, a little
# under the best value.
# 2027-01-01: weights re-fitted on the 2022-2026 fields with the real Selection
# Sunday NET; this spread and SOS_CREDIT_CUT were fitted with them (each season
# graded unseen) and only make sense together with data/field_weights.json.
COMMITTEE_SD = {"m": 1.4, "w": 1.0}

# SCHEDULE CREDIT FOR MIDDLING RECORDS: below this D1 win %, a team's
# schedule-strength credit is cut in proportion to how far below it is
# (score -= cut * (SOS_CREDIT_WP - win %) * schedule strength). Backtest
# 2022-2026 men: power-conference bubble teams with weak records were
# forecast 23.7% and made it 14.7%. Cut 0.5 improved 3 of 5 seasons (1.0
# improved 4 of 5 but cut SEC bubble teams further than the backtest supports).
# Women 2022-2026: same pattern (20.1% vs 14.9%); 0.5 improved 4 of 5, one flat.
SOS_CREDIT_WP = 0.62
# Re-fitted 2027-01-01 with the new weights (larger scale; was 0.5 / 0.5).
SOS_CREDIT_CUT = {"m": 2.8413175334537537, "w": 1.6712567669066454}
# DRIFT: teams really change during a season (injuries, development). Each
# sim walks every team's strength randomly between its remaining games; the
# sd of that change over 100 days, in points per game.
# 3.5 from the same replays (Dec 1 top-4 calibration 0.80 -> 0.93, Mar 1 0.86 -> 1.09).
DRIFT_SD = {"m": 3.5, "w": 3.5 * 1.08}   # women x1.08: server.RATING_SPREAD
# REST: in a conference tournament, a team that played the day before against
# an opponent that did not falls short of its predicted margin by this much
# (2019-20..2025-26 conference tournaments, home-side bias removed: men -2.0
# +/- 0.6 pts; women +0.6 +/- 0.6, so none). A 3rd game in 3 days was no worse
# than a 2nd in 2: it is the rest gap, not the count.
REST_PENALTY = {"m": 2.0, "w": 0.0}
# QUADRANT RE-GRADING: the committee grades every game by the opponent's NET
# on Selection Sunday, not today's. Each sim moves every team's NET by how far
# it beat or missed its predicted margins the rest of the way (a one-step
# rating update), re-ranks, and re-grades the games whose opponent crossed a
# quadrant line, played games included.
REGRADE = {"m": True, "w": True}
SIM_WORKERS = 2        # processes per build (this PC: 2 cores); 1 = all in this process
SIM_PARTS = 4          # seasons split into this many fixed-seed parts, whatever the process count
_POOL = None

# Games in progress. LIVE_SIMS: the sims start a live game from its score and
# time left instead of from tip-off (the web app and the feed turn it on). The final margin
# is the current lead plus the pregame edge for the share of the game left,
# give or take LIVE_SPREAD scaled by the square root of the share left, with
# LATE_CUSHION minutes added for fouling and extra possessions. Fit on
# play-by-play of 1,400 2025-26 games (server.live_home_prob uses the same).
LIVE_SIMS = {"m": False, "w": False}
LIVE_SPREAD = {"m": 14.0, "w": 12.0}
LATE_CUSHION = {"m": 0.75, "w": 3.0}


def clock_minutes(c):
    """ESPN display clock ("12:34", "45.2" in the last minute) -> minutes."""
    try:
        if ":" in c:
            m, sec = c.split(":")
            return int(m) + float(sec) / 60.0
        return float(c) / 60.0
    except (ValueError, AttributeError):
        return 0.0


def live_state(x, g):
    """(home lead, share of the game left, spread of the final margin) for a
    game in progress; halves for men, quarters for women, 5-minute overtimes."""
    n = D.REG_PERIODS[g]
    per = x.get("period") or 1
    clk = clock_minutes(x.get("clock", ""))
    left = max(0.0, (n - per) * (40.0 / n) + clk if per <= n else clk)
    lead = (x.get("hs") or 0) - (x.get("as") or 0)
    return lead, left / 40.0, LIVE_SPREAD[g] * math.sqrt((left + LATE_CUSHION[g]) / 40.0)


def _pool():
    global _POOL
    if _POOL is None:
        import concurrent.futures as cf
        import multiprocessing as mp
        _POOL = cf.ProcessPoolExecutor(max_workers=SIM_WORKERS - 1, mp_context=mp.get_context("spawn"))
    return _POOL


def simulate(games, teams, ratings, hca, sigma, sims=2000, prior_sd=5.0, seed=None, watch=(), g="m", field=FIELD,
             net_rank=None, field_weights=None, workers=None, committee_sd=None, drift_sd=None, regrade=None,
             live=None):
    """The seasons are split into SIM_PARTS parts with their own fixed seeds,
    run side by side on `workers` processes (this one plus helpers) and added up.
    Same data and seed -> same numbers, whatever the process count."""
    global _POOL
    workers = SIM_WORKERS if workers is None else workers
    games = sorted(games, key=D.game_order)    # list order must not change any draw
    args = (games, teams, ratings, hca, sigma)
    kw = dict(prior_sd=prior_sd, watch=list(watch), g=g, field=field, net_rank=net_rank, field_weights=field_weights,
              committee_sd=COMMITTEE_SD.get(g, 0.0) if committee_sd is None else committee_sd,
              drift_sd=DRIFT_SD.get(g, 0.0) if drift_sd is None else drift_sd,
              regrade=REGRADE.get(g, False) if regrade is None else regrade,
              live=LIVE_SIMS.get(g, False) if live is None else live)
    if sims < 200:
        return _finish(_simulate_part(*args, sims=sims, seed=seed, **kw), field)
    k = SIM_PARTS
    n = [sims // k + (1 if i < sims % k else 0) for i in range(k)]
    seeds = [None if seed is None else seed * 7919 + i for i in range(k)]
    parts = None
    try:
        if workers <= 1:
            raise RuntimeError("one process")
        # parts i % workers == 0 run here, the rest in the helpers
        futs = {i: _pool().submit(_simulate_part, *args, sims=n[i], seed=seeds[i], **kw) for i in range(k) if i % workers}
        mine = {i: _simulate_part(*args, sims=n[i], seed=seeds[i], **kw) for i in range(k) if not i % workers}
        parts = [mine[i] if i in mine else futs[i].result() for i in range(k)]
    except Exception:
        # no helper process (e.g. already inside a worker pool): same parts, one after another
        try:
            if _POOL is not None:
                _POOL.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass
        _POOL = None
        parts = [_simulate_part(*args, sims=n[i], seed=seeds[i], **kw) for i in range(k)]
    return _finish(_merge(parts), field)


def _merge(parts):
    raw = dict(parts[0])
    raw["acc"] = {t: {k: (list(v) if isinstance(v, list) else v) for k, v in st.items()}
                  for t, st in parts[0]["acc"].items()}
    raw["made"], raw["top4"], raw["results"] = list(parts[0]["made"]), list(parts[0]["top4"]), list(parts[0]["results"])
    for q in parts[1:]:
        for t, st in q["acc"].items():
            mine = raw["acc"][t]
            for k, v in st.items():
                if isinstance(v, list):
                    mine[k] = [a + b for a, b in zip(mine[k], v)]
                else:
                    mine[k] += v
        raw["made"] += q["made"]
        raw["top4"] += q["top4"]
        raw["results"] += q["results"]
        raw["sims"] += q["sims"]
    return raw


def _simulate_part(games, teams, ratings, hca, sigma, sims=2000, prior_sd=5.0, seed=None, watch=(), g="m", field=FIELD,
                   net_rank=None, field_weights=None, committee_sd=0.0, drift_sd=0.0, regrade=False, live=False):
    """Raw counts for `sims` seasons (see _finish).
    Returns {"teams": {team: stats}, "swing": {game id: {...}}, "n": sims}.
    Team stats: mean wins/losses (with conference tournament games) and
    conference wins/losses, regular-season title (outright or shared),
    outright, conference seed chances, conference tournament title (ct) and
    final (ct_final), NCAA field chance (make), automatic-bid chance (auto),
    Opening Round chance (opening), mean seed when in, 1-seed and top-4-seed
    chances, and the mean overall position (1..field, field+1 when out) for
    a model ranking."""
    # Every simulated season gets its own two random streams, drawn from one
    # master stream: one for team-level draws (rating nudges, conference
    # tournaments, committee noise), one for the remaining games. Each game
    # reads its draws from a fixed slot (day, game id) in its season's game
    # stream, so a finished game does not shift anyone else's numbers.
    master = random.Random(seed)
    rnd = random.Random(seed)
    drift_q = (drift_sd ** 2) / 100.0 if drift_sd else 0.0
    rest_pen = REST_PENALTY.get(g, 0.0)
    gp = team_games_played(games)
    d1 = sorted(teams, key=int)    # fixed order: per-team random draws must not follow ESPN's list order
    by_conf = {}
    for t in d1:
        by_conf.setdefault(teams[t]["conf"], []).append(t)
    formats = {c: C.fmt(teams[m[0]].get("conf_abbr", ""), g) or C.default_format(len(m)) for c, m in by_conf.items()}
    eligible = {t for t in d1 if t not in C.ineligible(g)}
    base_w, base_l, base_cw, base_cl, base_h2h = {}, {}, {}, {}, {}
    base_road = {}        # conference road (won, lost)
    base_rh2h = {}        # (away, home) -> away's (won, lost) there
    base_pts = {}         # (t, o) -> t's point margin over o in conference games
    known = {}            # conference tournament games already played: {frozenset(pair): winner}
    knocked_out = set()   # their losers
    todo = []
    todo_day = []         # day number of each remaining game (for drift)
    slot_keys = []        # (day, game id) of every regular-season game, played or not
    todo_key = []         # the same key for each remaining game
    watch = set(watch)
    watched = []          # (game id, index in todo)
    todo_live = []        # (home lead, share left, spread) of each remaining game in progress, else None
    todo_flip = []        # neutral-site game whose listed home team is the higher team id: its draws are applied
                          # from the other side, so swapping ESPN's home/away listing changes nothing
    live_ct = {}          # conference tournament games in progress: {frozenset(pair): (home, lead, share left, spread)}
    for x in games:
        if live and x["st"] == "in" and D.is_conf_tourney(x):
            live_ct[frozenset((x["h"], x["a"]))] = (x["h"],) + live_state(x, g)
        if x["st"] == "post" and D.is_conf_tourney(x):
            won = x["h"] if x["hs"] > x["as"] else x["a"]
            known[frozenset((x["h"], x["a"]))] = won
            knocked_out.add(x["a"] if won == x["h"] else x["h"])
        if x["st"] == "off" or not D.is_regular(x):
            continue          # conference tournaments and the postseason are not regular season
        slot_keys.append((_day_number(x["date"]), str(x["id"])))
        h, a = x["h"], x["a"]
        if x["st"] == "post":
            win, lose = (h, a) if x["hs"] > x["as"] else (a, h)
            base_w[win] = base_w.get(win, 0) + 1
            base_l[lose] = base_l.get(lose, 0) + 1
            if x["conf"] and h in teams and a in teams and teams[h]["conf"] == teams[a]["conf"]:
                base_cw[win] = base_cw.get(win, 0) + 1
                base_cl[lose] = base_cl.get(lose, 0) + 1
                base_h2h[(win, lose)] = base_h2h.get((win, lose), 0) + 1
                dm = x["hs"] - x["as"]
                base_pts[(h, a)] = base_pts.get((h, a), 0) + dm
                base_pts[(a, h)] = base_pts.get((a, h), 0) - dm
                if not x["neutral"]:
                    rw_, rl_ = base_road.get(a, (0, 0))
                    base_road[a] = (rw_ + (win == a), rl_ + (lose == a))
                    rw_, rl_ = base_rh2h.get((a, h), (0, 0))
                    base_rh2h[(a, h)] = (rw_ + (win == a), rl_ + (lose == a))
        else:
            hid, aid = M.side_ids(x)
            if x["id"] in watch:
                watched.append((x["id"], len(todo)))
            todo.append((h, a, hid, aid, x["neutral"], bool(x["conf"] and h in teams and a in teams
                                                             and teams[h]["conf"] == teams[a]["conf"])))
            todo_day.append(_day_number(x["date"]))
            todo_key.append(slot_keys[-1])
            todo_live.append(live_state(x, g) if live and x["st"] == "in" else None)
            todo_flip.append(bool(x["neutral"]) and str(h) > str(a))
    res = Resume(field_weights, ratings, hca, sigma, net_rank, g) if (field_weights and net_rank) else None
    base_rs, d1w0, d1l0, sos = {}, {}, {}, {}
    regrade = bool(regrade and res)
    rg_fixed, rg_todo = {}, {}   # opponent -> per site (home, neutral, away): its games, played / still to play
    if res:
        opp = {}
        for x in games:
            if x["st"] == "off" or not D.is_regular(x) or not (x.get("hd1", True) and x.get("ad1", True)):
                continue
            h, a = x["h"], x["a"]
            loc = 0 if x["neutral"] else 1
            opp.setdefault(h, []).append(ratings.get(a, 0.0))
            opp.setdefault(a, []).append(ratings.get(h, 0.0))
            if x["st"] == "post":
                hw_ = x["hs"] > x["as"]
                for t, o, lc, won in ((h, a, loc, hw_), (a, h, -loc, not hw_)):
                    wv, lv = res.game(t, o, lc)
                    base_rs[t] = base_rs.get(t, 0.0) + (wv if won else lv)
                    (d1w0 if won else d1l0)[t] = (d1w0 if won else d1l0).get(t, 0) + 1
                    if regrade and o in net_rank and t in teams:
                        rg_fixed.setdefault(o, ([], [], []))[1 - lc].append((t, won))
        sos = {t: sum(v) / len(v) for t, v in opp.items()}
    sos_t = {t: sos.get(t, 0.0) for t in d1}
    rat_t = {t: ratings.get(t, 0.0) for t in d1}
    # Per remaining game, fixed across sims: rating margin (before nudges) and
    # the resume value of each result (home win, away loss, away win, home loss).
    pre_mg, pre_rs = [], []
    # point margins are only needed where a league breaks ties on them (SWAC)
    pts_confs = {c for c, r in TIEBREAK.items() if "h2hpts" in r or "margin" in r}
    pre_pts = [bool(conf) and teams.get(h, {}).get("conf_abbr") in pts_confs for (h, a, hid, aid, neutral, conf) in todo]
    for (h, a, hid, aid, neutral, conf) in todo:
        pre_mg.append(ratings.get(hid, 0.0) - ratings.get(aid, 0.0) + (0.0 if neutral else hca))
        if res and hid != M.NON_D1 and aid != M.NON_D1:
            loc = 0 if neutral else 1
            hw_, hl_ = res.game(h, a, loc)
            aw_, al_ = res.game(a, h, -loc)
            pre_rs.append((hw_, al_, aw_, hl_))
            if regrade:
                i = len(pre_rs) - 1
                if a in net_rank:
                    rg_todo.setdefault(a, ([], [], []))[1 - loc].append((h, i, True))
                if h in net_rank:
                    rg_todo.setdefault(h, ([], [], []))[1 + loc].append((a, i, False))
        else:
            pre_rs.append(None)
    if regrade:
        ranked = sorted((t for t in net_rank if t in teams), key=lambda t: net_rank[t])
        # NET as a rating: the team at NET #k starts the sim with the k-th best rating
        tops = sorted((ratings.get(t, 0.0) for t in ranked), reverse=True)
        rg_v0 = {t: tops[k] for k, t in enumerate(ranked)}
        n_rk = max([len(ranked)] + [net_rank[t] for t in ranked]) + 1
        qtab = [[N.quad(r, site, g) for r in range(n_rk)] for site in ("home", "neutral", "away")]
        rg_q0 = {t: (qtab[0][net_rank[t]], qtab[1][net_rank[t]], qtab[2][net_rank[t]]) for t in ranked}
        qv = res.qv
        left = {}
        for (h, a, hid, aid, neutral, conf) in todo:
            left[hid] = left.get(hid, 0) + 1
            left[aid] = left.get(aid, 0) + 1
        # games behind each team's season-end rating (plus the prior's weight)
        rg_n0 = {t: gp.get(t, 0) + left.get(t, 0) + sigma ** 2 / prior_sd ** 2 for t in ranked}
    slot_of = {k: i for i, k in enumerate(sorted(slot_keys))}
    per_slot = 6 if drift_q else 2      # uniforms per game: result, plus two drift steps
    # remaining games in slot order, with the bits to skip before each one's draws
    slot_order = sorted(range(len(todo_key)), key=lambda i: slot_of[todo_key[i]])
    skip_bits, prev = [], -1
    for i in slot_order:
        sl = slot_of[todo_key[i]]
        skip_bits.append(64 * per_slot * (sl - prev - 1))
        prev = sl
    n_draw = per_slot // 2
    # how unsure each rating is: last season's change (prior_sd) combined with the games played so far
    spread = {t: (1.0 / prior_sd ** 2 + gp.get(t, 0) / sigma ** 2) ** -0.5 for t in d1}
    acc = {t: {"w": 0.0, "l": 0.0, "cw": 0.0, "cl": 0.0, "title": 0, "outright": 0,
               "seed": [0] * len(by_conf[teams[t]["conf"]]), "ct": 0, "ct_final": 0,
               "tseed": [0] * (len(by_conf[teams[t]["conf"]]) + 1), "treach": [0] * 8,
               "make": 0, "auto": 0, "opening": 0, "seed_sum": 0, "one": 0, "top4": 0, "pos_sum": 0} for t in d1}
    ct_rounds = {}        # conference -> rounds in its tournament
    made_by_sim = []      # list of tuples of teams in the field, per sim
    top4_by_sim = []      # teams on the top four seed lines, per sim
    results = []          # per sim: tuple of home-won booleans for watched games
    widx = [i for _, i in watched]
    m_log, m_cos, m_sqrt, tau = math.log, math.cos, math.sqrt, 2.0 * math.pi
    for _ in range(sims):
        rnd = random.Random(master.getrandbits(64))
        grng = random.Random(master.getrandbits(64))
        gu, gskip = grng.random, grng.getrandbits

        def gz():
            # one standard normal from exactly two uniforms (Box-Muller), so slots stay aligned
            return m_sqrt(-2.0 * m_log(1.0 - gu())) * m_cos(tau * gu())
        zs_all = [None] * len(todo)
        for j, i in enumerate(slot_order):
            if skip_bits[j]:
                gskip(skip_bits[j])
            zs_all[i] = tuple(gz() for _ in range(n_draw))
        nudge = {t: rnd.gauss(0.0, spread[t]) for t in d1}
        w, l = dict(base_w), dict(base_l)
        cw = {t: base_cw.get(t, 0) for t in d1}
        cl = {t: base_cl.get(t, 0) for t in d1}
        croad = dict(base_road)
        crh2h = dict(base_rh2h)
        cpts = dict(base_pts)
        h2h = dict(base_h2h)
        home_won = [False] * len(todo)
        rs = {t: base_rs.get(t, 0.0) for t in d1} if res else None
        d1w = {t: d1w0.get(t, 0) for t in d1} if res else None
        d1l = {t: d1l0.get(t, 0) for t in d1} if res else None
        nudge[M.NON_D1] = 0.0
        drift, last = {}, {}
        resid, ct_n, ct_log = {}, {}, []   # regrade: margin beyond prediction, tourney games, tourney results
        if drift_q:
            day0 = todo_day[0] - 1 if todo_day else 0
        gauss = rnd.gauss
        for i, (h, a, hid, aid, neutral, conf) in enumerate(todo):
            zg = zs_all[i][0]
            flip = todo_flip[i]
            if flip:
                zg = -zg
            if drift_q:
                zs = zs_all[i][1:]
                d = todo_day[i]
                for t, z in zip((aid, hid) if flip else (hid, aid), zs):
                    if t != M.NON_D1:
                        gap = d - last.get(t, day0)
                        if gap > 0:
                            drift[t] = drift.get(t, 0.0) + z * (gap * drift_q) ** 0.5
                            last[t] = d
                mu = pre_mg[i] + nudge.get(hid, 0.0) + drift.get(hid, 0.0) - nudge.get(aid, 0.0) - drift.get(aid, 0.0)
            else:
                mu = pre_mg[i] + nudge.get(hid, 0.0) - nudge.get(aid, 0.0)
            lv = todo_live[i]
            dm = mu + zg * sigma if lv is None else lv[0] + mu * lv[1] + zg * lv[2]
            if regrade:
                r_ = dm - pre_mg[i]
                resid[hid] = resid.get(hid, 0.0) + r_
                resid[aid] = resid.get(aid, 0.0) - r_
            home = dm > 0
            if home:
                win, lose = h, a
                home_won[i] = True
            else:
                win, lose = a, h
            w[win] = w.get(win, 0) + 1
            l[lose] = l.get(lose, 0) + 1
            v = pre_rs[i]
            if v is not None:
                if home:
                    rs[h] += v[0]
                    rs[a] += v[1]
                else:
                    rs[a] += v[2]
                    rs[h] += v[3]
                d1w[win] += 1
                d1l[lose] += 1
            if conf:
                cw[win] += 1
                cl[lose] += 1
                h2h[(win, lose)] = h2h.get((win, lose), 0) + 1
                if pre_pts[i]:
                    cpts[(h, a)] = cpts.get((h, a), 0.0) + dm
                    cpts[(a, h)] = cpts.get((a, h), 0.0) - dm
                if not neutral:
                    rw_, rl_ = croad.get(a, (0, 0))
                    croad[a] = (rw_ + (win == a), rl_ + (lose == a))
                    rw_, rl_ = crh2h.get((a, h), (0, 0))
                    crh2h[(a, h)] = (rw_ + (win == a), rl_ + (lose == a))
        for t in d1:
            s = acc[t]
            s["w"] += w.get(t, 0)
            s["l"] += l.get(t, 0)
            s["cw"] += cw[t]
            s["cl"] += cl[t]

        def play_game(x, y, x_home, tired=None):
            # one conference tournament game; x_home None = neutral floor. Counts toward the record.
            mg = (ratings.get(x, 0.0) + nudge[x] + drift.get(x, 0.0) - ratings.get(y, 0.0) - nudge[y] - drift.get(y, 0.0)
                  + (hca if x_home else 0.0))
            if tired:
                mg += rest_pen * ((1 if tired[1] else 0) - (1 if tired[0] else 0))
            lv = live_ct.get(frozenset((x, y))) if live_ct else None
            if lv is None:
                tot = mg + rnd.gauss(0.0, sigma)
            else:
                tot = (lv[1] if x == lv[0] else -lv[1]) + mg * lv[2] + rnd.gauss(0.0, lv[3])
            won = x if tot > 0 else y
            lost = y if won == x else x
            if regrade:
                r_ = tot - (ratings.get(x, 0.0) - ratings.get(y, 0.0) + (hca if x_home else 0.0))
                resid[x] = resid.get(x, 0.0) + r_
                resid[y] = resid.get(y, 0.0) - r_
                ct_n[x] = ct_n.get(x, 0) + 1
                ct_n[y] = ct_n.get(y, 0) + 1
            w[won] = w.get(won, 0) + 1
            l[lost] = l.get(lost, 0) + 1
            if res:
                loc = 0 if x_home is None else (1 if (x_home and won == x) or (not x_home and won == y) else -1)
                rs[won] += res.game(won, lost, loc)[0]
                rs[lost] += res.game(lost, won, -loc)[1]
                if regrade:
                    ct_log.append((won, lost, loc))
                d1w[won] += 1
                d1l[lost] += 1
            return won

        autos = set()
        for conf, members in by_conf.items():
            order = rank_conference(members, cw, cl, h2h, rnd, conf_abbr=teams[members[0]].get("conf_abbr"),
                                    road=croad, net=net_rank,
                                    overall={t: (d1w.get(t, 0), d1l.get(t, 0)) if d1w else (w.get(t, 0), l.get(t, 0)) for t in members},
                                    rh2h=crh2h, pts=cpts)
            for i, t in enumerate(order):
                acc[t]["seed"][i] += 1
            top = order[0]
            gp_top = cw[top] + cl[top]
            best = cw[top] / gp_top if gp_top else 0.0
            share = [t for t in members if (cw[t] + cl[t]) and abs(cw[t] / (cw[t] + cl[t]) - best) < 1e-9]
            if gp_top:
                for t in share:
                    acc[t]["title"] += 1
                if len(share) == 1:
                    acc[top]["outright"] += 1
            f = formats[conf]
            ex = f.get("exclude") or ()
            log = {}
            champ, runner = C.play(f, [t for t in order if t not in ex], play_game, known, knocked_out, rest=rest_pen > 0,
                                   strength=lambda t: ratings.get(t, 0.0) + nudge[t], log=log)
            ct_rounds[conf] = log["rounds"]
            for t, sd in log["seed"].items():
                acc[t]["tseed"][sd] += 1
            for t, r in log["reach"].items():
                tr = acc[t]["treach"]
                for k in range(min(r, 7) + 1):
                    tr[k] += 1
            acc[champ]["ct"] += 1
            acc[champ]["ct_final"] += 1
            if runner:
                acc[runner]["ct_final"] += 1
            auto = champ if champ in eligible else next((t for t in order if t in eligible), None)
            if auto:
                autos.add(auto)
                acc[auto]["auto"] += 1
        # rough field (records now include the conference tournament)
        if regrade:
            v1 = {t: v + resid.get(t, 0.0) / (rg_n0[t] + ct_n.get(t, 0)) for t, v in rg_v0.items()}
            rk1 = {t: k + 1 for k, t in enumerate(sorted(v1, key=v1.get, reverse=True))}
            q1s = {}
            for o, r in rk1.items():
                q0 = rg_q0[o]
                q1 = (qtab[0][r], qtab[1][r], qtab[2][r])
                q1s[o] = q1
                if q1 == q0:
                    continue
                fx, td = rg_fixed.get(o), rg_todo.get(o)
                for s_ in (0, 1, 2):
                    a_, b_ = q0[s_], q1[s_]
                    if a_ == b_:
                        continue
                    dw, dl = qv[b_][0] - qv[a_][0], qv[b_][1] - qv[a_][1]
                    if fx:
                        for t, won_ in fx[s_]:
                            rs[t] += dw if won_ else dl
                    if td:
                        for t, i, t_home in td[s_]:
                            rs[t] += dw if home_won[i] == t_home else dl
            for won_, lost_, loc in ct_log:
                for t, o, s_, ix in ((won_, lost_, 1 - loc, 0), (lost_, won_, 1 + loc, 1)):
                    if o in rg_q0:
                        a_, b_ = rg_q0[o][s_], q1s[o][s_]
                        if a_ != b_:
                            rs[t] += qv[b_][ix] - qv[a_][ix]
        score = {}
        if res:
            fw = field_weights
            fw_w, fw_s, fw_r = fw["wpct"], fw["sos"], fw["rating"]
            sk = SOS_CREDIT_CUT.get(g, 0.0)
            for t in d1:
                gt = d1w[t] + d1l[t]
                wp_ = d1w[t] / gt if gt else 0.5
                score[t] = (rs[t] + fw_w * wp_ + fw_s * sos_t[t]
                            + fw_r * (rat_t[t] + nudge[t] + drift.get(t, 0.0)))
                if sk and wp_ < SOS_CREDIT_WP and sos_t[t] > 0:
                    score[t] -= sk * (SOS_CREDIT_WP - wp_) * sos_t[t]
            if committee_sd > 0:
                for t in d1:
                    score[t] += gauss(0.0, committee_sd)
        else:
            for t in d1:
                games_t = w.get(t, 0) + l.get(t, 0)
                wp = w.get(t, 0) / games_t if games_t else 0.5
                score[t] = ratings.get(t, 0.0) + nudge[t] + RESUME_WIN * (wp - 0.5)
        # 2027 women's P&P: "To be selected as an at-large team, a team must have an
        # overall record of .500 or above" (the men's document has no such rule).
        pool = [t for t in eligible if t not in autos and (g != "w" or w.get(t, 0) >= l.get(t, 0))]
        at_large = sorted(pool, key=lambda t: -score[t])[:field - len(autos)]
        ordered = sorted(list(autos) + at_large, key=lambda t: -score[t])
        line_of, in_or = place_field(ordered, autos, at_large, score, field)
        for pos, t in enumerate(ordered):
            s = acc[t]
            line = line_of[t]
            s["make"] += 1
            s["seed_sum"] += line
            s["pos_sum"] += pos + 1
            if line == 1:
                s["one"] += 1
            if line <= 4:
                s["top4"] += 1
        for t in in_or:
            acc[t]["opening"] += 1
        made_by_sim.append(tuple(ordered))
        top4_by_sim.append(tuple(t for t in ordered if line_of[t] <= 4))
        if widx:
            results.append(tuple(home_won[i] for i in widx))
    return {"acc": acc, "made": made_by_sim, "top4": top4_by_sim, "results": results, "watched": watched,
            "ct_rounds": ct_rounds, "now": (base_w, base_l, base_cw, base_cl), "sims": sims}


def _finish(raw, field):
    acc, sims, watched, results = raw["acc"], raw["sims"], raw["watched"], raw["results"]
    made_by_sim, top4_by_sim, ct_rounds = raw["made"], raw["top4"], raw["ct_rounds"]
    base_w, base_l, base_cw, base_cl = raw["now"]
    out = {}
    for t, s in acc.items():
        out[t] = {
            "w": s["w"] / sims, "l": s["l"] / sims, "cw": s["cw"] / sims, "cl": s["cl"] / sims,
            "title": s["title"] / sims, "outright": s["outright"] / sims,
            "seed": [c / sims for c in s["seed"]],
            "ct": s["ct"] / sims, "ct_final": s["ct_final"] / sims,
            "tseed": [c / sims for c in s["tseed"]], "treach": [c / sims for c in s["treach"]],
            "make": s["make"] / sims, "auto": s["auto"] / sims, "opening": s["opening"] / sims,
            "avg_seed": s["seed_sum"] / s["make"] if s["make"] else None,
            "one": s["one"] / sims, "top4": s["top4"] / sims,
            "avg_pos": (s["pos_sum"] + (sims - s["make"]) * (field + 1)) / sims,
            "now_w": base_w.get(t, 0), "now_l": base_l.get(t, 0),
            "now_cw": base_cw.get(t, 0), "now_cl": base_cl.get(t, 0),
        }
    # how each watched game moves everyone's chance of making the field and of a top-4 seed
    swing = {}
    for k, (gid, _) in enumerate(watched):
        hw = [s for s in range(sims) if results[s][k]]
        aw = [s for s in range(sims) if not results[s][k]]
        ch = Counter(itertools.chain.from_iterable(made_by_sim[s] for s in hw))
        ca = Counter(itertools.chain.from_iterable(made_by_sim[s] for s in aw))
        nh, na = max(1, len(hw)), max(1, len(aw))
        swing[gid] = {"n_home": len(hw), "n_away": len(aw),
                      "if_home": {t: c / nh for t, c in ch.items()},
                      "if_away": {t: c / na for t, c in ca.items()},
                      "top4_if_home": {t: c / nh for t, c in Counter(itertools.chain.from_iterable(top4_by_sim[s] for s in hw)).items()},
                      "top4_if_away": {t: c / na for t, c in Counter(itertools.chain.from_iterable(top4_by_sim[s] for s in aw)).items()}}
    return {"teams": out, "swing": swing, "n": sims, "ct_rounds": ct_rounds}
