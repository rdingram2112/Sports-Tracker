"""Past seasons for the soccer player pages, from ESPN, with percentiles.

Writes
  data/soccer/past/<league>-<year>.json  {cols: [id, team(s), ...stats], rows}: everyone who played in that competition that
                                         season. Finished seasons don't change, so each is downloaded once.
  data/soccer/people.json                {player id: [position, name]} for everyone in those files, looked up once
  data/soccer/clubs.json                 {club id: [name, abbreviation]}
  data/soccer/careers/<n>.json           {cols, pcts, clubs, players: {id: [[year, league, team(s), ...cols, regular, [percentiles per 90], [percentiles of totals]], ...]}}
                                         for players in this season's files, n = id % 64, newest first, this season included

ESPN has expected goals only from 2026-27. Its passing and defending counts are missing or partial in some seasons
(2020-21 to 2024-25 especially), and some saves double; `complete` drops those columns rather than show wrong numbers. Seasons it has no totals
for (like the 2020-21 Premier League), or whose totals miss some matches, are added up from the matches.
Percentiles are among regulars (30 minutes per club match) at the same position, as on the page: once per 90 minutes and
once on season totals (rates, like pass completion, are the same in both). Everyone else is ranked against those regulars.

Run: python3 scripts/fetch_soccer_careers.py   (after fetch_soccer.py)
"""
import json
import sys
import urllib.error
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fetch_soccer import LEAGUES, ROOT, read, write

FIRST = 2015
OUT = ROOT / "soccer"
WORKERS = 16
SHARDS = 64
QUAL = 30   # minutes per club match to count as a regular; the page's SOC_QUAL
CLUBS = {"epl": 20, "efl": 24, "laliga": 20, "seriea": 20, "bundes": 18, "ligue1": 20}   # Ligue 1: 18 since 2023-24
# our column -> ESPN's name in its season totals
STATS = {"apps": "appearances", "gs": "starts", "min": "minutes", "g": "totalGoals", "pkg": "penaltyKickGoals",
         "a": "goalAssists", "sh": "totalShots", "sot": "shotsOnTarget", "kp": "shotAssists", "pas": "totalPasses",
         "cmp": "accuratePasses", "tkl": "totalTackles", "int": "interceptions", "clr": "totalClearance",
         "fc": "foulsCommitted", "yc": "yellowCards", "rc": "redCards", "sv": "saves", "gc": "goalsConceded", "cs": "cleanSheet"}
EXTRA = ["xg", "npxg", "xa", "bc", "box"]   # only in seasons this site saved itself
# lowest believable league average per 90 minutes (a normal season is well above); under it, ESPN's count is partial
FLOOR = {"pas": 32, "cmp": 24, "tkl": 1.15, "int": 0.6, "clr": 1.4, "kp": 0.5, "sh": 0.8, "sot": 0.25, "fc": 0.6}
# percentile name: (value per 90 or rate, does more rank higher)
per90 = lambda k: (lambda o: o[k] / o["min"] * 90 if o.get(k) is not None else None)
rate = lambda a, b: (lambda o: o[a] / o[b] * 100 if o.get(a) is not None and o.get(b) else None)
PCTS = {"g": (per90("g"), 1), "npg": (lambda o: (o["g"] - o["pkg"]) / o["min"] * 90, 1), "a": (per90("a"), 1), "sh": (per90("sh"), 1),
        "sot": (per90("sot"), 1), "gsh": (rate("g", "sh"), 1), "kp": (per90("kp"), 1), "pas": (per90("pas"), 1), "cmpp": (rate("cmp", "pas"), 1),
        "tkl": (per90("tkl"), 1), "int": (per90("int"), 1), "clr": (per90("clr"), 1), "fc": (per90("fc"), -1), "yc": (per90("yc"), -1),
        "svp": (lambda o: o["sv"] / (o["sv"] + o["gc"]) * 100 if o.get("sv") is not None and o["sv"] + o["gc"] else None, 1),
        "gc": (per90("gc"), -1), "cs": (rate("cs", "apps"), 1),
        "xg": (per90("xg"), 1), "npxg": (per90("npxg"), 1), "xa": (per90("xa"), 1), "bc": (per90("bc"), 1), "box": (per90("box"), 1)}

RATES = {"gsh", "cmpp", "svp"}
total = lambda k: (lambda o: o.get(k))
TOTALS = {k: (f if k in RATES else (lambda o: o["g"] - o["pkg"]) if k == "npg" else total(k), sign) for k, (f, sign) in PCTS.items()}


def api(code):
    return f"https://sports.core.api.espn.com/v2/sports/soccer/leagues/{code}"


def get(url):
    """The JSON at url, or None if ESPN has nothing there. Other trouble is raised after a few tries."""
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "sports-tracker/1.0"}), timeout=25) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (400, 404):
                return None
            if attempt == 3:
                raise
        except Exception:
            if attempt == 3:
                raise


def pages(url):
    items, page = [], 1
    while True:
        d = get(f"{url}?limit=1000&page={page}") or {}
        items += d.get("items", [])
        if page >= d.get("pageCount", 0):
            return items
        page += 1


ref_id = lambda ref, kind: ref.split(f"/{kind}/")[1].split("?")[0].split("/")[0]
values = lambda d: {s["name"]: s.get("value") or 0 for c in d.get("splits", {}).get("categories", []) for s in c.get("stats", [])}
whole = lambda v: int(v) if v == int(v) else round(v, 2)


def from_matches(code, year):
    """{player: totals} added up match by match, for a season ESPN has no totals for."""
    site = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{code}"
    months = [f"{year}{m:02d}" for m in range(8, 13)] + [f"{year + 1}{m:02d}" for m in range(1, 8)]
    boards = pool.map(lambda m: get(f"{site}/scoreboard?limit=300&dates={m}") or {}, months)
    done = [e["id"] for b in boards for e in b.get("events", []) if e["season"]["year"] == year and e["status"]["type"].get("completed")]
    jobs = []
    for eid, s in zip(done, pool.map(lambda i: get(f"{site}/summary?event={i}") or {}, done)):
        jobs += [(eid, str(t["team"]["id"]), str(p["athlete"]["id"])) for t in s.get("rosters", []) for p in t.get("roster", []) if p.get("starter") or p.get("subbedIn")]
    stats = pool.map(lambda j: get(f"{api(code)}/events/{j[0]}/competitions/{j[0]}/competitors/{j[1]}/roster/{j[2]}/statistics/0") or {}, jobs)
    out, teams = defaultdict(lambda: dict.fromkeys(STATS, 0)), defaultdict(list)
    for (_, tid, pid), d in zip(jobs, stats):
        have = values(d)
        for k, name in STATS.items():
            out[pid][k] += 1 if k == "apps" else have.get(name, 0)
        if tid not in teams[pid]:
            teams[pid].append(tid)
    return out, teams


def complete(rows):
    """The columns ESPN really counted that season."""
    mins = sum(r["min"] for r in rows) or 1
    total = lambda k: sum(r[k] for r in rows)
    cols = [k for k in STATS if total(k) / mins * 90 >= FLOOR.get(k, 0)]
    # saves should come to about the shots on target that didn't go in; some seasons count half of them or twice
    if not 0.85 <= total("sv") / max(1, total("sot") - total("g")) <= 1.15:
        cols.remove("sv")
    return cols


def club_matches(folder, year):
    """League matches per club that season (the European cups: before the knockouts)."""
    if folder in ("ucl", "uel"):
        return 8 if year >= 2024 else 6
    if folder == "ligue1" and year == 2019:   # cut short
        return 28
    return 2 * (clubs_in(folder, year) - 1)


clubs_in = lambda folder, year: 18 if folder == "ligue1" and year >= 2023 else CLUBS[folder]
season_matches = lambda folder, year: clubs_in(folder, year) * club_matches(folder, year) / 2


def season(folder, code, year):
    path = OUT / "past" / f"{folder}-{year}.json"
    if path.exists():
        return
    ids = {ref_id(i["$ref"], "athletes") for i in pages(f"{api(code)}/seasons/{year}/athletes")}
    ids = sorted(ids, key=int)
    got = {}
    for pid, d in zip(ids, pool.map(lambda p: get(f"{api(code)}/seasons/{year}/types/1/athletes/{p}/statistics"), ids)):
        have = values(d or {})
        if have.get("minutes"):
            got[pid] = {k: have.get(name, 0) for k, name in STATS.items()}
    teams = {}
    played = lambda rows: sum(r["min"] for r in rows.values()) / (22 * 90)   # how many matches the minutes add up to
    if len(got) < 200 or (folder in CLUBS and played(got) < 0.95 * season_matches(folder, year)):   # no totals, or some matches missing
        again, clubs = from_matches(code, year)
        again = {p: r for p, r in again.items() if r["min"]}
        if played(again) > played(got):
            got, teams = again, clubs
    if len(got) < 200:
        print(f"{folder} {year}: ESPN has stats for only {len(got)} players; skipped", file=sys.stderr)
        return
    cols = complete(got.values())
    write(path, {"cols": ["id", "team", *cols], "rows": [[p, ",".join(teams.get(p, [])), *(whole(r[k]) for k in cols)] for p, r in got.items()]})
    print(f"{folder} {year}: {len(got)} of {len(ids)} players, {int(sum(r['g'] for r in got.values()))} goals, without {[k for k in STATS if k not in cols]}", flush=True)


def current(folder):
    """This season's totals from our own files: (year, {pid: {team, ...}}, matches per club)."""
    s, p = read(ROOT / folder / "season.json"), read(ROOT / folder / "players.json")
    if not p.get("rows"):
        return None
    ix, out, games = {k: i for i, k in enumerate(p["cols"])}, {}, defaultdict(int)
    for m in s["matches"]:
        if m.get("t"):
            games[m["h"]] += 1
            games[m["a"]] += 1
    for r in p["rows"]:
        o = out.setdefault(r[1], {"teams": [], "apps": 0, **{k: 0 for k in [*STATS, *EXTRA] if k != "apps"}})
        o["apps"] += 1
        if r[2] in o["teams"]:
            o["teams"].remove(r[2])
        o["teams"].append(r[2])
        for k in o:
            if k in ix:
                o[k] += r[ix[k]]
    for o in out.values():
        o["need"] = QUAL * games[o["teams"][-1]]
        o["team"] = ",".join(o.pop("teams"))
    return p["year"], {k: v for k, v in out.items() if v["min"]}, p["players"]


def percentiles(rows, pos):
    """Adds o["q"] (a regular?), o["pct"] and o["pctt"]: a percentile per PCTS and TOTALS entry, among regulars at the same position.
    A player short of the minutes gets one too: where he would stand if he joined the regulars. They're ranked without him."""
    groups = defaultdict(list)
    for pid, o in rows.items():
        o["q"] = int(o["min"] >= o["need"])
        o["pct"], o["pctt"] = [None] * len(PCTS), [None] * len(PCTS)
        if pos.get(pid) and o["min"]:
            groups[pos[pid]].append(o)
    for g in groups.values():
        for key, table in (("pct", PCTS), ("pctt", TOTALS)):
            for i, (f, sign) in enumerate(table.values()):
                vals = [(f(o), o) for o in g]
                only = [v for v, o in vals if v is not None and o["q"]]
                for v, o in vals:
                    if v is not None and len(only) > 1:
                        below, equal = sum(sign * x < sign * v for x in only), sum(x == v for x in only) - o["q"]
                        o[key][i] = round((below + equal / 2) / (len(only) - o["q"]) * 100)


def archive(folder, year):
    """Called by fetch_soccer.py when a new season starts: keeps last season's totals, expected goals included."""
    path = OUT / "past" / f"{folder}-{year}.json"
    now = current(folder)
    if path.exists() or not now or now[0] != year:
        return
    cols = [*STATS, *EXTRA]
    write(path, {"cols": ["id", "team", *cols], "rows": [[p, o["team"], *(whole(o[k]) for k in cols)] for p, o in now[1].items()]})


def main():
    now = {f: c for f in LEAGUES if (c := current(f))}
    for folder, (year, _, _) in now.items():
        for y in range(FIRST, year):
            try:
                season(folder, LEAGUES[folder], y)
            except Exception as exc:   # the next run tries again
                print(f"{folder} {y}: {exc!r}", file=sys.stderr)
    active = {p for _, rows, _ in now.values() for p in rows}

    past = {}
    for path in sorted((OUT / "past").glob("*.json")):
        folder, year = path.stem.rsplit("-", 1)
        past[folder, int(year)] = read(path)

    # Positions: this season's squads first, then ESPN's page for each older player, once
    people = read(OUT / "people.json")
    where = {r[0]: LEAGUES[f] for (f, _), d in past.items() for r in d["rows"]}

    def person(pid):
        try:
            a = get(f"{api(where[pid])}/athletes/{pid}") or {}
            pos = (a.get("position") or {}).get("abbreviation", "")
            return pid, [pos if pos in ("G", "D", "M", "F") else "", a.get("displayName", "")]
        except Exception as exc:
            print(f"  player {pid}: {exc!r}", file=sys.stderr)
            return pid, None

    for pid, got in pool.map(person, [p for p in where if p not in people]):
        if got:
            people[pid] = got
    pos = {p: v[0] for p, v in people.items()}
    for _, _, names in now.values():
        pos.update({p: v["pos"] for p, v in names.items() if v.get("pos")})

    # Which club(s) he played for: only needed for players with a page
    need = {(r[0], f) for (f, _), d in past.items() for r in d["rows"] if not r[1] and r[0] in active}

    def clubs_of(job):
        pid, folder = job
        try:
            log = get(f"{api(LEAGUES[folder])}/athletes/{pid}/statisticslog") or {}
            return job, {int(ref_id(e["season"]["$ref"], "seasons")): [ref_id(s["team"]["$ref"], "teams") for s in e["statistics"] if s.get("team")] for e in log.get("entries", [])}
        except Exception as exc:
            print(f"  clubs of {pid}: {exc!r}", file=sys.stderr)
            return job, None

    logs = dict(pool.map(clubs_of, sorted(need)))
    changed, missing = set(), []
    for (f, y), d in past.items():
        for r in d["rows"]:
            if (log := logs.get((r[0], f))) is not None and not r[1]:
                if log.get(y):
                    r[1] = ",".join(log[y])
                    changed.add((f, y))
                else:
                    missing.append((f, y, r))

    def club_then(job):   # the log leaves out some older seasons: his club at the end of it
        f, y, r = job
        try:
            a = get(f"{api(LEAGUES[f])}/seasons/{y}/athletes/{r[0]}") or {}
            return ref_id(a["team"]["$ref"], "teams") if a.get("team") else ""
        except Exception:
            return ""

    for (f, y, r), t in zip(missing, pool.map(club_then, missing)):
        if t:
            r[1] = t
            changed.add((f, y))
    for f, y in changed:
        write(OUT / "past" / f"{f}-{y}.json", past[f, y])

    lines = defaultdict(list)
    cols = [*STATS, *EXTRA]
    for (folder, year), d in past.items():
        rows = {}
        need_min = QUAL * club_matches(folder, year)
        for r in d["rows"]:
            rows[r[0]] = {**dict(zip(d["cols"], r)), "need": need_min}
        percentiles(rows, pos)
        for pid in rows.keys() & active:
            if rows[pid]["min"] <= rows[pid]["apps"]:   # ESPN's placeholder of a minute a match
                continue
            lines[pid].append((year, folder, rows[pid]))
    for folder, (year, rows, _) in now.items():
        percentiles(rows, pos)
        for pid, o in rows.items():
            lines[pid].append((year, folder, o))

    clubs = read(OUT / "clubs.json")
    codes = {t: LEAGUES[f] for ls in lines.values() for _, f, o in ls for t in o["team"].split(",") if t}

    def club(tid):
        try:
            t = get(f"{api(codes[tid])}/teams/{tid}") or {}
            return tid, [t.get("shortDisplayName") or t.get("displayName", ""), t.get("abbreviation", "")]
        except Exception as exc:
            print(f"  club {tid}: {exc!r}", file=sys.stderr)
            return tid, None

    for tid, got in pool.map(club, [t for t in codes if t not in clubs]):
        if got:
            clubs[tid] = got

    order = list(LEAGUES)
    shards = defaultdict(dict)
    for pid, ls in lines.items():
        ls.sort(key=lambda x: (-x[0], order.index(x[1])))
        shards[int(pid) % SHARDS][pid] = [[y, f, o["team"], *(None if o.get(k) is None else whole(o[k]) for k in cols), o["q"], *(o[k] if any(p is not None for p in o[k]) else 0 for k in ("pct", "pctt"))] for y, f, o in ls]
    for n in range(SHARDS):
        ps = shards[n]
        used = {t for ls in ps.values() for x in ls for t in x[2].split(",") if t}
        write(OUT / "careers" / f"{n}.json", {"cols": cols, "pcts": list(PCTS), "clubs": {t: clubs[t] for t in sorted(used) if t in clubs}, "players": dict(sorted(ps.items()))})
    write(OUT / "people.json", dict(sorted(people.items())))
    write(OUT / "clubs.json", dict(sorted(clubs.items())))
    print(f"careers: {len(lines)} players, {sum(map(len, lines.values()))} season lines from {len(past)} past seasons; no position for {sum(not pos.get(p) for p in where)}, no club for {sum(not o['team'] for l in lines.values() for _, _, o in l)}")


pool = ThreadPoolExecutor(WORKERS)
if __name__ == "__main__":
    main()
