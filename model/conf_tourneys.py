#!/usr/bin/env python3
"""Conference tournament formats for 2026-27 (season 2027), men's and women's,
and the bracket engine that plays them.

Each format:
  n       - how many teams qualify (None = all eligible members)
  rounds  - FIXED bracket: the seeds entering in each round, e.g. the ACC's
            [[10..15], [5..9], [1..4]]. In every round the teams still alive
            are paired best slot vs worst slot, where a winner keeps the
            better seed of its game ("slot"). That reproduces the printed
            brackets: 1 plays the 8/9 winner, 4 plays the 5 side, and so on.
  bracket - EXPLICIT bracket instead, for ones that don't follow the slot
            rule (SoCon men): rounds of games, each (x, y) where x/y is a
            seed number or "Wn" = the winner of game n (counted from 0
            across all rounds, in order).
  then    - with reseed: after the re-seeded rounds, a fixed bracket (same form as
            "bracket") where numbers are positions among the teams left, best
            seed first (Horizon women: re-seeds once, then stays fixed).
  reseed  - RESEEDED bracket instead (Horizon): how many teams are left
            after each round; the teams left are re-sorted by seed each
            round, the top ones that don't need to play get byes, the rest
            play best vs worst.
  site    - "neutral" (one site), "home" (higher seed hosts every game), or
            a number k = higher seed hosts the first k rounds, neutral after.
  host    - team id whose home floor the neutral site is (gets home court).
  exclude - team ids not allowed in the conference tournament.
  seed    - "metrics": teams get in by conference record but are SEEDED by
            team metrics (the UAC, ex-WAC, since 2023); our rating stands in.
  early   - {round: best seeds} for a round split over two days: games won from
            those bracket spots are on the first day, so the winner has a day
            off before the next round (fixed "rounds" brackets only).
  sure    - True when the 2027 format was confirmed from the conference
            (or a 2027 bracket announcement); False = last season's format
            adjusted to the new membership, to check when brackets come out.
  src     - where it came from.

Formats checked 11/2/2026. Teams are seeded by conference record; ties use
head-to-head, then record against the teams above them in the standings,
then a coin flip (stand-in for the NET / coin-flip steps at the end of most
conferences' tiebreaker lists).

NCAA eligibility: schools still reclassifying to Division I can't receive an
NCAA bid. If one wins its conference tournament, the automatic bid goes to
the highest-seeded eligible team (how the ASUN and others have handled it)."""

R = lambda a, b: list(range(a, b + 1))   # noqa: E731  seeds a..b

# NCAA-ineligible in 2026-27 (reclassifying from Division II): ESPN ids.
# Confirmed ELIGIBLE (11/2/2026): Queens, Lindenwood, Southern Indiana,
# Stonehill, Le Moyne, East Texas A&M, St. Thomas.
NCAA_INELIGIBLE = {
    "2697",   # West Florida (ASUN) - NCAA-ineligible, confirmed 11/2/2026
    "2441",   # New Haven (NEC) - NCAA-ineligible but plays in the NEC tournament, confirmed 11/2/2026
    "2698",   # West Georgia (UAC) - NCAA-ineligible but plays in the UAC tournament, confirmed 11/2/2026
    "2385",   # Mercyhurst (NEC) - NCAA-ineligible but plays in the NEC tournament, confirmed 11/2/2026
}

# Ineligible for one gender only (APR postseason bans): {gender: {id}}
NCAA_INELIGIBLE_G = {
    "m": {"2174"},   # Detroit Mercy men - APR postseason ban, also out of the Horizon tournament (hoopsHD 2027)
    "w": set(),
}


def ineligible(g):
    return NCAA_INELIGIBLE | NCAA_INELIGIBLE_G.get(g, set())


BOTH = "mw"
FORMATS = {
    # ---- big conferences, membership unchanged: same format as 2026 ----
    "acc": {"m": dict(n=15, rounds=[R(10, 15), R(5, 9), R(1, 4)], site="neutral", sure=True,
                       src="15 of 18 in Greensboro, Mar 9-13; 12v13, 10v15, 11v14 first; 5-9 byes, 1-4 double byes (official ACC 2027 men's bracket)"),
        "w": dict(n=15, rounds=[R(10, 15), R(5, 9), R(1, 4)], site="neutral", sure=True,
                       src="15 of 18 in Charlotte, Mar 3-7; 12v13, 10v15, 11v14 first; 5-9 byes, 1-4 double byes (official ACC 2027 women's bracket)")},
    "big10": {"m": dict(n=None, rounds=[R(15, 18), R(9, 14), R(5, 8), R(1, 4)], site="neutral", sure=True,
                        src="all 18 at Gainbridge Fieldhouse, Indianapolis, Mar 9-14; 15-18 first, 9-14 one bye, 5-8 two, 1-4 three (official Big Ten 2027 tournament information)"),
              "w": dict(n=15, rounds=[R(10, 15), R(5, 9), R(1, 4)], site="neutral", sure=True,
                        src="15 of 18 at T-Mobile Arena, Las Vegas, Mar 3-7; 10-15 first, 5-9 next, 1-4 double byes (official Big Ten 2027 tournament release)")},
    "big12": {"m": dict(n=None, rounds=[R(9, 16), R(5, 8), R(1, 4)], site="neutral", sure=True,
                         src="all 16 at T-Mobile Center, Kansas City, Mar 9-13 (Big 12 schedule release 9/17/2026); 1-4 double byes, 5-8 byes (hoopsHD 2027 bracket)"),
        "w": dict(n=None, rounds=[R(9, 16), R(5, 8), R(1, 4)], site="neutral", sure=True,
                         src="all 16 at T-Mobile Center, Kansas City, Mar 3-7 (Mar 8 if BYU reaches the final); 1-4 double byes, 5-8 byes (official Big 12 2027 tournament page)")},
    "sec": {"m": dict(n=None, rounds=[R(9, 16), R(5, 8), R(1, 4)], site="neutral", sure=True,
                       src="all 16 in Nashville; 1-4 double byes, 5-8 byes (official SEC Commissioner's Regulations 2026-27)"),
        "w": dict(n=None, rounds=[R(9, 16), R(5, 8), R(1, 4)], site="neutral", sure=True,
                       src="all 16 in Greenville SC; 1-4 double byes, 5-8 byes (official SEC Commissioner's Regulations 2026-27)")},
    "bige": {"m": dict(n=None, rounds=[R(6, 11), R(1, 5)], site="neutral", sure=True,
                       src="all 11 at Madison Square Garden, Mar 10-13; 8v9, 7v10, 6v11 first; 1 v 8/9, 4v5, 2 v 7/10, 3 v 6/11 (official Big East 2027 tournament page)"),
             "w": dict(n=None, rounds=[R(6, 11), R(1, 5)], site="neutral", sure=True,
                       src="all 11 at Mohegan Sun Arena, Mar 5-8; 8v9, 7v10, 6v11 first; 1 v 8/9, 4v5, 2 v 7/10, 3 v 6/11 (official Big East 2026-27 WBB media guide)")},
    "atl10": {"m": dict(n=None, rounds=[R(11, 14), R(5, 10), R(1, 4)], site="neutral", sure=True,
                         src="all 14 at Barclays Center, Brooklyn, Mar 10-14; 12v13 and 11v14 first; 5-10 enter in round 2, 1-4 in the quarters (official A10 2027 tournament page)"),
        "w": dict(n=None, rounds=[R(11, 14), R(5, 10), R(1, 4)], site="neutral", sure=True,
                         src="all 14 at Henrico Sports & Events Center, Mar 3-7; 2 first-round games, 4 second-round, 1-4 double byes (official A10 2027 tournament release 11/18/2026)")},
    # ---- confirmed for 2027 by the conference ----
    "mwest": {BOTH: dict(n=None, rounds=[R(7, 10), R(1, 6)], site="neutral", sure=True,
                         src="all 10, top 6 byes, Las Vegas (MW announcement 7/23/2026)")},
    "pac12": {"m": dict(n=None, rounds=[R(8, 9), R(5, 7), R(3, 4), R(1, 2)], site="neutral", sure=True,
                         src="all 9 at MGM Grand Garden Arena, Mar 9-13; 8 v 9 play-in, 1-2 to semis, 3-4 to quarters (official Pac-12 tournament release 12/7/2026)"),
        "w": dict(n=None, rounds=[R(8, 9), R(5, 7), R(3, 4), R(1, 2)], site="neutral", sure=True,
                         src="all 9 at MGM Grand Garden Arena, Mar 9-13; 8 v 9 play-in, 1-2 to semis, 3-4 to quarters (official Pac-12 tournament release 12/7/2026)")},
    "wcc": {BOTH: dict(n=None, rounds=[R(7, 10), R(1, 6)], site="neutral", sure=True,
                       src="all 10 at Orleans Arena, Las Vegas, Mar 5-9; 8v9 and 7v10 first, 1 v 8/9, 4v5, 2 v 7/10, 3v6 in the quarters (official WCC 2027 championship page)")},
    "swac": {BOTH: dict(n=10, rounds=[R(7, 10), R(5, 6), R(3, 4), R(1, 2)], site="neutral", sure=True,
                        src="top 10; ladder: 1-2 to semis, 3-4 to quarters, 5-6 to 2nd round (SWAC 6/11/2026)")},
    "bigw": {BOTH: dict(n=8, rounds=[R(5, 8), R(3, 4), R(1, 2)], site="neutral", sure=True,
                        src="top 8 of 12, Henderson NV; 1-2 to semis, 3-4 to quarters (Big West 7/29/2026)")},
    "bsky": {BOTH: dict(n=None, site="neutral", sure=True,
                        bracket=[[(10, 11), (7, 8)],
                                 [(9, "W0")],
                                 [(1, "W2"), (4, 5), (3, 6), (2, "W1")],
                                 [("W3", "W4"), ("W5", "W6")],
                                 [("W7", "W8")]],
                        src="all 11 in Boise; 10 v 11, winner plays 9; 7 v 8; the 1 seed plays the 9 side, "
                            "2 the 7/8 winner; 3v6, 4v5 (official Big Sky 2027 bracket, men + women)")},
    "ASUN": {"m": dict(n=None, rounds=[R(5, 8), R(3, 4), R(1, 2)], site="neutral", sure=True,
                       src="all 8 in Jacksonville, March 4-7; ladder: 5v8 and 6v7, then 4 and 3, then 1 and 2 in the "
                           "semis (official ASUN 2027 men's bracket)"),
             "w": dict(n=None, rounds=[R(5, 8), R(3, 4), R(1, 2)], site="neutral", sure=True,
                       src="all 8 in Jacksonville, March 4-8; ladder: 5v8 and 6v7, then 4 and 3, then 1 and 2 in the "
                           "semis (official ASUN 2027 women's bracket)")},
    "neast": {BOTH: dict(n=8, rounds=[R(1, 8)], site="home", sure=True,
                         src="top 8 of 9, higher seed hosts (NEC 7/24/2026); Mercyhurst and New Haven can play but can't get the NCAA bid")},
    "hor": {"m": dict(n=None, reseed=[10, 5, 4, 2, 1], site=2, exclude={"2174"}, sure=True,
                      src="11 (Detroit Mercy banned - APR); 10v11 Mar 1 and 1st round (1 v 10/11, 2v9, 3v8, 4v7, 5v6) "
                          "on campus; then re-seeded: two lowest left play, then 1 v lowest, 2 v 3, in Noblesville "
                          "(official Horizon 2027 bracket announcement, 9/17/2026)"),
            "w": dict(n=None, reseed=[6], site=1, sure=True,
                      then=[[(4, 5), (3, 6)], [(1, "W0"), (2, "W1")], [("W2", "W3")]],
                      src="all 12; 1st round on campus at the better seed (1v12 ... 6v7), then RE-SEEDED once: "
                          "3rd-worst v 2nd-worst and 3rd-best v worst winner, best and 2nd-best winners to the semis; "
                          "Noblesville (official Horizon 2027 women's bracket)")},
    "UAC": {BOTH: dict(n=8, rounds=[R(5, 8), R(3, 4), R(1, 2)], site="neutral", seed="metrics", sure=True,
                       src="top 8 of 9 at Credit Union of Texas Event Center, Allen TX, Mar 10-14; 5v8 and 6v7 first, 4 and 3 next, 1 and 2 in the semis (official UAC 2027 brackets, 12/3/2026); entry by conference record, seeds by team metrics (old WAC rule; our rating stands in)")},
    # ---- last season's format, membership unchanged ----
    "aeast": {"m": dict(n=8, reseed=[4, 2, 1], site="home", sure=True,
                        src="top 8 of 9, higher seed hosts; quarters Mar 6, then RE-SEEDED: two highest seeds left host the semis Mar 9, final Mar 13 at the highest seed left (official America East 2026-27 championship schedule)"),
              "w": dict(n=8, reseed=[4, 2, 1], site="home", sure=True,
                        src="top 8 of 9, higher seed hosts, re-seeded semis (official America East 2026-27 championship schedule)")},
    "American": {"m": dict(n=10, rounds=[R(7, 10), R(5, 6), R(3, 4), R(1, 2)], site="neutral", sure=True,
                            src="top 10 of 13 at Yuengling Center, Tampa, Mar 10-14; 7-10 first, 5-6 byes to the second round, 3-4 to the quarters, 1-2 to the semis (official American schedule release 9/30/2026)"),
        "w": dict(n=10, rounds=[R(7, 10), R(5, 6), R(3, 4), R(1, 2)], site="neutral", sure=True,
                            src="top 10 of 13 at Yuengling Center, Tampa, Mar 9-13; 7-10 first, 5-6 byes to the second round, 3-4 to the quarters, 1-2 to the semis (official American schedule release 9/30/2026)")},
    "Metro": {"m": dict(n=10, rounds=[R(7, 10), R(1, 6)], site="neutral", sure=True, src="top 10 of 13 in Atlantic City, Mar 4-9; 8v9 and 7v10 first, 1-6 byes, 1 and 2 play the first-round winners (official Metro 2027 bracket)"),
        "w": dict(n=10, rounds=[R(7, 10), R(1, 6)], site="neutral", sure=True, src="top 10 of 13 in Atlantic City, Mar 4-8; 8v9 and 7v10 first, 1-6 byes, 1 and 2 play the first-round winners (official Metro 2027 bracket)")},
    "belt": {"m": dict(n=None, rounds=[R(11, 14), R(9, 10), R(7, 8), R(5, 6), R(3, 4), R(1, 2)], site="neutral", sure=True,
                        src="all 14 at Pensacola Bay Center, Mar 2-8; six-round ladder: 12v13 and 11v14 first, 1-2 enter in the semis (official Sun Belt 2027 championship page)"),
        "w": dict(n=None, rounds=[R(11, 14), R(9, 10), R(7, 8), R(5, 6), R(3, 4), R(1, 2)], site="neutral", sure=True,
                        src="all 14 at Pensacola Bay Center, Mar 2-8; six-round ladder, 1-2 enter in the semis (official Sun Belt 2027 championships)")},
    "bsou": {"m": dict(n=None, rounds=[R(8, 9), R(1, 7)], site="neutral", sure=True, src="all 9 at Freedom Hall, Johnson City TN, Mar 3-7; 8v9 first, then quarters (official Big South release 4/17/2026)"),
        "w": dict(n=None, rounds=[R(8, 9), R(1, 7)], site="neutral", sure=True, src="all 9 at Freedom Hall, Johnson City TN, Mar 3-7; 8v9 first, then quarters Mar 4 (official Big South release 4/17/2026)")},
    "col": {"m": dict(n=None, rounds=[R(12, 13), R(5, 11), R(1, 4)], site="neutral", sure=True, src="all 13 at CareFirst Arena, Washington DC, Mar 5-9 (CAA dates release); 12v13 first, 5-11 round 2, 1-4 quarters (hoopsHD 2027 bracket; format not posted by the CAA yet)"),
        "w": dict(n=None, rounds=[R(12, 13), R(5, 11), R(1, 4)], site="neutral", sure=True, src="all 13 at CareFirst Arena, Washington DC, Mar 10-14 (CAA dates release); same as the men's (format not posted by the CAA yet)")},
    "ivy": {"m": dict(n=4, rounds=[R(1, 4)], site="neutral", sure=True, src="top 4 (Ivy Madness) at the Palestra, Philadelphia, Mar 12-14 (official Ivy League 2026-27 dates & sites)"),
        "w": dict(n=4, rounds=[R(1, 4)], site="neutral", sure=True, src="top 4 (Ivy Madness) at the Palestra, Philadelphia, Mar 12-14 (official Ivy League 2026-27 dates & sites)")},
    "land": {"m": dict(n=8, rounds=[R(5, 8), R(3, 4), R(1, 2)], site="neutral", sure=True, src="top 8 of 12 at Lake Charles, Mar 7-10, semis Mar 9 (Southland calendar); ladder (hoopsHD 2027 bracket; format not posted by the Southland yet)"),
        "w": dict(n=8, rounds=[R(5, 8), R(3, 4), R(1, 2)], site="neutral", sure=True, src="top 8 of 12 at Lake Charles, Mar 8-11 (Southland calendar); ladder, same as the men's (format not posted by the Southland yet)")},
    "meac": {"m": dict(n=None, rounds=[R(1, 8)], site="neutral", sure=True, src="all 8 at Norfolk Scope; quarters Mar 10 (1v8, 2v7) and Mar 11 (3v6, 4v5), semis Mar 12, final Mar 13 (official MEAC 2027 tournament manual, 11/13/2026)"),
        "w": dict(n=None, rounds=[R(1, 8)], site="neutral", sure=True, src="all 8 at Norfolk Scope; quarters Mar 10 (1v8, 2v7) and Mar 11 (3v6, 4v5), semis Mar 12, final Mar 13 (official MEAC 2027 tournament manual, 11/13/2026)")},
    "midam": {"m": dict(n=8, rounds=[R(5, 8), R(3, 4), R(1, 2)], site="neutral", sure=True,
                        src="top 8 at Rocket Arena, Cleveland, March 10-13; ladder: 5v8 and 6v7, then 4 and 3, then 1 and 2 in the semis "
                            "(official MAC 2027 men's bracket, 8/27/2026; CHANGED from 2026's straight 8-team bracket)"),
              "w": dict(n=8, rounds=[R(5, 8), R(3, 4), R(1, 2)], site="neutral", sure=True,
                        src="top 8 at Rocket Arena, Cleveland, March 10-13; ladder: 5v8, 6v7, then 4 and 3, then 1 and 2 "
                            "in the semis (official MAC 2027 women's bracket)")},
    "mvc": {"m": dict(n=10, rounds=[R(3, 10), [], R(1, 2)], site="neutral", sure=True,
                      src="top 10 of 11, Arch Madness at Enterprise Center, St. Louis, March 3-7, men + women the same week; 3-10 play first, 1 and 2 straight to the semis, 10 teams over 4 days (official MVC Board statement 6/22/2026)"),
            "w": dict(n=10, rounds=[R(3, 10), [], R(1, 2)], site="neutral", sure=True,
                      src="top 10 of 11 at Enterprise Center, St. Louis, March 3-7 (moved from Coralville); same as the men's: 3-10 play first, 1 and 2 straight to the semis (official MVC Board statement 6/22/2026)")},
    "pat": {"m": dict(n=None, rounds=[R(7, 10), R(1, 6)], site="home", sure=True, src="all 10 on campus, higher seed hosts every round; 7 hosts 10 and 8 hosts 9 Mar 2, quarters Mar 4, semis Mar 7, final Mar 10 (official Patriot League 2026-27 championship schedule)"),
        "w": dict(n=None, rounds=[R(7, 10), R(1, 6)], site="home", sure=True, src="all 10 on campus, higher seed hosts every round; 7 hosts 10 and 8 hosts 9 Mar 1, quarters Mar 3, semis Mar 6, final Mar 9 (official Patriot League 2026-27 championship schedule)")},
    # ---- membership changed, format not yet announced: last season's shape stretched to fit ----
    # ---- membership changed; 2027 brackets checked 11/2 (CUSA + SoCon bracket PDFs, OVC schedule, Summit) ----
    "usa": {"m": dict(n=None, rounds=[R(7, 10), R(1, 6)], site="neutral", sure=True,
                      src="all 10 in Huntsville; 8v9 and 7v10 first, 1-6 byes (CUSA 2027 bracket)"),
            "w": dict(n=None, rounds=[R(7, 10), R(1, 6)], site="neutral", sure=True,
                      src="all 10 in Huntsville; 8v9 and 7v10 first, 1-6 byes (official CUSA 2027 women's bracket)")},
    "ovc": {BOTH: dict(n=8, rounds=[R(5, 8), R(3, 4), R(1, 2)], site="neutral", sure=True,
                       src="top 8 of 9; ladder: 5v8, 6v7, then 4 and 3, then 1 and 2 in the semis (OVC 2027 schedule)")},
    "summ": {BOTH: dict(n=None, rounds=[R(1, 8)], early={0: (1, 2)}, site="neutral", sure=True,
                        src="all 8 in Sioux Falls, Mar 4-7, straight quarterfinals; 1v8 and 2v7 Thu, 4v5 and 3v6 Fri (official Summit 2027 bracket)")},
    "south": {"m": dict(n=None, site="neutral", sure=True,
                        bracket=[[(10, 11), (8, 9), (6, 7)],
                                 [(1, "W0"), (4, 5), (2, "W1"), (3, "W2")],
                                 [("W3", "W4"), ("W5", "W6")],
                                 [("W7", "W8")]],
                        src="all 11 in Asheville; 10v11, 8v9, 6v7 first; 1 plays the 10/11 winner, 2 the 8/9 winner, "
                            "3 the 6/7 winner, 4v5 (SoCon 2027 bracket)"),
              "w": dict(n=None, rounds=[R(8, 9), R(1, 7)], site="neutral", sure=True,
                        src="all 9 in Asheville; 8v9 first, winner plays 1 (SoCon 2027 bracket)")},
}


def fmt(conf_abbr, g):
    f = FORMATS.get(conf_abbr, {})
    return f.get(g) or f.get(BOTH)


def default_format(size):
    """A conference with no entry: everyone in, a standard bracket with byes for the top seeds."""
    p = 1
    while p * 2 <= size:
        p *= 2
    if p == size:
        return dict(n=None, rounds=[R(1, size)], site="neutral", sure=False, src="default")
    extra = size - p                       # play-in games needed
    return dict(n=None, rounds=[R(p - extra + 1, size), R(1, p - extra)], site="neutral", sure=False, src="default")


def play(f, order, game, known=None, out=(), strength=None, log=None, rest=False):
    """Play one conference tournament.
    f      - a format dict
    order  - the conference's teams in seed order (after excluded teams are removed)
    game   - game(x, y, x_home) -> winner; x_home True = x has home court,
             None = neutral floor
    known  - {frozenset((a, b)): winner} of games already played, used as is
    strength - team -> rating, for formats seeded by metrics
    out    - teams already knocked out of the real tournament: they lose any
             game the simulated bracket gives them against a team still alive
             (keeps the real results even where our seeding differs a bit)
    rest   - True: game() also gets tired=(x_tired, y_tired), a team being tired when it
             played the round before and both rounds are on a neutral floor (those
             are played on consecutive days; campus rounds usually are not)
    log    - optional dict, filled with "seed" {team: tournament seed},
             "reach" {team: furthest round alive in, counting from 0; byes
             count as alive; the champion gets "rounds"} and "rounds"
    Returns (champion, runner-up)."""
    seeds = order[:f.get("n") or len(order)]
    if f.get("seed") == "metrics" and strength:
        seeds.sort(key=lambda t: -strength(t))
    seed_of = {t: i + 1 for i, t in enumerate(seeds)}
    reach = {}

    def done(champ, runner, n_rounds):
        if log is not None:
            reach[champ] = n_rounds
            log["seed"], log["reach"], log["rounds"] = seed_of, reach, n_rounds
        return champ, runner
    site = f.get("site", "neutral")
    host = f.get("host")
    known = known or {}

    played = {}                     # team -> last round it played in

    def neutral_round(r):
        return r >= 0 and (site == "neutral" or (isinstance(site, int) and r >= site))

    def one(a, b, rnd):
        w = _one(a, b, rnd)
        played[a] = played[b] = rnd
        return w

    def _one(a, b, rnd):
        # a = better seed; game(x, y, x_home) -> winner, x_home None = neutral floor
        k = known.get(frozenset((a, b)))
        if k:
            return k
        if (a in out) != (b in out):
            return b if a in out else a
        if log is not None:
            log["rnd"] = rnd              # round of the game being played, for game callbacks
        kw = {}
        if rest and neutral_round(rnd) and neutral_round(rnd - 1):
            ta, tb = played.get(a) == rnd - 1, played.get(b) == rnd - 1
            if ta != tb:
                kw = {"tired": (ta, tb)}
        if site == "home" or (isinstance(site, int) and rnd < site):
            return game(a, b, True, **kw)
        if host == b:
            return game(b, a, True, **({"tired": kw["tired"][::-1]} if kw else {}))
        return game(a, b, True if host == a else None, **kw)

    if "bracket" in f:
        winners, last = [], None
        for rnd, games in enumerate(f["bracket"]):
            for x, y in games:
                tx = winners[int(x[1:])] if isinstance(x, str) else (seeds[x - 1] if x <= len(seeds) else None)
                ty = winners[int(y[1:])] if isinstance(y, str) else (seeds[y - 1] if y <= len(seeds) else None)
                for t, v in ((tx, x), (ty, y)):
                    if t is not None and not isinstance(v, str):
                        reach[t] = rnd                # enters here (alive through the earlier rounds: a bye)
                if tx is None or ty is None:          # a missing seed: the other side advances
                    winners.append(tx or ty)
                    reach[tx or ty] = rnd + 1
                    continue
                a, b = (tx, ty) if seed_of[tx] < seed_of[ty] else (ty, tx)
                w = one(a, b, rnd)
                winners.append(w)
                reach[w] = rnd + 1
                last = (w, b if w == a else a)
        return done(winners[-1], (last[1] if last else None), len(f["bracket"]))

    if "reseed" in f:
        alive = list(seeds)
        for t in alive:
            reach[t] = 0
        last = None
        for rnd, left in enumerate(f["reseed"]):
            alive.sort(key=lambda t: seed_of[t])
            ng = max(0, len(alive) - left)
            byes = alive[:len(alive) - 2 * ng]
            pool = alive[len(byes):]
            nxt = list(byes)
            for i in range(ng):
                a, b = pool[i], pool[-1 - i]
                w = one(a, b, rnd)
                nxt.append(w)
                last = (w, b if w == a else a)
            for t in nxt:
                reach[t] = rnd + 1
            alive = nxt
        if f.get("then"):
            pos = sorted(alive, key=lambda t: seed_of[t])
            base = len(f["reseed"])
            winners = []
            for k, games in enumerate(f["then"]):
                rnd = base + k
                for x, y in games:
                    tx = winners[int(x[1:])] if isinstance(x, str) else (pos[x - 1] if x <= len(pos) else None)
                    ty = winners[int(y[1:])] if isinstance(y, str) else (pos[y - 1] if y <= len(pos) else None)
                    if tx is None or ty is None:
                        winners.append(tx or ty)
                        reach[tx or ty] = rnd + 1
                        continue
                    a, b = (tx, ty) if seed_of[tx] < seed_of[ty] else (ty, tx)
                    w = one(a, b, rnd)
                    winners.append(w)
                    reach[w] = rnd + 1
                    last = (w, b if w == a else a)
            return done(winners[-1], (last[1] if last else None), base + len(f["then"]))
        return done(alive[0], (last[1] if last else None), len(f["reseed"]))

    # fixed bracket: slot -> team
    slot = {}
    rounds = f["rounds"]
    early = f.get("early") or {}
    rnd = 0
    last = None
    while True:
        if rnd < len(rounds):
            for s in rounds[rnd]:
                if s <= len(seeds):
                    slot[s] = seeds[s - 1]
                    reach[seeds[s - 1]] = rnd
        elif len(slot) <= 1:
            break
        live = sorted(slot)
        nxt = {}
        if len(live) % 2:            # a seed is missing (fewer teams than the format): its opponent, the best slot, waits
            nxt[live[0]] = slot[live[0]]
            live = live[1:]
        for i in range(len(live) // 2):
            sa, sb = live[i], live[-1 - i]
            a, b = slot[sa], slot[sb]
            w = one(a, b, rnd)
            if sa in early.get(rnd, ()):
                played[w] = None         # won on the round's first day: rested for the next one
            nxt[sa] = w
            last = (w, b if w == a else a)
        slot = nxt
        for t in slot.values():
            reach[t] = rnd + 1
        rnd += 1
        if rnd >= len(rounds) and len(slot) == 1:
            break
    champ = next(iter(slot.values()))
    return done(champ, (last[1] if last else None), rnd)
