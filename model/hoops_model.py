#!/usr/bin/env python3
"""Team ratings for the college basketball predictor.

A rating is points per game better than an average Division I team. It is
fitted from scoring margins (capped, so one blowout of a weak team doesn't
count for too much) with a home-court edge, and pulled toward a prior
(part of last season's rating) by a ridge weight that matters early in the
season and fades as games pile up. Every non-Division I opponent counts as
one shared "Non-D1" team. Stdlib only."""

import math

NON_D1 = "nonD1"
NON_D1_PRIOR = -30.0       # where the shared non-D1 team starts (points below average)


class Params:
    def __init__(self, cap=25.0, ridge=4.0, carry=0.5, sigma=11.0, hca0=3.0, iters=60, hca_w=20.0):
        self.cap = cap          # margins beyond this count as this
        self.ridge = ridge      # games' worth of pull toward the prior
        self.carry = carry      # share of last season's rating kept as the prior
        self.sigma = sigma      # spread of real margins around the predicted one
        self.hca0 = hca0        # starting home-court edge
        self.iters = iters
        self.hca_w = hca_w      # home-court games' worth of pull toward hca0


def side_ids(g):
    return (g["h"] if g.get("hd1", True) else NON_D1), (g["a"] if g.get("ad1", True) else NON_D1)


def fit(games, priors, p, start=None):
    """Ratings from finished games. priors = {team: prior rating} (missing
    teams start at 0). Returns (ratings dict, home-court edge)."""
    r = dict(start or priors)
    for t in priors:
        r.setdefault(t, priors[t])
    r.setdefault(NON_D1, NON_D1_PRIOR)
    rows = []
    by_team = {}
    for g in games:
        if g.get("st") != "post":
            continue
        h, a = side_ids(g)
        if h == a:
            continue
        m = max(-p.cap, min(p.cap, g["hs"] - g["as"]))
        home = 0.0 if g.get("neutral") else 1.0
        i = len(rows)
        rows.append((h, a, m, home))
        by_team.setdefault(h, []).append(i)
        by_team.setdefault(a, []).append(i)
        r.setdefault(h, priors.get(h, 0.0))
        r.setdefault(a, priors.get(a, 0.0))
    hca = p.hca0
    prior_of = lambda t: priors.get(t, NON_D1_PRIOR if t == NON_D1 else 0.0)
    for _ in range(p.iters):
        for t, idx in by_team.items():
            num = p.ridge * prior_of(t)
            den = p.ridge
            for i in idx:
                h, a, m, home = rows[i]
                if t == h:
                    num += m + r[a] - hca * home
                else:
                    num += r[h] + hca * home - m
                den += 1.0
            r[t] = num / den
        hn = hd = 0.0
        for h, a, m, home in rows:
            if home:
                hn += m - (r[h] - r[a])
                hd += 1.0
        if hd:
            hca = (hn + p.hca_w * p.hca0) / (hd + p.hca_w)   # pull toward the usual edge
        # keep the Division I average at 0
        d1 = [v for k, v in r.items() if k != NON_D1]
        if d1:
            shift = sum(d1) / len(d1)
            for k in r:
                r[k] -= shift
    return r, hca


def phi(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def margin(r, hca, h, a, neutral):
    return r.get(h, 0.0) - r.get(a, 0.0) + (0.0 if neutral else hca)


def win_prob(r, hca, h, a, neutral, sigma):
    return phi(margin(r, hca, h, a, neutral) / sigma)


def carry_prior(final, carry):
    """Next season's prior from last season's final ratings (non-D1 kept as is)."""
    out = {k: carry * v for k, v in final.items() if k != NON_D1}
    out[NON_D1] = final.get(NON_D1, NON_D1_PRIOR)
    return out
