"""Soccer data from ESPN: fixtures, results and match stats (with expected goals) for each league in LEAGUES.

Writes, per league (epl, laliga, ...):
  data/epl/season.json   {season, year, updated, teams: {id: {name, short, abbr, logo, color}}, tcols: [...], tespn: [...],
                          matches: [{id, date, h, a, st, hs, as, tv, venue, tbd, t: [[home stats], [away stats]]}]}
                          st: pre | in | post | off (postponed, abandoned or canceled)
                          rnd: the round (matchweek) number, for table matches; a rearranged match keeps its own
                          ko: the round, for matches outside the table (European knockouts, promotion playoffs); pk: shootout [home, away]
  data/epl/players.json  {year, players: {id: {name, pos, born}}, cols: [match, player, team, ...stats], espn, rows: [...]}
                          one row per player who appeared in a finished match
  tespn and espn are ESPN's names for the same columns, for the page to read matches not saved yet.

For each cup in CUPS, season.json alone, with rounds: [{name, when}] and rd (index of the round) on each match, no t.

ESPN leaves progressive carries at 0 for everyone in some matches (95 of 1,246 by December 2026). `carries` works those out
from its log of touches, by the page's rule (smRuns in index.html).

Match stats are kept once downloaded, so after the first run only new matches are fetched. Matches from the last
few days are read again, because ESPN corrects stats after full time. A stat added to PLAYER_STATS is filled in for the
saved matches (`add_stats`): one request per player per match, so run it by hand (about 38,000 by the new year).

Run: python3 scripts/fetch_soccer.py          (add league folders, like "epl ucl", to fetch only those)
"""
import json
import re
import sys
import time
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from tv import tv_of

ROOT = Path(__file__).resolve().parent.parent / "data"
LEAGUES = {  # our folder -> ESPN's league code; the page's list is SOC_LEAGUES in index.html
    "epl": "eng.1", "efl": "eng.2", "laliga": "esp.1", "seriea": "ita.1", "bundes": "ger.1", "ligue1": "fra.1",
    "ucl": "uefa.champions", "uel": "uefa.europa",
}
CUPS = {"facup": "eng.fa"}  # rounds only: no table, and match stats are read by the page itself
RECHECK_DAYS = 3
WORKERS = 8

# our column -> ESPN's stat name
TEAM_STATS = {
    "g": "totalGoals", "xg": "expectedGoals", "npxg": "expectedGoalsNonPenalty", "xgsp": "expectedGoalsSetPlay",
    "xgot": "expectedGoalsOnTarget", "sh": "totalShots", "sot": "shotsOnTarget", "bc": "bigChanceCreated",
    "bcm": "bigChanceMissed", "box": "touchesInOppBox", "cor": "wonCorners", "poss": "possessionPct",
    "pas": "totalPasses", "cmp": "accuratePasses", "f3": "finalThirdEntries", "tkl": "totalTackles",
    "int": "interceptions", "clr": "totalClearance", "rec": "ballRecovery", "hiw": "possWonAtt3rd",
    "sv": "saves", "fc": "foulsCommitted", "yc": "yellowCards", "rc": "redCards", "kp": "shotAssists",
    "a": "goalAssists", "xa": "expectedAssists",
}
PLAYER_STATS = {
    "min": "minutes", "gs": "starts", "g": "totalGoals", "a": "goalAssists", "pkg": "penaltyKickGoals",
    "xg": "expectedGoals", "npxg": "expectedGoalsNonPenalty", "xa": "expectedAssists", "sh": "totalShots",
    "sot": "shotsOnTarget", "kp": "shotAssists", "bc": "bigChanceCreated", "bcm": "bigChanceMissed",
    "box": "touchesInOppBox", "pas": "totalPasses", "cmp": "accuratePasses", "f3": "successfulFinalThirdPasses",
    "prg": "progressiveCarries", "drb": "wonContest", "dra": "totalContest", "tkl": "totalTackles", "int": "interceptions",
    "clr": "totalClearance", "blk": "outfielderBlock", "rec": "ballRecovery", "du": "duels", "duw": "duelsWon",
    "aw": "aerialsWon", "al": "aerialsLost", "fc": "foulsCommitted", "yc": "yellowCards", "rc": "redCards", "sv": "saves",
    "gc": "goalsConceded", "cs": "cleanSheet", "xgotc": "expectedGoalsOnTargetConceded",
    "tld": "timesTackled", "to": "turnover",
}


def get_json(url, retries=4):
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "sports-tracker/1.0"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp)
        except Exception as exc:  # network hiccup: back off and retry
            if attempt == retries - 1:
                raise
            print(f"  retry {url}: {exc}", file=sys.stderr)
            time.sleep(2 * (attempt + 1))


def read(path):
    return json.loads(path.read_text()) if path.exists() else {}


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False))


def num(v):
    """Whole numbers as ints, the rest to 3 decimals: keeps the files small."""
    v = round(float(v or 0), 3)
    return int(v) if v == int(v) else v


def stat_row(data, wanted, needs):
    """The wanted stats in order, or None if ESPN doesn't have the `needs` stat here yet. ESPN leaves some zeros
    out (all of them, in the first weeks of 2026-27), so any other missing stat counts as 0. In those weeks it also left
    out the duels of a player who won or lost every one."""
    have = {s["name"]: s.get("value") for c in data.get("splits", {}).get("categories", []) for s in c.get("stats", [])}
    if "duels" not in have:
        have["duels"] = (have.get("duelsWon") or 0) + (have.get("duelsLost") or 0)
    return [num(have.get(name)) for name in wanted.values()] if needs in have else None


def birth_year(athlete):
    born = str(athlete.get("dateOfBirth") or "")[:4]
    return int(born) if born.isdigit() else 0   # used to tell players from their namesakes (fetch_soccer_photos.py)


def match_state(status):
    t = status["type"]
    if t["state"] == "post":
        return "post" if t.get("completed") else "off"
    return "off" if t["name"] in ("STATUS_POSTPONED", "STATUS_CANCELED", "STATUS_ABANDONED") else t["state"]


def season_months(year):
    """ESPN takes one month at a time (not a range); a season runs August to May, sometimes into June or July."""
    return [f"{year}{m:02d}" for m in range(8, 13)] + [f"{year + 1}{m:02d}" for m in range(1, 8)]


def reds(c, side):
    """[home, away] players sent off. A red card without a player's name went to a coach or the bench, so it isn't counted."""
    got = [x["team"]["id"] for x in c.get("details") or [] if x.get("redCard") and x.get("athletesInvolved")]
    return [got.count(side[k]["team"]["id"]) for k in ("home", "away")]


def match_info(e, side, teams):
    """A scoreboard event as we save it; its clubs are added to `teams`."""
    c = e["competitions"][0]
    for x in side.values():
        t = x["team"]
        teams[t["id"]] = {"name": t["displayName"], "short": t.get("shortDisplayName") or t["displayName"],
                          "abbr": t["abbreviation"], "logo": t.get("logo", ""), "color": t.get("color", "")}
    m = {"id": e["id"], "date": e["date"], "h": side["home"]["team"]["id"], "a": side["away"]["team"]["id"],
         "st": match_state(c.get("status") or e["status"])}
    if m["st"] == "post" and side["home"].get("shootoutScore") is not None:
        m["pk"] = [int(side[k].get("shootoutScore") or 0) for k in ("home", "away")]
    if m["st"] == "post":
        m["hs"], m["as"] = int(side["home"]["score"]), int(side["away"]["score"])
        if any(reds(c, side)):
            m["red"] = reds(c, side)
    elif tv_of(c):
        m["tv"] = tv_of(c)
    if m["st"] == "pre" and c.get("timeValid") is False:
        m["tbd"] = 1
    if c.get("venue", {}).get("fullName"):
        m["venue"] = c["venue"]["fullName"]
    return m


def add_rounds(matches, old):
    """Put the round number, rnd, on each table match. ESPN doesn't give it, but in every round each club plays once,
    so the season in its original order (by date, or for some leagues by ESPN's ids) cuts into complete rounds. Once
    matches are moved that can stop working, so the numbers already saved are kept, by pairing: it's played once a season."""
    table = [m for m in matches if "ko" not in m]
    saved = {(m["h"], m["a"]): m["rnd"] for m in old if "rnd" in m}
    if not all((m["h"], m["a"]) in saved for m in table):
        size = len({m[k] for m in table for k in ("h", "a")}) // 2
        by_id = sorted(table, key=lambda m: int(m["id"]))
        if by_id[0]["date"] > by_id[-1]["date"]:   # some leagues' ids run backwards
            by_id.reverse()
        for order in (sorted(table, key=lambda m: (m["date"], m["id"])), by_id):
            rounds = [order[i:i + size] for i in range(0, len(order), size)]
            if all(len({m[k] for m in r for k in ("h", "a")}) == 2 * size for r in rounds):
                saved = {(m["h"], m["a"]): i for i, r in enumerate(rounds, 1) for m in r}
                break
    for m in table:
        if (m["h"], m["a"]) in saved:
            m["rnd"] = saved[m["h"], m["a"]]


def fetch_match(core, site, match, fresh):
    """({home, away} team rows, player rows, {player id: name}) for a finished match. `fresh`: ESPN may still be adding to it."""
    base = f"{core}/events/{match['id']}/competitions/{match['id']}/competitors"
    teams = [stat_row(get_json(f"{base}/{match[side]}/statistics"), TEAM_STATS, "expectedGoals") for side in ("h", "a")]
    if None in teams:
        raise ValueError("no team stats yet")
    rows, names = [], {}
    for side in get_json(f"{site}/summary?event={match['id']}").get("rosters", []):
        tid = str(side["team"]["id"])
        for p in side.get("roster", []):
            if not (p.get("starter") or p.get("subbedIn")):
                continue
            pid = str(p["athlete"]["id"])
            row = stat_row(get_json(f"{base}/{tid}/roster/{pid}/statistics/0"), PLAYER_STATS, "minutes")
            if row is None:
                raise ValueError(f"no stats yet for player {pid}")
            rows.append([match["id"], pid, tid, *row])
            names[pid] = p["athlete"]["displayName"]
    if len(rows) < 22:
        raise ValueError(f"only {len(rows)} players listed")
    # If the players' xG falls short of the team's, some player stats aren't in yet. (It can run a little over:
    # a shot and its rebound count once for the team but in full for each player.)
    pxg, txg = 3 + list(PLAYER_STATS).index("xg"), list(TEAM_STATS).index("xg")
    for tid, team in zip((match["h"], match["a"]), teams):
        total = sum(r[pxg] for r in rows if r[2] == tid)
        if fresh and total < team[txg] - 0.1:  # an older match won't get better: take what there is
            raise ValueError(f"players' xG ({total:.2f}) is short of team {tid}'s ({team[txg]:.2f})")
    return teams, rows, names


OFF_BALL = re.compile(r"Out|Start Delay|End Delay|Yellow|Red|Substitution|Corner|Drop|Aerial|Attempted tackle|Foul|Offside")
DEAD_BALL = re.compile(r"Out|Offside|Foul|Corner")
RESTARTS = ("Throw In", "Free Kick", "Goal Kick", "Kickoff")


def carries(core, mid):
    """{player id: progressive carries}: from where he got the ball (a pass to him, or his own last touch) to where he
    next played it, at least 5 meters upfield. Within 1 of ESPN's count for 87% of players, where it has one."""
    plays, page, pages = [], 1, 1
    while page <= pages:
        got = get_json(f"{core}/events/{mid}/competitions/{mid}/plays?limit=1000&page={page}")
        plays, pages, page = plays + got.get("items", []), got.get("pageCount", 1), page + 1
    ref = lambda x, kind: (re.search(rf"/{kind}/(\d+)", (x or {}).get("$ref", "")) or [None, None])[1]
    out, last = Counter(), None
    for p in plays:
        half = (p.get("period") or {}).get("number", 1)
        if p.get("fieldPositionX") is None or not p.get("team") or p.get("valid") is False or half > 4:
            continue
        kind = (p.get("type") or {}).get("text", "")
        if OFF_BALL.match(kind):
            if DEAD_BALL.match(kind):
                last = None
            continue
        who = ref(((p.get("participants") or [{}])[0]).get("athlete"), "athletes")
        at = sum((p.get(k) or {}).get("value") or 0 for k in ("clock", "addedClock"))
        now = {"kind": kind, "team": ref(p["team"], "teams"), "who": who, "half": half, "at": at, "x": p["fieldPositionX"], "x2": p.get("fieldPosition2X")}
        prev, last = last, now
        if not prev or not who or prev["team"] != now["team"] or prev["half"] != half or at - prev["at"] > 25 or kind in RESTARTS:
            continue
        passed = prev["x2"] is not None and not prev["kind"].startswith(("Shot", "Goal"))
        if (passed or prev["who"] == who) and (now["x"] - (prev["x2"] if passed else prev["x"])) * 1.05 >= 5:   # a 105-meter pitch
            out[who] += 1
    return out


def add_stats(core, saved, cols):
    """Saved players.json with the stats that are new in PLAYER_STATS filled in, keeping the rest of each row."""
    had = saved.get("cols") or []
    new = {k: PLAYER_STATS[k] for k in cols if k not in had and k in PLAYER_STATS}
    if not had or not new or not set(had) <= set(cols):
        return saved

    def row(r):
        have = dict(zip(had, r))
        base = f"{core}/events/{r[0]}/competitions/{r[0]}/competitors/{r[2]}/roster/{r[1]}/statistics/0"
        got = stat_row(get_json(base), new, "minutes")
        if got is None:   # leaves this league's files as they were; the next run tries again
            raise ValueError(f"no stats for player {r[1]} in match {r[0]}")
        have.update(zip(new, got))
        return [have[k] for k in cols]

    print(f"adding {', '.join(new)} to {len(saved['rows'])} saved player lines", flush=True)
    with ThreadPoolExecutor(WORKERS * 2) as pool:
        return {**saved, "cols": cols, "rows": list(pool.map(row, saved["rows"]))}


def update(folder, code):
    site = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{code}"
    core = f"https://sports.core.api.espn.com/v2/sports/soccer/leagues/{code}"
    season_file, players_file = ROOT / folder / "season.json", ROOT / folder / "players.json"
    now = datetime.now(timezone.utc)

    year = get_json(f"{site}/scoreboard")["leagues"][0]["season"]["year"]
    with ThreadPoolExecutor(4) as pool:
        boards = list(pool.map(lambda m: get_json(f"{site}/scoreboard?limit=300&dates={m}"), season_months(year)))
    events = {e["id"]: e for b in boards for e in b.get("events", []) if e["season"]["year"] == year}
    if not events:
        print(f"{folder}: no {year} fixtures yet; keeping the old files")
        return

    old = read(season_file)
    if old.get("year") and old["year"] < year:
        from fetch_soccer_careers import archive   # that file builds on this one, so it's only loaded here
        archive(folder, old["year"])
    old_players = read(players_file)
    same = old.get("year") == year and old.get("tcols") == list(TEAM_STATS)
    cols = ["match", "player", "team", *PLAYER_STATS]
    if same and old_players.get("year") == year:
        old_players = add_stats(core, old_players, cols)
    same = same and old_players.get("year") == year and old_players.get("cols") == cols
    old_stats = {m["id"]: m["t"] for m in old.get("matches", []) if m.get("t")} if same else {}
    old_rows = {}
    for r in old_players.get("rows", []) if same else []:
        old_rows.setdefault(r[0], []).append(r)
    players = dict(old_players.get("players", {})) if same else {}

    # The table counts the stage most matches belong to; knockouts and playoffs come under other names
    slug = lambda e: (e.get("season") or {}).get("slug") or ""
    main_stage = Counter(map(slug, events.values())).most_common(1)[0][0]
    in_table = {x["team"]["id"] for e in events.values() if slug(e) == main_stage for x in e["competitions"][0]["competitors"]}

    teams, matches = {}, []
    for e in sorted(events.values(), key=lambda e: (e["date"], e["id"])):
        c = e["competitions"][0]
        side = {x["homeAway"]: x for x in c["competitors"]}
        if any(x["team"]["id"] not in in_table for x in side.values()):
            continue  # a knockout tie whose clubs aren't known yet, or an early qualifier
        m = match_info(e, side, teams)
        if slug(e) != main_stage:
            m["ko"] = slug(e).replace("-", " ").capitalize()
        matches.append(m)
    add_rounds(matches, old.get("matches", []) if old.get("year") == year else [])

    recent = (now - timedelta(days=RECHECK_DAYS)).strftime("%Y-%m-%dT%H:%MZ")
    todo = [m for m in matches if m["st"] == "post" and (m["id"] not in old_stats or m["id"] not in old_rows or m["date"] > recent)]
    print(f"{folder}: {len(matches)} matches, {sum(m['st'] == 'post' for m in matches)} finished, reading {len(todo)}")

    def safe(m):
        try:
            return m["id"], fetch_match(core, site, m, m["date"] > recent)
        except Exception as exc:  # keep what we had; the next run tries again
            print(f"  match {m['id']}: {exc}", file=sys.stderr)
            return m["id"], None

    failed = 0
    with ThreadPoolExecutor(WORKERS) as pool:
        for mid, got in pool.map(safe, todo):
            if not got:
                failed += 1
                continue
            old_stats[mid], old_rows[mid] = got[0], got[1]
            for pid, name in got[2].items():
                players.setdefault(pid, {"pos": ""})["name"] = name

    # Matches where ESPN has no progressive carries for anyone
    prg = 3 + list(PLAYER_STATS).index("prg")
    blank = [m["id"] for m in matches if m["st"] == "post" and old_rows.get(m["id"]) and not any(r[prg] for r in old_rows[m["id"]])]

    def fill(mid):
        try:
            return mid, carries(core, mid)
        except Exception as exc:  # the next run tries again
            print(f"  carries {mid}: {exc}", file=sys.stderr)
            return mid, {}

    with ThreadPoolExecutor(4) as pool:
        for mid, got in pool.map(fill, blank):
            for r in old_rows[mid]:
                r[prg] = got.get(r[1], 0)
    if blank:
        print(f"{folder}: worked out progressive carries for {len(blank)} matches")

    # Positions (G, D, M, F) come from the clubs' squads
    def squad(tid):
        try:
            return get_json(f"{site}/teams/{tid}/roster").get("athletes", [])
        except Exception as exc:
            print(f"  squad {tid}: {exc}", file=sys.stderr)
            return []

    with ThreadPoolExecutor(4) as pool:
        for athletes in pool.map(squad, teams):
            for a in athletes:
                pos = (a.get("position") or {}).get("abbreviation", "")
                if str(a["id"]) in players and pos in ("G", "D", "M", "F"):
                    players[str(a["id"])].update(pos=pos, born=birth_year(a))

    # Players who have left the league aren't in a squad any more: ask for them one by one, once
    def lookup(pid):
        try:
            a = get_json(f"{core}/athletes/{pid}")
            pos = (a.get("position") or {}).get("abbreviation", "")
            return pid, {"pos": pos if pos in ("G", "D", "M", "F") else "", "born": birth_year(a)}
        except Exception as exc:
            print(f"  player {pid}: {exc}", file=sys.stderr)
            return pid, {}

    with ThreadPoolExecutor(4) as pool:
        for pid, got in pool.map(lookup, [p for p, v in players.items() if not v["pos"] or "born" not in v]):
            players[pid].update(got)

    finished = {m["id"] for m in matches if m["st"] == "post"}
    for m in matches:
        if m["id"] in finished and m["id"] in old_stats:
            m["t"] = old_stats[m["id"]]
    rows = [r for m in matches if m["id"] in finished for r in old_rows.get(m["id"], [])]
    used = {r[1] for r in rows}
    write(season_file, {"season": f"{year}-{(year + 1) % 100:02d}", "year": year, "updated": now.strftime("%Y-%m-%dT%H:%MZ"),
                        "teams": dict(sorted(teams.items(), key=lambda t: t[1]["name"])),
                        "tcols": list(TEAM_STATS), "tespn": list(TEAM_STATS.values()), "matches": matches})
    write(players_file, {"year": year, "players": {p: v for p, v in sorted(players.items()) if p in used}, "cols": cols,
                         "espn": list(PLAYER_STATS.values()), "rows": rows})
    print(f"{folder}: {len(rows)} player lines, {len(used)} players, {failed} matches to retry next time")


def update_cup(folder, code):
    site = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{code}"
    now, league = datetime.now(timezone.utc), get_json(f"{site}/scoreboard")["leagues"][0]
    year = league["season"]["year"]
    key = lambda label: label.lower().replace(" ", "-")
    entries = [x for c in league["calendar"] if isinstance(c, dict) for x in c.get("entries", [])]
    at = {key(x["label"]): i for i, x in enumerate(entries)}
    events = {e["id"]: e for m in season_months(year) for e in get_json(f"{site}/scoreboard?limit=300&dates={m}").get("events", [])
              if e["season"]["year"] == year and e["season"].get("slug") in at}
    if not events:
        print(f"{folder}: no {year} ties yet; keeping the old files")
        return
    teams, matches = {}, []
    for e in sorted(events.values(), key=lambda e: (e["date"], e["id"])):
        side = {x["homeAway"]: x for x in e["competitions"][0]["competitors"]}
        if any(int(x["team"]["id"]) <= 0 or not x["team"].get("abbreviation") or x["team"]["displayName"] == "TBD" for x in side.values()):
            continue  # a tie whose clubs aren't known yet
        rd = at[e["season"]["slug"]]
        matches.append({**match_info(e, side, teams), "rd": rd, "ko": entries[rd]["label"].capitalize()})
    write(ROOT / folder / "season.json", {
        "season": f"{year}-{(year + 1) % 100:02d}", "year": year, "updated": now.strftime("%Y-%m-%dT%H:%MZ"),
        "rounds": [{"name": x["label"].capitalize(), "when": x["detail"]} for x in entries],
        "teams": dict(sorted(teams.items(), key=lambda t: t[1]["name"])),
        "tcols": list(TEAM_STATS), "tespn": list(TEAM_STATS.values()), "matches": matches})
    print(f"{folder}: {len(matches)} ties, {len(teams)} clubs")


def main():
    failed = []
    for folder in sys.argv[1:] or [*LEAGUES, *CUPS]:
        try:
            update_cup(folder, CUPS[folder]) if folder in CUPS else update(folder, LEAGUES[folder])
        except Exception as exc:  # one league's trouble shouldn't stop the others
            print(f"{folder}: {exc!r}; keeping the old files", file=sys.stderr)
            failed.append(folder)
    if failed:
        sys.exit("not updated: " + ", ".join(failed))


if __name__ == "__main__":
    main()
