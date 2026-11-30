# bracket-watch-data

Data feed for **Bracket Watch**, a 192x32 Glance (GDN) app showing projected
men's and women's NCAA tournament fields.

A scheduled GitHub Actions job runs a college basketball model (team ratings,
5,000 simulated seasons, conference tournaments, and a committee-style
selection and seeding formula fitted to past NCAA fields) and publishes:

- `feed/feed_m.json` - men's projection
- `feed/feed_w.json` - women's projection

on the `feed` branch (latest only, no history):

    https://raw.githubusercontent.com/cdav23/bracket-watch-data/feed/feed_m.json
    https://raw.githubusercontent.com/cdav23/bracket-watch-data/feed/feed_w.json

Each feed has every Division I team's chance to make the field, automatic-bid
and No. 1 seed chances, projected seed line, region and sites, the bubble lists
(Last Four Byes, Last Four In, First Four Out, Next Four Out), next game with
today's stakes, and small panel logos.

## Layout

- `model/` - the model (Python standard library only) and its saved data
- `model/build_feed.py` - builds both feeds
- `logos.json` - panel logos, made by `tools/make_logos.py`
- `.github/workflows/build.yml` - the scheduled build

Game data from ESPN's public APIs; NET from ncaa.com. Projections are a
model's estimate, not official NCAA selections.
