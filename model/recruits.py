#!/usr/bin/env python3
"""Freshman recruiting value from ESPN's recruiting rankings (ESPN 100 /
HoopGurlz 100): rank, grade and the school each recruit signed with (ESPN
team ids, same as the rest of the app). Class Y recruits are freshmen in
season Y + 1 (the 2026 class plays in 2026-27).

Cached in data/recruits_{g}_{class}.json: [{"rank", "grade", "team", "name"}].

  python recruits.py m 2024 2025 2026      fetch classes
  python recruits.py w 2024 2025 2026"""
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hoops_data as D  # noqa: E402

URLS = {"m": ["https://www.espn.com/college-sports/basketball/recruiting/playerrankings/_/class/{y}/order/true"],
        "w": ["https://www.espn.com/high-school/girls-basketball/recruiting/rankings/scnext100girls/_/class/{y}"]}
HEAD = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
ROW = re.compile(r'<tr class="(?:odd|even)row player-[^"]+">(.*?)</tr>', re.S)
WROW = re.compile(r'<tr class="(?:odd|even)row team-[^"]*">(.*?)(?=<tr class="(?:odd|even)row|</table>)', re.S)


def parse_w(html):
    """Girls' list (espnW / SCNext 100): rank, name, grade, college link."""
    out = []
    for r in WROW.findall(html):
        rk = re.search(r'<td align="left">(\d+)</td>', r)
        nm = re.search(r'/player/_/id/\d+/[^"]*">(.*?)</a>', r)
        gr = re.search(r'red-stars-sort[^"]*">(\d+)<', r)
        sc = re.search(r"/school/_/id/(\d+)/", r)
        if rk and nm:
            out.append({"rank": int(rk.group(1)), "name": nm.group(1), "grade": int(gr.group(1)) if gr else 0,
                        "team": sc.group(1) if sc else "", "status": ""})
    return out


def parse(html):
    if "scnext100girls" in html and "red-stars-sort" in html:
        return parse_w(html)
    out = []
    for r in ROW.findall(html):
        rk = re.search(r'font-size:21px;">(\d+)<', r)
        nm = re.search(r"<strong>(.*?)</strong>", r)
        gr = re.search(r"</ul></td><td >(\d+)", r)
        sc = re.search(r"/school/_/id/(\d+)/", r)
        st = re.search(r'class="school-status">.*?<br />(.*?)<br', r, re.S)
        if rk and nm:
            out.append({"rank": int(rk.group(1)), "name": nm.group(1), "grade": int(gr.group(1)) if gr else 0,
                        "team": sc.group(1) if sc else "", "status": (st.group(1).strip() if st else "")})
    return out


def fetch(g, year):
    for u in URLS[g]:
        try:
            html = urllib.request.urlopen(urllib.request.Request(u.format(y=year), headers=HEAD), timeout=40).read().decode("utf-8", "replace")
        except Exception:
            continue
        rows = parse(html)
        if g == "w" and rows and "dybantsa" in html.lower():
            continue                                        # got the men's page back
        if rows:
            (D.DATA / f"recruits_{g}_{year}.json").write_text(json.dumps(rows), encoding="utf-8")
            return rows, u
    return [], None


def load(g, year):
    try:
        return json.loads((D.DATA / f"recruits_{g}_{year}.json").read_text(encoding="utf-8"))
    except Exception:
        return []


def weight(rank):
    """Value of one recruit: the No. 1 recruit 1.0, No. 100 about 0.1."""
    return max(0.0, (101 - rank) / 100.0)


def team_values(g, season):
    """{team: summed recruit weight} for the freshmen of a season (class season - 1)."""
    out = {}
    for r in load(g, season - 1):
        if r.get("team"):
            out[r["team"]] = out.get(r["team"], 0.0) + weight(r["rank"])
    return out


if __name__ == "__main__":
    g = sys.argv[1]
    for y in sys.argv[2:]:
        rows, u = fetch(g, int(y))
        with_team = sum(1 for r in rows if r["team"])
        print(f"{g} class {y}: {len(rows)} recruits, {with_team} with a school"
              f"{(' | #1 ' + rows[0]['name'] + ' -> ' + rows[0]['team']) if rows else ''} | {u}", flush=True)
        time.sleep(1)
