"""Fetch one of every source the model uses and report status, size and time."""
import json
import time
import urllib.request
from datetime import date, timedelta

UA = "Mozilla/5.0 (bracket-watch-data)"


def get(url):
    t0 = time.time()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=40) as r:
            body = r.read()
            return r.status, body, time.time() - t0
    except urllib.error.HTTPError as e:
        return e.code, b"", time.time() - t0
    except Exception as e:  # noqa: BLE001
        return str(e)[:60], b"", time.time() - t0


def report(name, url, check=None):
    st, body, dt = get(url)
    ok = st == 200 and (check is None or check(body))
    print(f"{'OK  ' if ok else 'FAIL'} {name:<34} status {st}  {len(body) / 1024:7.1f} KB  {dt:4.1f}s", flush=True)
    return body


ymd = (date.today() - timedelta(days=1)).strftime("%Y%m%d")
final_id = None
for sport in ("mens-college-basketball", "womens-college-basketball"):
    b = report(f"scoreboard {sport[:5]}", f"https://site.api.espn.com/apis/site/v2/sports/basketball/{sport}/scoreboard?dates={ymd}&groups=50&limit=500",
               lambda x: len(json.loads(x).get("events", [])) > 0)
    if sport.startswith("mens") and b:
        ev = [e for e in json.loads(b)["events"] if e["status"]["type"]["completed"]]
        if ev:
            final_id = (ev[0]["id"], ev[0]["competitions"][0]["competitors"][0]["team"]["id"])
    report(f"standings {sport[:5]}", f"https://site.web.api.espn.com/apis/v2/sports/basketball/{sport}/standings?season=2027&level=3")
    report(f"teams {sport[:5]}", f"https://site.api.espn.com/apis/site/v2/sports/basketball/{sport}/teams?limit=500")
    report(f"rankings {sport[:5]}", f"https://site.api.espn.com/apis/site/v2/sports/basketball/{sport}/rankings")
if final_id:
    report("box-score stats (core api)", f"https://sports.core.api.espn.com/v2/sports/basketball/leagues/mens-college-basketball/events/{final_id[0]}"
           f"/competitions/{final_id[0]}/competitors/{final_id[1]}/statistics")
report("NET men (ncaa.com)", "https://www.ncaa.com/rankings/basketball-men/d1/ncaa-mens-basketball-net-rankings", lambda x: b"<table" in x)
report("NET women (ncaa.com)", "https://www.ncaa.com/rankings/basketball-women/d1/ncaa-womens-basketball-net-rankings", lambda x: b"<table" in x)
report("NET men (henrygd mirror)", "https://ncaa-api.henrygd.me/rankings/basketball-men/d1/ncaa-mens-basketball-net-rankings")
report("logo (regular)", "https://a.espncdn.com/i/teamlogos/ncaa/500/235.png")
report("logo (dark background)", "https://a.espncdn.com/i/teamlogos/ncaa/500-dark/235.png")
