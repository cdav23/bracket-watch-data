"""Save one small snapshot per day of each team's odds, seed line and NET.

Runs after build_feed.py. Writes archive/<g>/<YYYY-MM-DD>.json (Eastern date)
on the first build at or after ARCHIVE_HOUR, so the snapshot reflects every
game from the night before. Later builds that day leave it alone.
"""
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
ARCHIVE_HOUR = 6
TEAM_KEYS = ("w", "l", "mk", "au", "one", "t4", "as", "pos", "net", "ap", "ln", "rg")
LIST_KEYS = ("one", "byes", "last_in", "first_out", "next_out")


def snapshot(feed):
    teams = {}
    for tid, t in feed["teams"].items():
        teams[tid] = {k: t[k] for k in TEAM_KEYS if t.get(k) is not None}
    return {
        "v": 1,
        "g": feed["g"],
        "season": feed["season"],
        "updated": feed["updated"],
        "net_official": feed.get("net_official"),
        "net_through": feed.get("net_through"),
        "field": feed.get("field"),
        "lists": {k: feed.get(k) for k in LIST_KEYS},
        "teams": teams,
    }


def main(force=False):
    now = datetime.now(ZoneInfo("America/New_York"))
    if now.hour < ARCHIVE_HOUR and not force:
        print(f"archive: before {ARCHIVE_HOUR}:00 ET, skipped")
        return
    day = now.strftime("%Y-%m-%d")
    for g in ("m", "w"):
        src = ROOT / "feed" / f"feed_{g}.json"
        if not src.exists():
            print(f"archive: no {src.name}")
            continue
        out = ROOT / "archive" / g / f"{day}.json"
        if out.exists() and not force:
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        snap = snapshot(json.loads(src.read_text(encoding="utf-8")))
        out.write_text(json.dumps(snap, separators=(",", ":")), encoding="utf-8")
        print(f"archive: wrote {out.relative_to(ROOT)} ({out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main(force="--force" in sys.argv or os.environ.get("ARCHIVE_FORCE") == "1")
