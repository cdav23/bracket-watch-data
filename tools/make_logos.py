"""Make logos.json: every Division I team's panel logos (12x12 "lg", 20x20 "lb")
as small palette strings the Glance app draws pixel by pixel. Run on a PC with
Pillow and the GDN SDK (for the letter badges); the feed build only reads the
result.

    python tools/make_logos.py
"""
import json
import os
import sys
import urllib.request
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "model"))
os.chdir(ROOT / "tools")
OUTLINE = (150, 160, 176)
CACHE = "logo_cache"
KEYS = "0123456789abcdefghijklmnopqrstuvwxyz"
# logos that don't read at panel size: a team-color badge with letters instead
BADGE = {"344": ("MS", "7A0019", "FFFFFF"), "21": ("SD", "A6192E", "FFFFFF")}
# hand-drawn 12x12 marks for logos whose shape is lost when shrunk
SPRITE12 = {"8": {"p": ["C8102E", "FFFFFF"], "rows": [
    "............",
    "............",
    ".....0.0.0..",
    "....0000000.",
    "..0000000000",
    "000000000000",
    "010000000000",
    ".0000000000.",
    "..00.000.00.",
    "..0...0...0.",
    "............",
    "............"]}}


def badge(tid, size):
    sys.path.insert(0, os.path.join(os.path.expanduser("~"), "glance-dev-network"))
    from gdn.canvas import Canvas
    txt, bg, fg = BADGE[tid]
    c = Canvas(size, size)
    c.rect(0, 1, size - 1, size - 2, fill="#" + bg)
    c.rect(1, 0, size - 2, size - 1, fill="#" + bg)
    font = "5x5" if size < 16 else "10x10"
    h = 5 if size < 16 else 10
    w = c.text_width(txt, font)
    c.text(txt, (size - w) // 2 + 1, (size - h) // 2, font=font, color="#" + fg)
    im = c.img.convert("RGB")
    pal, d = [], []
    for y in range(size):
        for x in range(size):
            if x in (0, size - 1) and y in (0, size - 1):
                d.append(".")
                continue
            p = "%02X%02X%02X" % im.getpixel((x, y))
            if p not in pal:
                pal.append(p)
            d.append(KEYS[pal.index(p)])
    return {"p": pal, "d": "".join(d)}


def logo(tid, LOGO=12):
    """LOGOxLOGO logo as {"p": palette hex list, "d": LOGO*LOGO chars (0-9a-z index, '.' clear)}.
    ESPN's dark-background version first, the regular one if there is none."""
    if tid in BADGE:
        return badge(tid, LOGO)
    if LOGO == 12 and tid in SPRITE12:
        sp = SPRITE12[tid]
        return {"p": sp["p"], "d": "".join(sp["rows"])}
    im = None
    for folder, path in (("logo_cache_dark", "500-dark"), (CACHE, "500")):
        os.makedirs(folder, exist_ok=True)
        f = os.path.join(folder, f"{tid}.png")
        if not os.path.exists(f):
            try:
                req = urllib.request.Request(f"https://a.espncdn.com/i/teamlogos/ncaa/{path}/{tid}.png",
                                             headers={"User-Agent": "Mozilla/5.0"})
                open(f, "wb").write(urllib.request.urlopen(req, timeout=15).read())
            except Exception:
                continue
        try:
            im = Image.open(f).convert("RGBA")
            break
        except Exception:
            continue
    if im is None:
        return None
    bb = im.getbbox()
    if bb:
        im = im.crop(bb)
    side = max(im.size)
    sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    sq.paste(im, ((side - im.width) // 2, (side - im.height) // 2))
    sm = sq.resize((LOGO, LOGO), Image.LANCZOS)
    # dark logos (mostly near-black ink) get a thin light outline so they read on a black panel
    px0 = [p for p in sm.getdata() if p[3] >= 110]
    lum = sorted(0.299 * p[0] + 0.587 * p[1] + 0.114 * p[2] for p in px0)
    if px0 and lum[len(lum) // 2] < 70:
        inner = sq.resize((LOGO - 2, LOGO - 2), Image.LANCZOS)
        sm = Image.new("RGBA", (LOGO, LOGO), (0, 0, 0, 0))
        sm.paste(inner, (1, 1))
        a = sm.split()[3].load()
        ring = Image.new("RGBA", (LOGO, LOGO), (0, 0, 0, 0))
        rp = ring.load()
        for y in range(LOGO):
            for x in range(LOGO):
                if a[x, y] >= 110:
                    continue
                if any(0 <= x + dx < LOGO and 0 <= y + dy < LOGO and a[x + dx, y + dy] >= 110
                       for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                    rp[x, y] = OUTLINE + (255,)
        ring.alpha_composite(sm)
        sm = ring
        # lift near-black ink a little so the shape inside the outline shows
        d0 = sm.load()
        for y in range(LOGO):
            for x in range(LOGO):
                r, g_, b_, al = d0[x, y]
                if al >= 110 and 0.299 * r + 0.587 * g_ + 0.114 * b_ < 40:
                    d0[x, y] = (max(r, 46), max(g_, 50), max(b_, 60), al)
    rgb = Image.new("RGB", sm.size, (0, 0, 0))
    rgb.paste(sm, mask=sm.split()[3])
    q = rgb.quantize(colors=16, method=Image.MEDIANCUT)
    pal = q.getpalette()[:48]
    alpha = sm.split()[3].load()
    px = q.load()
    keys = "0123456789abcdefghijklmnopqrstuvwxyz"
    d = []
    for y in range(LOGO):
        for x in range(LOGO):
            d.append("." if alpha[x, y] < 110 else keys[px[x, y]])
    p = ["%02X%02X%02X" % tuple(pal[i * 3:i * 3 + 3]) for i in range(len(pal) // 3)]
    return {"p": p, "d": "".join(d)}




def main():
    import hoops_data as D
    from datetime import date
    season = D.season_of(date.today())
    ids = sorted(set(D.teams("m", season)) | set(D.teams("w", season)))
    out = {t: {"lg": logo(t), "lb": logo(t, 20)} for t in ids}
    (ROOT / "logos.json").write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    print(len(out), "teams,", sum(1 for v in out.values() if v["lg"]), "with logos")


if __name__ == "__main__":
    main()
