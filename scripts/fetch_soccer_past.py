"""The last few finished seasons of each competition in fetch_soccer.py, for the page's season menu.

Writes, per league and season (epl 2024 = 2024-25):
  data/epl/past/2024.json  {season, year, teams, tcols, matches, table, squads}
                           matches: as in season.json (rnd, ko, pk, and t: each side's team stats, in tcols order)
                           table: ESPN's final table, [{name, rows: [{id, rank, p, w, d, l, gf, ga, pts, ded, zone}]}];
                                  more than one entry for the old European group stages
                           pcols, pespn: the player stats the page reads from ESPN for a match (as players.json's cols and espn)
                           squads: {player id: "club id" or "club,club"}, from ESPN's squads that season: the
                                  players' totals (data/soccer/past/epl-2024.json) don't say who they played for
  data/facup/past/2024.json the FA Cup's rounds and ties, as data/facup/season.json

ESPN has no expected goals before 2026-27, and some seasons lack other team stats: tcols lists only those ESPN has for
nearly every match that season. Finished seasons don't change, so each file is written once.

Run: python3 scripts/fetch_soccer_past.py      (add folders, like "epl ucl", to do only those)
"""
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from fetch_soccer import CUPS, LEAGUES, PLAYER_STATS, ROOT, TEAM_STATS, add_rounds, get_json, match_info, num, read, season_months, write

SEASONS = 5     # how many finished seasons to keep
WORKERS = 16


def scoreboards(site, year):
    with ThreadPoolExecutor(6) as pool:
        boards = list(pool.map(lambda m: get_json(f"{site}/scoreboard?limit=300&dates={m}"), season_months(year)))
    return boards, {e["id"]: e for b in boards for e in b.get("events", []) if e["season"]["year"] == year}


def known(side):
    return all(int(x["team"]["id"]) > 0 and x["team"].get("abbreviation") and x["team"]["displayName"] != "TBD" for x in side.values())


def team_stats(core, matches):
    """{match id: [home row, away row]} with every stat ESPN has (None where it has none), and the columns to keep."""
    def one(m):
        base = f"{core}/events/{m['id']}/competitions/{m['id']}/competitors"
        out = []
        for side in ("h", "a"):
            try:
                d = get_json(f"{base}/{m[side]}/statistics")
            except Exception as exc:   # this match goes without; the rest are kept
                print(f"  match {m['id']}: {exc}", file=sys.stderr)
                return m["id"], None
            have = {s["name"]: s.get("value") for c in d.get("splits", {}).get("categories", []) for s in c.get("stats", [])}
            out.append({k: have.get(name) for k, name in TEAM_STATS.items()})
        return m["id"], out

    with ThreadPoolExecutor(WORKERS) as pool:
        got = {mid: rows for mid, rows in pool.map(one, [m for m in matches if m["st"] == "post"]) if rows}
    # a column counts if ESPN has it for nearly every match (and it isn't all zeros)
    n = max(1, len(got))
    cols = [k for k in TEAM_STATS if sum(all(r[k] is not None for r in rows) for rows in got.values()) >= 0.9 * n
            and any(r[k] for rows in got.values() for r in rows)]
    return {mid: [[None if r[k] is None else num(r[k]) for k in cols] for r in rows] for mid, rows in got.items()}, cols


def table(code, year):
    j = get_json(f"https://site.api.espn.com/apis/v2/sports/soccer/{code}/standings?season={year}")
    out = []
    for g in j.get("children", []):
        rows = []
        for e in (g.get("standings") or {}).get("entries", []):
            v = {s["name"]: s.get("value") for s in e.get("stats", [])}
            rows.append({"id": e["team"]["id"], "rank": int(v.get("rank") or 0), "p": int(v.get("gamesPlayed") or 0), "w": int(v.get("wins") or 0),
                         "d": int(v.get("ties") or 0), "l": int(v.get("losses") or 0), "gf": int(v.get("pointsFor") or 0), "ga": int(v.get("pointsAgainst") or 0),
                         "pts": int(v.get("points") or 0), "ded": abs(int(v.get("deductions") or 0)), "zone": ((e.get("note") or {}).get("description") or "").strip()})
        if rows:
            out.append({"name": g.get("name", ""), "rows": sorted(rows, key=lambda r: r["rank"])})
    return out


def squads(site, teams, year):
    def one(tid):
        try:
            return tid, get_json(f"{site}/teams/{tid}/roster?season={year}").get("athletes", [])
        except Exception as exc:
            print(f"  squad {tid}: {exc}", file=sys.stderr)
            return tid, []
    out = {}
    with ThreadPoolExecutor(6) as pool:
        for tid, athletes in pool.map(one, teams):
            for a in athletes:
                out.setdefault(str(a["id"]), []).append(tid)
    return {p: ",".join(t) for p, t in sorted(out.items())}


def league(folder, code, year):
    site = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{code}"
    core = f"https://sports.core.api.espn.com/v2/sports/soccer/leagues/{code}"
    _, events = scoreboards(site, year)
    if not events:
        print(f"{folder} {year}: no matches on ESPN; skipped")
        return
    slug = lambda e: (e.get("season") or {}).get("slug") or ""
    main = Counter(map(slug, events.values())).most_common(1)[0][0]
    start = min(e["date"] for e in events.values() if slug(e) == main)
    teams, matches = {}, []
    for e in sorted(events.values(), key=lambda e: (e["date"], e["id"])):
        side = {x["homeAway"]: x for x in e["competitions"][0]["competitors"]}
        if not known(side) or (slug(e) != main and e["date"] < start):
            continue   # a tie whose clubs were never filled in, or a qualifier before the main stage
        m = match_info(e, side, teams)
        m.pop("tv", None)
        if slug(e) != main:
            m["ko"] = slug(e).replace("-", " ").capitalize()
        matches.append(m)
    add_rounds(matches, [])
    stats, cols = team_stats(core, matches)
    for m in matches:
        if m["id"] in stats:
            m["t"] = stats[m["id"]]
    tab = table(code, year)
    in_table = [r["id"] for g in tab for r in g["rows"]]
    write(ROOT / folder / "past" / f"{year}.json", {
        "season": f"{year}-{(year + 1) % 100:02d}", "year": year, "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "teams": dict(sorted(teams.items(), key=lambda t: t[1]["name"])), "tcols": cols, "matches": matches, "table": tab,
        "pcols": list(PLAYER_STATS), "pespn": list(PLAYER_STATS.values()),
        "squads": squads(site, in_table or list(teams), year)})
    print(f"{folder} {year}: {len(matches)} matches, {len(stats)} with stats ({', '.join(cols)}), {len(tab)} table(s)", flush=True)


def cup(folder, code, year):
    site = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{code}"
    boards, events = scoreboards(site, year)
    league = next((b["leagues"][0] for b in boards if b.get("leagues") and b["leagues"][0].get("calendar")), None)
    if not events or not league:
        print(f"{folder} {year}: no ties on ESPN; skipped")
        return
    key = lambda label: label.lower().replace(" ", "-")
    entries = [x for c in league["calendar"] if isinstance(c, dict) for x in c.get("entries", [])]
    at = {key(x["label"]): i for i, x in enumerate(entries)}
    teams, matches = {}, []
    for e in sorted(events.values(), key=lambda e: (e["date"], e["id"])):
        side = {x["homeAway"]: x for x in e["competitions"][0]["competitors"]}
        if known(side) and e["season"].get("slug") in at:
            rd = at[e["season"]["slug"]]
            m = match_info(e, side, teams)
            m.pop("tv", None)
            matches.append({**m, "rd": rd, "ko": entries[rd]["label"].capitalize()})
    write(ROOT / folder / "past" / f"{year}.json", {
        "season": f"{year}-{(year + 1) % 100:02d}", "year": year, "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "rounds": [{"name": x["label"].capitalize(), "when": x.get("detail", "")} for x in entries],
        "teams": dict(sorted(teams.items(), key=lambda t: t[1]["name"])), "tcols": [], "matches": matches})
    print(f"{folder} {year}: {len(matches)} ties", flush=True)


def main():
    failed = []
    for folder in sys.argv[1:] or [*LEAGUES, *CUPS]:
        now = read(ROOT / folder / "season.json").get("year")
        if not now:
            continue
        for year in range(now - SEASONS, now):
            if (ROOT / folder / "past" / f"{year}.json").exists():
                continue
            try:
                (cup(folder, CUPS[folder], year) if folder in CUPS else league(folder, LEAGUES[folder], year))
            except Exception as exc:   # the next run tries again
                print(f"{folder} {year}: {exc!r}", file=sys.stderr)
                failed.append(f"{folder} {year}")
    if failed:
        sys.exit("not written: " + ", ".join(failed))


if __name__ == "__main__":
    main()
