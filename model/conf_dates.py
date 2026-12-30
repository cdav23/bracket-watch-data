"""Display-only facts for the conference tournament brackets: venue, dates by
round, who hosts campus rounds, and the short format + source line shown under
each bracket's title. Nothing here feeds the model.

Per conference key (as in conf_tourneys.FORMATS) and gender ("m", "w", or "mw"
for both): site, span, days (one per round, first round to final; left out when
the league hasn't said which day each round is), hosts (one per round, campus
rounds only), fmt, src."""

DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def d(day):
    """'Tue Mar 9' for a day in March 2027 (March 1, 2027 is a Monday)."""
    return f"{DOW[(day - 1) % 7]} Mar {day}"


def run(first, n):
    return [d(first + k) for k in range(n)]


HIGHER = "higher seed hosts"

WHEN = {
    "acc": {
        "m": dict(site="Greensboro, N.C.", span="Tue–Sat, Mar 9–13", days=run(9, 5),
                  fmt="15 of 18; 12v13, 10v15, 11v14 first; 5–9 byes, 1–4 double byes", src="official ACC 2027 men's bracket"),
        "w": dict(site="Charlotte, N.C.", span="Wed–Sun, Mar 3–7", days=run(3, 5),
                  fmt="15 of 18; 12v13, 10v15, 11v14 first; 5–9 byes, 1–4 double byes", src="official ACC 2027 women's bracket"),
    },
    "big10": {
        "m": dict(site="Gainbridge Fieldhouse, Indianapolis", span="Tue–Sun, Mar 9–14", days=run(9, 6),
                  fmt="all 18; 15–18 first, 9–14 one bye, 5–8 two, 1–4 three", src="official Big Ten 2027 tournament information"),
        "w": dict(site="T-Mobile Arena, Las Vegas", span="Wed–Sun, Mar 3–7", days=run(3, 5),
                  fmt="15 of 18; 10–15 first, 5–9 next, 1–4 double byes", src="official Big Ten 2027 tournament release"),
    },
    "big12": {
        "m": dict(site="T-Mobile Center, Kansas City", span="Tue–Sat, Mar 9–13", days=run(9, 5),
                  fmt="all 16; 1–4 double byes, 5–8 byes", src="dates: Big 12 schedule release 9/17/2026; bracket: hoopsHD 2027"),
        "w": dict(site="T-Mobile Center, Kansas City", span="Wed–Sun, Mar 3–7 (final Mon Mar 8 if BYU reaches it)", days=run(3, 5),
                  fmt="all 16; 1–4 double byes, 5–8 byes", src="official Big 12 2027 tournament page"),
    },
    "sec": {
        "m": dict(site="Nashville", fmt="all 16; 1–4 double byes, 5–8 byes", src="official SEC Commissioner's Regulations 2026-27"),
        "w": dict(site="Greenville, S.C.", fmt="all 16; 1–4 double byes, 5–8 byes", src="official SEC Commissioner's Regulations 2026-27"),
    },
    "bige": {
        "m": dict(site="Madison Square Garden, New York", span="Wed–Sat, Mar 10–13", days=run(10, 4),
                  fmt="all 11; 8v9, 7v10, 6v11 first; 1 v 8/9, 4v5, 2 v 7/10, 3 v 6/11", src="official Big East 2027 tournament page"),
        "w": dict(site="Mohegan Sun Arena, Uncasville, Conn.", span="Fri–Mon, Mar 5–8", days=run(5, 4),
                  fmt="all 11; 8v9, 7v10, 6v11 first; 1 v 8/9, 4v5, 2 v 7/10, 3 v 6/11", src="official Big East 2026-27 WBB media guide"),
    },
    "atl10": {
        "m": dict(site="Barclays Center, Brooklyn", span="Wed–Sun, Mar 10–14", days=run(10, 5),
                  fmt="all 14; 12v13 and 11v14 first; 5–10 enter in round 2, 1–4 in the quarters", src="official A10 2027 tournament page"),
        "w": dict(site="Henrico Sports & Events Center, Henrico, Va.", span="Wed–Sun, Mar 3–7", days=run(3, 5),
                  fmt="all 14; 2 first-round games, 4 second-round, 1–4 double byes", src="official A10 2027 tournament release 11/18/2026"),
    },
    "mwest": {
        "mw": dict(site="Las Vegas", fmt="all 10, top 6 byes", src="MW announcement 7/23/2026"),
    },
    "pac12": {
        "mw": dict(site="MGM Grand Garden Arena, Las Vegas", span="Tue–Sat, Mar 9–13", days=run(9, 5),
                   fmt="all 9; 8 v 9 play-in, 1–2 to the semis, 3–4 to the quarters", src="official Pac-12 tournament release 12/7/2026"),
    },
    "wcc": {
        "m": dict(site="Orleans Arena, Las Vegas", span="Fri–Tue, Mar 5–9", days=[d(5), d(7), d(8), d(9)],
                  fmt="all 10; 8v9 and 7v10 first; 1 v 8/9, 4v5, 2 v 7/10, 3v6 in the quarters", src="official WCC 2027 championship page"),
        "w": dict(site="Orleans Arena, Las Vegas", span="Fri–Tue, Mar 5–9", days=[d(5), d(6), d(8), d(9)],
                  fmt="all 10; 8v9 and 7v10 first; 1 v 8/9, 4v5, 2 v 7/10, 3v6 in the quarters", src="official WCC 2027 championship page"),
    },
    "swac": {
        "mw": dict(site=None, fmt="top 10; ladder: 1–2 to the semis, 3–4 to the quarters, 5–6 to the 2nd round", src="SWAC 6/11/2026"),
    },
    "bigw": {
        "mw": dict(site="Henderson, Nev.", fmt="top 8 of 12; 1–2 to the semis, 3–4 to the quarters", src="Big West 7/29/2026"),
    },
    "bsky": {
        "mw": dict(site="Boise, Idaho", fmt="all 11; 10 v 11, winner plays 9; 7 v 8; the 1 seed plays the 9 side, 2 the 7/8 winner; 3v6, 4v5",
                   src="official Big Sky 2027 bracket, men + women"),
    },
    "ASUN": {
        "m": dict(site="Jacksonville, Fla.", span="Thu–Sun, Mar 4–7", days=run(4, 4),
                  fmt="top 8; ladder: 5v8 and 6v7, then 4 and 3, then 1 and 2 in the semis", src="official ASUN 2027 men's bracket"),
        "w": dict(site="Jacksonville, Fla.", span="Thu–Mon, Mar 4–8",
                  fmt="top 8; ladder: 5v8 and 6v7, then 4 and 3, then 1 and 2 in the semis", src="official ASUN 2027 women's bracket"),
    },
    "neast": {
        "mw": dict(site="Campus sites", hosts_all=HIGHER,
                   fmt="top 8 of 9, higher seed hosts; Mercyhurst and New Haven can play but can't get the NCAA bid", src="NEC 7/24/2026"),
    },
    "hor": {
        "m": dict(site="Campus sites, then Noblesville, Ind.",
                  fmt="11 (Detroit Mercy banned, APR); 10v11 Mar 1 and the 1st round (1 v 10/11, 2v9, 3v8, 4v7, 5v6) on campus; "
                      "then re-seeded: two lowest left play, then 1 v lowest, 2 v 3", src="official Horizon 2027 bracket announcement, 9/17/2026"),
        "w": dict(site="Campus sites, then Noblesville, Ind.",
                  fmt="all 12; 1st round on campus at the better seed (1v12 … 6v7), then re-seeded once: 3rd-worst v 2nd-worst and "
                      "3rd-best v worst winner, best and 2nd-best winners to the semis", src="official Horizon 2027 women's bracket"),
    },
    "UAC": {
        "m": dict(site="Credit Union of Texas Event Center, Allen, Texas", span="Wed–Sat, Mar 10–13", days=run(10, 4),
                  fmt="top 8 of 9; 5v8 and 6v7 first, 4 and 3 next, 1 and 2 in the semis; entry by conference record, seeds by team "
                      "metrics (old WAC rule; our rating stands in)", src="official UAC 2027 brackets, 12/3/2026"),
        "w": dict(site="Credit Union of Texas Event Center, Allen, Texas", span="Wed–Sun, Mar 10–14", days=run(10, 3) + [d(14)],
                  fmt="top 8 of 9; 5v8 and 6v7 first, 4 and 3 next, 1 and 2 in the semis; entry by conference record, seeds by team "
                      "metrics (old WAC rule; our rating stands in)", src="official UAC 2027 brackets, 12/3/2026"),
    },
    "aeast": {
        "m": dict(site="Campus sites", span="Mar 6–13", days=[d(6), d(9), d(13)],
                  hosts=[HIGHER, "two highest seeds left host", "highest seed left hosts"],
                  fmt="top 8 of 9; quarters at the higher seed, then RE-SEEDED for the semis", src="official America East 2026-27 championship schedule"),
        "w": dict(site="Campus sites", hosts_all=HIGHER,
                  fmt="top 8 of 9, higher seed hosts, re-seeded semis", src="official America East 2026-27 championship schedule"),
    },
    "American": {
        "m": dict(site="Yuengling Center, Tampa", span="Wed–Sun, Mar 10–14", days=run(10, 5),
                  fmt="top 10 of 13; 7–10 first, 5–6 byes to the second round, 3–4 to the quarters, 1–2 to the semis",
                  src="official American schedule release 9/30/2026"),
        "w": dict(site="Yuengling Center, Tampa", span="Tue–Sat, Mar 9–13", days=run(9, 5),
                  fmt="top 10 of 13; 7–10 first, 5–6 byes to the second round, 3–4 to the quarters, 1–2 to the semis",
                  src="official American schedule release 9/30/2026"),
    },
    "Metro": {
        "m": dict(site="Atlantic City, N.J.", span="Thu–Tue, Mar 4–9",
                  fmt="top 10 of 13; 8v9 and 7v10 first, 1–6 byes, 1 and 2 play the first-round winners", src="official Metro 2027 bracket"),
        "w": dict(site="Atlantic City, N.J.", span="Thu–Mon, Mar 4–8",
                  fmt="top 10 of 13; 8v9 and 7v10 first, 1–6 byes, 1 and 2 play the first-round winners", src="official Metro 2027 bracket"),
    },
    "belt": {
        "m": dict(site="Pensacola Bay Center, Pensacola, Fla.", span="Tue–Mon, Mar 2–8", days=run(2, 7),
                  fmt="all 14; six-round ladder: 12v13 and 11v14 first, 1–2 enter in the semis", src="official Sun Belt 2027 championship page"),
        "w": dict(site="Pensacola Bay Center, Pensacola, Fla.", span="Tue–Mon, Mar 2–8", days=run(2, 7),
                  fmt="all 14; six-round ladder, 1–2 enter in the semis", src="official Sun Belt 2027 championships"),
    },
    "bsou": {
        "m": dict(site="Freedom Hall, Johnson City, Tenn.", span="Wed–Sun, Mar 3–7", days=[d(3), d(5), d(6), d(7)],
                  fmt="all 9; 8v9 first, then the quarters", src="official Big South release 4/17/2026"),
        "w": dict(site="Freedom Hall, Johnson City, Tenn.", span="Wed–Sun, Mar 3–7", days=[d(3), d(4), d(6), d(7)],
                  fmt="all 9; 8v9 first, then the quarters", src="official Big South release 4/17/2026"),
    },
    "col": {
        "m": dict(site="CareFirst Arena, Washington, D.C.", span="Fri–Tue, Mar 5–9", days=run(5, 5),
                  fmt="all 13; 12v13 first, 5–11 round 2, 1–4 the quarters", src="dates: CAA release; bracket: hoopsHD 2027 (CAA hasn't posted its format)"),
        "w": dict(site="CareFirst Arena, Washington, D.C.", span="Wed–Sun, Mar 10–14", days=run(10, 5),
                  fmt="all 13; same as the men's", src="dates: CAA release (CAA hasn't posted its format)"),
    },
    "ivy": {
        "mw": dict(site="The Palestra, Philadelphia", span="Fri–Sun, Mar 12–14", fmt="top 4 (Ivy Madness)",
                   src="official Ivy League 2026-27 dates & sites"),
    },
    "land": {
        "m": dict(site="Lake Charles, La.", span="Sun–Wed, Mar 7–10", days=run(7, 4),
                  fmt="top 8 of 12; ladder", src="dates: Southland calendar; bracket: hoopsHD 2027 (Southland hasn't posted its format)"),
        "w": dict(site="Lake Charles, La.", span="Mon–Thu, Mar 8–11", days=run(8, 4),
                  fmt="top 8 of 12; ladder, same as the men's", src="dates: Southland calendar (Southland hasn't posted its format)"),
    },
    "meac": {
        "mw": dict(site="Norfolk Scope, Norfolk, Va.", span="Wed–Sat, Mar 10–13", days=["Wed–Thu Mar 10–11", d(12), d(13)],
                   fmt="all 8; quarters 1v8 and 2v7 Mar 10, 3v6 and 4v5 Mar 11", src="official MEAC 2027 tournament manual, 11/13/2026"),
    },
    "midam": {
        "m": dict(site="Rocket Arena, Cleveland", span="Wed–Sat, Mar 10–13", days=run(10, 4),
                  fmt="top 8; ladder: 5v8 and 6v7, then 4 and 3, then 1 and 2 in the semis (changed from 2026's straight 8-team bracket)",
                  src="official MAC 2027 men's bracket, 8/27/2026"),
        "w": dict(site="Rocket Arena, Cleveland", span="Wed–Sat, Mar 10–13", days=run(10, 4),
                  fmt="top 8; ladder: 5v8, 6v7, then 4 and 3, then 1 and 2 in the semis", src="official MAC 2027 women's bracket"),
    },
    "mvc": {
        "m": dict(site="Enterprise Center, St. Louis (Arch Madness)", span="Wed–Sun, Mar 3–7, men + women the same week",
                  fmt="top 10 of 11; 3–10 play first, 1 and 2 straight to the semis", src="official MVC Board statement 6/22/2026"),
        "w": dict(site="Enterprise Center, St. Louis", span="Wed–Sun, Mar 3–7, men + women the same week",
                  fmt="top 10 of 11; same as the men's", src="official MVC Board statement 6/22/2026"),
    },
    "pat": {
        "m": dict(site="Campus sites", span="Mar 2–10", days=[d(2), d(4), d(7), d(10)], hosts_all=HIGHER,
                  fmt="all 10, higher seed hosts every round; 7 hosts 10 and 8 hosts 9 first", src="official Patriot League 2026-27 championship schedule"),
        "w": dict(site="Campus sites", span="Mar 1–9", days=[d(1), d(3), d(6), d(9)], hosts_all=HIGHER,
                  fmt="all 10, higher seed hosts every round; 7 hosts 10 and 8 hosts 9 first", src="official Patriot League 2026-27 championship schedule"),
    },
    "usa": {
        "m": dict(site="Huntsville, Ala.", fmt="all 10; 8v9 and 7v10 first, 1–6 byes", src="CUSA 2027 bracket"),
        "w": dict(site="Huntsville, Ala.", fmt="all 10; 8v9 and 7v10 first, 1–6 byes", src="official CUSA 2027 women's bracket"),
    },
    "ovc": {
        "mw": dict(site=None, fmt="top 8 of 9; ladder: 5v8, 6v7, then 4 and 3, then 1 and 2 in the semis", src="OVC 2027 schedule"),
    },
    "summ": {
        "mw": dict(site="Denny Sanford PREMIER Center, Sioux Falls, S.D.", span="Thu–Sun, Mar 4–7", days=["Thu–Fri Mar 4–5", d(6), d(7)],
                   fmt="all 8, straight quarterfinals; 1v8 and 2v7 Thu, 4v5 and 3v6 Fri", src="official Summit League 2027 bracket"),
    },
    "south": {
        "m": dict(site="Asheville, N.C.", fmt="all 11; 10v11, 8v9, 6v7 first; 1 plays the 10/11 winner, 2 the 8/9 winner, 3 the 6/7 winner, 4v5",
                  src="SoCon 2027 bracket"),
        "w": dict(site="Asheville, N.C.", fmt="all 9; 8v9 first, winner plays 1", src="SoCon 2027 bracket"),
    },
}


def when(conf, g):
    """This gender's entry for a conference, or None."""
    e = WHEN.get(conf) or {}
    return e.get(g) or e.get("mw")


def round_names(n):
    """Column headers for an n-round bracket: First round ... Quarterfinals, Semifinals, Final."""
    end = ["Quarterfinals", "Semifinals", "Final"][-n:] if n else []
    start = ["First round", "Second round", "Third round", "Fourth round"]
    return start[:max(0, n - len(end))] + end
