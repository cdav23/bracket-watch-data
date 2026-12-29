#!/usr/bin/env python3
"""Data for the college basketball predictor (men's and women's): every
Division I game day from ESPN's scoreboard, and the teams + conferences
from ESPN's standings. Finished days are cached on disk so a full season
is fetched only once. Stdlib only.

Seasons are named by the year they END in (2027 = the 2026-27 season),
the same way ESPN, the NCAA and Warren Nolan name them."""

import json
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
SPORT = {"m": "mens-college-basketball", "w": "womens-college-basketball"}
GENDER_NAME = {"m": "Men's", "w": "Women's"}
SCOREBOARD = "https://site.api.espn.com/apis/site/v2/sports/basketball/{sport}/scoreboard?dates={ymd}&groups=50&limit=500"
STANDINGS = "https://site.web.api.espn.com/apis/v2/sports/basketball/{sport}/standings?season={season}&level=3"
TEAMS = "https://site.api.espn.com/apis/site/v2/sports/basketball/{sport}/teams?limit=500"
RANKINGS = "https://site.api.espn.com/apis/site/v2/sports/basketball/{sport}/rankings"
CORE_RANKINGS = "https://sports.core.api.espn.com/v2/sports/basketball/leagues/{sport}/rankings"
UA = "curl/8.21.0"
OPEN_DAY = (11, 1)      # first day looked at (month, day) in the year before the season's end year
CLOSE_DAY = (4, 10)     # last day looked at, in the end year
UPCOMING_TTL = 6 * 3600  # how long a not-yet-played day is kept before it is fetched again
TEAMS_TTL = 24 * 3600


def get(url, timeout=40, tries=3):
    last = None
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=timeout) as r:
                return r.read().decode("utf-8", errors="replace")
        except Exception as e:  # network blips: wait and try again
            last = e
            time.sleep(2 + 3 * i)
    raise last


def read_json(path):
    """A cached JSON file, or None if it is missing or unreadable."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_json(path, obj, fetched=True):
    """Write via a temp file so an interrupted save never leaves a broken cache.
    fetched: also record the download time in data/fetched.json (see file_age)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj), encoding="utf-8")
    tmp.replace(path)
    if fetched:
        idx = read_json(FETCHED) or {}
        idx[_key(path)] = time.time()
        write_json(FETCHED, idx, fetched=False)


# When each cached file was downloaded. File timestamps can't be trusted for
# that: a fresh git checkout (the scheduled GitHub build) stamps every file
# with the checkout time, so old caches would look new forever.
FETCHED = DATA / "fetched.json"


def _key(path):
    try:
        return Path(path).resolve().relative_to(DATA.resolve()).as_posix()
    except ValueError:
        return str(path)


def file_age(path):
    """Seconds since a cached file was downloaded; files from before the index
    count as old (fetched again on the next look)."""
    t = (read_json(FETCHED) or {}).get(_key(path))
    return time.time() - t if t else float("inf")


def season_of(d):
    """The season (end year) a date belongs to: Nov-Dec count toward the next year."""
    return d.year + 1 if d.month >= 7 else d.year


def season_days(season):
    d = date(season - 1, *OPEN_DAY)
    end = date(season, *CLOSE_DAY)
    while d <= end:
        yield d
        d += timedelta(days=1)

# ---------- teams ----------

def teams(g, season, refresh=False):
    """{team id: {name, short, abbr, conf (id), conf_name, conf_abbr}} for
    every Division I team, from ESPN's standings for that season."""
    path = DATA / f"teams_{g}_{season}.json"
    if path.exists() and not refresh:
        age = file_age(path)
        cached = read_json(path)
        if cached and (season < season_of(date.today()) or age < TEAMS_TTL):
            return cached
    d = json.loads(get(STANDINGS.format(sport=SPORT[g], season=season)))
    out = {}
    for c in d.get("children", []):
        for e in c.get("standings", {}).get("entries", []):
            t = e["team"]
            out[str(t["id"])] = {
                "name": t.get("displayName") or t.get("name"),
                "short": t.get("shortDisplayName") or t.get("location") or t.get("name"),
                "abbr": t.get("abbreviation", ""),
                "conf": str(c.get("id")),
                "conf_name": c.get("name", ""),
                "conf_abbr": c.get("abbreviation", ""),
            }
    if len(out) < 300:
        raise RuntimeError(f"ESPN standings gave only {len(out)} {GENDER_NAME[g]} teams for {season}")
    # colors (and a cleaner abbreviation) from ESPN's team list; a few teams aren't on it
    try:
        lst = json.loads(get(TEAMS.format(sport=SPORT[g])))
        for x in (t["team"] for s in lst["sports"] for l in s["leagues"] for t in l["teams"]):
            o = out.get(str(x["id"]))
            if o:
                o["color"] = x.get("color") or ""
                o["alt"] = x.get("alternateColor") or ""
                o["abbr"] = x.get("abbreviation") or o["abbr"]
    except Exception:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json(path, out)
    return out

def polls(g):
    """The current AP poll: ({team id: rank}, "AP Top 25 Preseason"-style label)."""
    d = json.loads(get(RANKINGS.format(sport=SPORT[g])))
    for r in d.get("rankings", []):
        if r.get("type") == "ap":
            ranks = {str(x["team"]["id"]): x["current"] for x in r.get("ranks", [])}
            label = (r.get("headline") or "AP Top 25").split(" - ")[-1]
            if ranks:
                return ranks, label
    return _core_ap(g)


def _core_ap(g):
    """The newest AP poll in ESPN's core feed, for when the main feed drops it.
    Raises if there is none, so the caller keeps the last poll it had."""
    d = json.loads(get(CORE_RANKINGS.format(sport=SPORT[g])))
    for item in d.get("items", []):
        ref = item["$ref"]
        if ref.split("?")[0].endswith("/rankings/1"):   # 1 = AP, 2 = Coaches
            r = json.loads(get(ref.replace("http://", "https://")))
            ranks = {x["team"]["$ref"].split("?")[0].rsplit("/", 1)[1]: x["current"] for x in r.get("ranks", [])}
            if ranks:
                return ranks, (r.get("headline") or "AP Top 25").split(" - ")[-1]
    raise ValueError("no AP poll")

# ---------- game days ----------

def _status(e):
    t = e["status"]["type"]
    name = t.get("name", "")
    if name in ("STATUS_POSTPONED", "STATUS_CANCELED", "STATUS_SUSPENDED", "STATUS_FORFEIT"):
        return "off"
    return {"pre": "pre", "in": "in", "post": "post"}.get(t.get("state"), "pre")


REG_PERIODS = {"m": 2, "w": 4}   # men play halves, women play quarters


def compact(e, gender="m"):
    """One ESPN event -> the few fields the model needs."""
    c = e["competitions"][0]
    side = {x["homeAway"]: x for x in c["competitors"]}
    h, a = side["home"], side["away"]
    st = _status(e)
    g = {
        "id": e["id"],
        "date": e["date"],
        "st": st,
        "h": str(h["team"]["id"]),
        "a": str(a["team"]["id"]),
        "hn": h["team"].get("shortDisplayName") or h["team"].get("displayName"),
        "an": a["team"].get("shortDisplayName") or a["team"].get("displayName"),
        "hd1": bool(h["team"].get("conferenceId")),
        "ad1": bool(a["team"].get("conferenceId")),
        "neutral": bool(c.get("neutralSite")),
        "conf": bool(c.get("conferenceCompetition")),
        "stype": e.get("season", {}).get("type"),
        "note": ((c.get("notes") or [{}])[0].get("headline") or ""),
        "tv": ", ".join(dict.fromkeys(n for b in c.get("broadcasts") or [] for n in b.get("names") or [] if n)),
    }
    if st in ("in", "post"):
        g["hs"] = int(h.get("score") or 0)
        g["as"] = int(a.get("score") or 0)
    if st == "in":
        g["clock"] = e["status"].get("displayClock", "")
        g["period"] = e["status"].get("period", 0)
    if st == "post":
        n = REG_PERIODS[gender]
        g["ot"] = max(0, (e["status"].get("period") or n) - n)
    odds = (c.get("odds") or [{}])[0]
    if odds.get("spread") is not None:
        g["spread"] = odds.get("spread")       # home team's line (negative = home favored)
    return g


NEAR_DAYS = 14   # upcoming days this close are refreshed every hour, later ones every 6 hours
RECHECK_DAYS = 3  # finished days this recent are fetched again once a day, for score corrections
RECHECK_HOUR = 6  # Eastern hour the daily re-check window opens


def _upcoming_stale(cached, path, d, today):
    """An upcoming day is re-downloaded once per refresh window: the clock hour
    for the next NEAR_DAYS days, else the 6-hour block starting at 0/6/12/18
    Eastern. Windows follow the clock, not the file's age, so the live app and
    the GDN feed refresh in step and work from the same schedule."""
    try:
        fetched = datetime.fromisoformat(cached["fetched"]).astimezone()
    except (KeyError, TypeError, ValueError):
        return file_age(path) >= UPCOMING_TTL
    hours = 1 if (d - today).days <= NEAR_DAYS else 6
    start = datetime.now().astimezone().replace(minute=0, second=0, microsecond=0)
    start = start.replace(hour=start.hour - start.hour % hours)
    return fetched < start


def _recheck_due(cached, d, today):
    """A recently finished day is downloaded once more each day after
    RECHECK_HOUR, so late score corrections reach the model. The window follows
    the clock, so the live app and the GDN feed pick up the same corrections."""
    if not 1 <= (today - d).days <= RECHECK_DAYS:
        return False
    now = datetime.now().astimezone()
    start = now.replace(hour=RECHECK_HOUR, minute=0, second=0, microsecond=0)
    if now < start:
        return False
    try:
        return datetime.fromisoformat(cached["fetched"]).astimezone() < start
    except (KeyError, TypeError, ValueError):
        return True


def day(g, d, today=None, force=False):
    """Every Division I game on one day (local calendar date of ESPN's
    scoreboard). Finished days are cached for good, upcoming ones for a few
    hours, today's never."""
    today = today or date.today()
    ymd = d.strftime("%Y%m%d")
    path = DATA / "days" / g / f"{ymd}.json"
    if path.exists() and not force and d != today:
        cached = read_json(path) or {}
        if (cached.get("done") and not _recheck_due(cached, d, today)) or \
                (d > today and not _upcoming_stale(cached, path, d, today)):
            return _league(cached["games"])
    events = json.loads(get(SCOREBOARD.format(sport=SPORT[g], ymd=ymd))).get("events", [])
    games = [compact(e, g) for e in events]
    done = d < today and all(x["st"] in ("post", "off") for x in games)
    write_json(path, {"done": done, "fetched": datetime.now(timezone.utc).isoformat(), "games": games})
    return _league(games)


def _league(games):
    """Cache keeps ESPN's raw flag; callers get the corrected one."""
    for x in games:
        x["conf"] = is_league_game(x)
    return games


def is_conf_tourney(g):
    """A conference tournament game: ESPN marks it a conference game AND gives
    it a note ("ACC Tournament - Quarterfinal"); regular conference games have
    no note, and November events ("Baha Mar Championship") are not conference
    games."""
    if not (g.get("conf") and g.get("note")):
        return False
    month = g["date"][5:7]
    if month == "03":
        return True
    n = g["note"].lower()   # late-February starts; skips e.g. the NBA HBCU Classic (a regular conference game)
    return month == "02" and any(w in n for w in ("tournament", "championship", "playoffs"))


def is_league_game(g):
    """ESPN flags any game between two members of a conference as a conference
    game, including early-season events (Players Era, Big 5 Classic) that don't
    count in the standings. Those carry an event note: any noted game in
    October or November, and a neutral-site December game whose note names a
    bracketed event, is not a league game. Awareness games ("We Back Pat",
    "Play4Kay"), rivalry names and forfeit notes still count."""
    if not g.get("conf"):
        return False
    n = (g.get("note") or "").lower()
    if not n or "forfeit" in n:
        return True
    month = g["date"][5:7]
    if month in ("10", "11"):
        return False
    if month == "12" and g.get("neutral") and any(
            w in n for w in ("championship", "place game", "consolation", "semifinal", "tournament",
                             "invitational", "holiday", "classic", "showcase")):
        return "dakota showcase" in n       # 2020 Summit bubble: real league games
    return True


def is_regular(g):
    """Counts toward the regular-season record (not a conference tournament or the postseason)."""
    return g.get("stype") == 2 and not is_conf_tourney(g)


def season_games(g, season, today=None, upto=None, pause=0.0, log=None):
    """All games of a season, oldest first, one fetch per day not yet cached.
    `upto` stops early (a date); `pause` spaces out uncached requests."""
    today = today or date.today()
    out, seen = [], set()
    for d in season_days(season):
        if upto and d > upto:
            break
        ymd = d.strftime("%Y%m%d")
        cached = (DATA / "days" / g / f"{ymd}.json").exists()
        try:
            games = day(g, d, today=today)
        except Exception as e:
            if log:
                log(f"{g} {ymd}: {e}")
            continue
        if not cached and pause:
            time.sleep(pause)
        for x in games:
            if x["id"] not in seen:       # a game can show up on two scoreboard days
                seen.add(x["id"])
                out.append(x)
    out.sort(key=game_order)
    return out


def game_order(x):
    """Fixed sort key: start time, then game id, so games that tip at the same
    time keep one order whatever order ESPN listed them in."""
    return (x["date"], str(x["id"]))


if __name__ == "__main__":
    import sys
    season = int(sys.argv[1]) if len(sys.argv) > 1 else season_of(date.today())
    for g in ("m", "w"):
        t = teams(g, season)
        games = season_games(g, season, pause=0.3, log=print)
        fin = [x for x in games if x["st"] == "post"]
        print(f"{GENDER_NAME[g]} {season}: {len(t)} teams, {len(games)} games, {len(fin)} final")
