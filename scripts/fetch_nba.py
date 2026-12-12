#!/usr/bin/env python3
"""Fetch NBA team box scores for the current regular season from ESPN's public API.

Writes data/nba/games.json: one record per team per completed game.
Runs incrementally: games already in the file are not downloaded again.

Also writes data/nba/schedule.json: regular-season games for today and the
next several days (US Eastern dates), for the Matchups view, and
data/nba/players.json: one row per player per game played, for the Players view.

For player pages it also keeps:
  data/nba/shots/YYYY-MM.json  every field goal attempt's court location, one file per month
  data/nba/seasons/YYYY.json   league-wide player totals for each season since 2003-04
                               (past seasons are downloaded once; the current one daily)
  data/nba/bios.json           player bios (birth date, college, draft...), fetched once per player
  data/nba/careers.json        each current player's seasons with position percentiles

Usage:
    python3 scripts/fetch_nba.py           # NBA, into data/nba/
    python3 scripts/fetch_nba.py ncaab     # men's college basketball (Division I), into data/ncaab/

College basketball uses the same files with a few differences: every Division I game (regular season and
postseason), teams carry their conference, a Division I flag and AP ranking, league-wide seasons start four
years back (enough for any current player's career), and player-page data is split by team so a page only
loads its own team's file: data/ncaab/teams/ABBR.json (bios and careers) and data/ncaab/shots/ABBR/YYYY-MM.json.
"""
import json
import re
import sys
from tv import tv_of  # noqa: E402
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
OUT = Path(__file__).resolve().parent.parent / "data" / "nba" / "games.json"
SCHEDULE_OUT = OUT.parent / "schedule.json"
PLAYERS_OUT = OUT.parent / "players.json"
PLAYER_COLS = ["gameId", "team", "player", "min", "pts", "reb", "oreb", "ast", "stl", "blk", "tov", "fgm", "fga", "tpm", "tpa", "ftm", "fta"]
SHOTS_DIR = OUT.parent / "shots"
SHOT_COLS = ["gameId", "player", "x", "y", "made", "pts"]
SEASONS_DIR = OUT.parent / "seasons"
FIRST_SEASON = 2004  # ESPN's year for 2003-04
SEASON_COLS = ["id", "name", "pos", "team", "gp", "min", "pts", "reb", "ast", "stl", "blk", "tov",
               "fgm", "fga", "tpm", "tpa", "ftm", "fta"]
BIOS_OUT = OUT.parent / "bios.json"
SEASON_TEAMS_OUT = OUT.parent / "season_teams.json"
SEASON_TEAMS_MAX_PER_RUN = 1500
BIO_REFRESH_DAYS = 60
BIO_MAX_PER_RUN = 600
CAREERS_OUT = OUT.parent / "careers.json"
COMMON = "https://site.api.espn.com/apis/common/v3/sports/basketball/nba"
REGULAR_SEASON = 2
SCHEDULE_DAYS = 7
REQUIRED_FIELDS = ("pts", "stl", "blk")
EASTERN = ZoneInfo("America/New_York")

LEAGUE = "nba"
SB_QUERY = ""                 # extra scoreboard parameters
SEASON_TYPES = {REGULAR_SEASON}
TEAM_FILES = False            # college: player-page data split by team
CONFERENCES = {}              # college: Division I conferences {id: {name, short}}


def configure(league):
    """Point the script at another league (only "ncaab" so far)."""
    global LEAGUE, BASE, COMMON, OUT, SCHEDULE_OUT, PLAYERS_OUT, SHOTS_DIR, SEASONS_DIR, BIOS_OUT, CAREERS_OUT
    global SEASON_TEAMS_OUT
    global SB_QUERY, SEASON_TYPES, TEAM_FILES, BIO_MAX_PER_RUN
    if league != "ncaab":
        return
    LEAGUE = league
    BASE = "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball"
    COMMON = "https://site.api.espn.com/apis/common/v3/sports/basketball/mens-college-basketball"
    root = Path(__file__).resolve().parent.parent / "data" / "ncaab"
    OUT, SCHEDULE_OUT, PLAYERS_OUT = root / "games.json", root / "schedule.json", root / "players.json"
    SHOTS_DIR, SEASONS_DIR = root / "shots", root / "seasons"
    BIOS_OUT, CAREERS_OUT = root / "bios.json", root / "careers.json"
    SEASON_TEAMS_OUT = root / "season_teams.json"
    SB_QUERY = "&groups=50&limit=400"   # every Division I game, not just ESPN's featured ones
    SEASON_TYPES = {2, 3}               # include the postseason (conference tournaments, March Madness)
    TEAM_FILES = True
    BIO_MAX_PER_RUN = 10000


def team_dir(abbr):
    return "".join(ch for ch in abbr if ch.isalnum() or ch in "-_") or "X"


def get_json(url, retries=3):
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


def split_made_att(value):
    made, att = value.split("-")
    return int(made), int(att)


def parse_team(box_team):
    stats = {s["name"]: s["displayValue"] for s in box_team["statistics"]}
    fgm, fga = split_made_att(stats["fieldGoalsMade-fieldGoalsAttempted"])
    tpm, tpa = split_made_att(stats["threePointFieldGoalsMade-threePointFieldGoalsAttempted"])
    ftm, fta = split_made_att(stats["freeThrowsMade-freeThrowsAttempted"])
    tov = stats.get("totalTurnovers", stats.get("turnovers"))
    return {
        "team": box_team["team"]["abbreviation"],
        "fgm": fgm, "fga": fga,
        "tpm": tpm, "tpa": tpa,
        "ftm": ftm, "fta": fta,
        "oreb": int(stats["offensiveRebounds"]),
        "tov": int(tov),
        "stl": int(stats["steals"]),
        "blk": int(stats["blocks"]),
    }


def main():
    existing = json.loads(OUT.read_text()) if OUT.exists() else {"teams": {}, "games": []}
    teams = existing["teams"]
    # Games saved before a field was added are dropped and downloaded again.
    games = [g for g in existing["games"] if all(k in g for k in REQUIRED_FIELDS)]
    have = {g["gameId"] for g in games}

    pdata = json.loads(PLAYERS_OUT.read_text()) if PLAYERS_OUT.exists() else {}
    players = pdata.get("players", {})
    player_rows = pdata.get("rows", []) if pdata.get("cols") == PLAYER_COLS else []
    have_players = {r[0] for r in player_rows}

    shots_by_month = load_shots()
    if TEAM_FILES:
        have_shots = set(shots_by_month.pop("__games__"))
    else:
        have_shots = {r[0] for rows in shots_by_month.values() for r in rows}

    if LEAGUE == "ncaab":
        for c in get_json(f"{BASE}/scoreboard/conferences").get("conferences", []):
            if str(c.get("parentGroupId")) == "50":
                CONFERENCES[str(c["groupId"])] = {"name": c.get("name"), "short": c.get("shortName")}
    league = get_json(f"{BASE}/scoreboard" + ("?groups=50" if LEAGUE == "ncaab" else ""))["leagues"][0]
    season = league["season"]
    today = datetime.now(timezone.utc).date()
    days = sorted({c[:10] for c in league.get("calendar", [])})
    days = [d for d in days if d <= today.isoformat()]
    # The calendar can lag a day; also check the last few days explicitly.
    for back in range(3):
        d = (today - timedelta(days=back)).isoformat()
        if d not in days and d >= season["startDate"][:10]:
            days.append(d)

    new = 0
    ast_fresh = {}  # game id -> {player id: points off his assists}, from the summaries read this run
    neutral = {}  # game id -> played at a neutral site (every day's scoreboard is read each run, so old games get it too)
    for day in sorted(set(days)):
        sb = get_json(f"{BASE}/scoreboard?dates={day.replace('-', '')}{SB_QUERY}")
        for ev in sb.get("events", []):
            if ev["season"]["type"] not in SEASON_TYPES:
                continue
            for c in ev["competitions"][0]["competitors"]:  # conference, kept up to date for every team seen
                t = c["team"]
                if t.get("abbreviation") in teams and LEAGUE == "ncaab":
                    teams[t["abbreviation"]]["conf"] = str(t.get("conferenceId") or "")
                    teams[t["abbreviation"]]["d1"] = str(t.get("conferenceId") or "") in CONFERENCES
                    rk = (c.get("curatedRank") or {}).get("current")
                    teams[t["abbreviation"]]["rank"] = rk if rk and rk <= 25 else None  # latest AP ranking
            if ev["status"]["type"]["name"] != "STATUS_FINAL":
                continue
            neutral[ev["id"]] = bool(ev["competitions"][0].get("neutralSite"))
            need_team = ev["id"] not in have
            need_players = ev["id"] not in have_players
            need_shots = ev["id"] not in have_shots
            if not need_team and not need_players and not need_shots:
                continue
            summary = get_json(f"{BASE}/summary?event={ev['id']}")
            ast_fresh[str(ev["id"])] = assist_points(summary)
            box = summary["boxscore"]["teams"]
            if len(box) != 2:
                continue
            if need_players:
                for row in parse_players(summary, players):
                    player_rows.append([ev["id"]] + row)
                have_players.add(ev["id"])
            if need_shots:
                month = datetime.fromisoformat(ev["date"].replace("Z", "+00:00")).astimezone(EASTERN).strftime("%Y-%m")
                if TEAM_FILES:
                    abbr_of = {str(t["team"]["id"]): t["team"]["abbreviation"] for t in box}
                    for tid, row in parse_shots(ev["id"], summary, with_team=True):
                        if tid in abbr_of:
                            shots_by_month.setdefault((abbr_of[tid], month), []).append(row)
                else:
                    shots_by_month.setdefault(month, []).extend(parse_shots(ev["id"], summary))
                have_shots.add(ev["id"])
            if not need_team:
                time.sleep(0.2)
                continue
            # ESPN sometimes posts a box score without team totals (or a score) for a while: skip that game for now
            # rather than stopping the whole update; it isn't saved, so the next run tries it again.
            try:
                rows = [parse_team(t) for t in box]
                scores = {
                    c["team"]["abbreviation"]: int(c["score"])
                    for c in summary["header"]["competitions"][0]["competitors"]
                }
            except (KeyError, ValueError, TypeError) as exc:
                print(f"  {ev['id']} {ev.get('shortName', '')}: incomplete box score ({exc}), skipped for now", file=sys.stderr)
                continue
            for row in rows:
                row["pts"] = scores[row["team"]]
            comp_teams = {c["team"]["abbreviation"]: c["team"] for c in ev["competitions"][0]["competitors"]}
            for t in box:
                info = t["team"]
                teams[info["abbreviation"]] = {
                    "name": info["displayName"],
                    "short": info.get("shortDisplayName", info["displayName"]),
                    "logo": info.get("logo", ""),
                }
                if LEAGUE == "ncaab":
                    conf = str((comp_teams.get(info["abbreviation"]) or {}).get("conferenceId") or "")
                    teams[info["abbreviation"]].update(
                        id=str(info.get("id", "")), conf=conf, d1=conf in CONFERENCES,
                        short=info.get("location") or info.get("shortDisplayName", info["displayName"]))
            for i, row in enumerate(rows):
                row["opp"] = rows[1 - i]["team"]
                row["home"] = box[i].get("homeAway") == "home"
                row["gameId"] = ev["id"]
                row["date"] = ev["date"]
                games.append(row)
            have.add(ev["id"])
            new += 1
            time.sleep(0.2)

    for g in games:
        if neutral.get(g["gameId"]):
            g["neutral"] = True
        elif g["gameId"] in neutral:
            g.pop("neutral", None)
    # Offensive and defensive rebounds per team game, added up from the players' box-score lines (for OREB%:
    # offensive rebounds / (own offensive + the opponent's defensive rebounds))
    pc = {k: i for i, k in enumerate(PLAYER_COLS)}
    reb = {}
    for r in player_rows:
        t = reb.setdefault((str(r[pc["gameId"]]), r[pc["team"]]), [0, 0])
        t[0] += r[pc["oreb"]] or 0
        t[1] += (r[pc["reb"]] or 0) - (r[pc["oreb"]] or 0)
    for g in games:
        o, d = reb.get((str(g["gameId"]), g["team"]), (None, None))
        if o is None:
            g.pop("orb", None), g.pop("drb", None)
        else:
            g["orb"], g["drb"] = o, d
    games.sort(key=lambda g: (g["date"], g["gameId"]))
    out = {
        "season": season["displayName"],
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "teams": dict(sorted(teams.items())),
        "games": games,
    }
    if LEAGUE == "ncaab":
        out["conferences"] = CONFERENCES
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, separators=(",", ":")))
    print(f"Added {new} games; {len(games) // 2} total in {OUT}")
    try:
        write_assist_points({g["gameId"] for g in games} | {r[0] for r in player_rows}, ast_fresh)
    except Exception as exc:  # points created is extra; never block the rest of the update
        print(f"  assist points: {exc}", file=sys.stderr)

    game_order = {g["gameId"]: i for i, g in enumerate(games[::2])}
    player_rows.sort(key=lambda r: (game_order.get(r[0], 1e9), r[1], r[2]))
    PLAYERS_OUT.write_text(
        "{" + f'"cols":{json.dumps(PLAYER_COLS)},'
        + f'"players":{json.dumps(dict(sorted(players.items())), separators=(",", ":"))},'
        + '"rows":[\n' + ",\n".join(json.dumps(r, separators=(",", ":")) for r in player_rows) + "\n]}"
    )
    print(f"Saved {len(player_rows)} player game lines for {len(players)} players in {PLAYERS_OUT}")

    if TEAM_FILES:
        write_team_shots(shots_by_month, have_shots)
    else:
        write_shots(shots_by_month)
    write_schedule(season["displayName"])
    if LEAGUE == "ncaab":
        write_net(teams, season["startDate"][:10])

    season_year = int(season["year"])
    write_seasons(season_year)
    write_bios(players)
    if LEAGUE == "ncaab":
        write_season_teams(players, season_year)
    write_careers(players, season_year)
    if LEAGUE == "nba":
        try:
            write_defense(games, player_rows, players)
        except Exception as exc:
            import traceback
            traceback.print_exc()
            print(f"  defense: {exc}", file=sys.stderr)


def assist_points(summary):
    """{player id: points} produced by each player's assists in one game: every made shot in the play-by-play that
    names an assister (the second participant) counts its point value for him."""
    out = {}
    for p in summary.get("plays") or []:
        parts = [(x.get("athlete") or {}).get("id") for x in p.get("participants") or []]
        if p.get("scoringPlay") and p.get("shootingPlay") and len(parts) >= 2 and parts[1]:
            out[str(parts[1])] = out.get(str(parts[1]), 0) + (p.get("scoreValue") or 0)
    return out


def write_assist_points(game_ids, fresh, max_fetch=600):
    """data/<league>/astpts.json: {"games": {game id: {player id: assist points}}}, for points created (points +
    points off assists) on the Players page. Games from this run come in `fresh`; older ones are filled in a few
    hundred a run from their play-by-play."""
    path = OUT.parent / "astpts.json"
    cache = json.loads(path.read_text()) if path.exists() else {"games": {}}
    cache["games"].update(fresh)
    keep = {str(g) for g in game_ids}  # every game with player lines (some lack team totals)
    missing = sorted(keep - set(cache["games"]))
    for gid in missing[:max_fetch]:
        try:
            cache["games"][gid] = assist_points(get_json(f"{BASE}/summary?event={gid}"))
        except Exception as exc:
            print(f"  assist points {gid}: {exc}", file=sys.stderr)
        time.sleep(0.15)
    cache["games"] = {k: v for k, v in sorted(cache["games"].items()) if k in keep}
    path.write_text(json.dumps(cache, separators=(",", ":")))
    print(f"Assist points for {len(cache['games'])} of {len(keep)} games ({min(len(missing), max_fetch)} fetched this run)")


def write_defense(games, player_rows, players, max_fetch=400):
    """D-RAPM and DBPM (data/nba/defense.json) from who was on the floor in every game (bb_lineups.py).
    Each game's stints are kept in data/nba/stints/YYYY-MM.json; games without them are fetched (up to max_fetch a run)."""
    import bb_lineups
    sdir = OUT.parent / "stints"
    sdir.mkdir(exist_ok=True)
    month_of = {g["gameId"]: datetime.fromisoformat(g["date"].replace("Z", "+00:00")).astimezone(EASTERN).strftime("%Y-%m") for g in games}
    cache = {}
    for f in sdir.glob("*.json"):
        cache[f.stem] = json.loads(f.read_text())
    have = {gid for m in cache.values() for gid in m}
    todo = [gid for gid in dict.fromkeys(g["gameId"] for g in games) if gid not in have][:max_fetch]
    changed = set()
    for gid in todo:
        try:
            rows = bb_lineups.stints(get_json(f"{BASE}/summary?event={gid}"))
        except Exception as exc:
            print(f"  stints {gid}: {exc}", file=sys.stderr)
            continue
        cache.setdefault(month_of[gid], {})[gid] = rows or []  # [] = couldn't rebuild the lineups; not tried again
        changed.add(month_of[gid])
        time.sleep(0.15)
    for m in changed:
        (sdir / f"{m}.json").write_text(json.dumps(cache[m], separators=(",", ":"), sort_keys=True))
    rows = [r for m in cache.values() for g in m.values() for r in g]
    ok = sum(1 for m in cache.values() for g in m.values() if g)
    print(f"Stints: {len(rows)} from {ok} games ({len(todo)} fetched this run)")
    if not rows:
        return
    drapm = bb_lineups.rapm(rows)
    # box-score inputs for DBPM: season totals per player, his team (latest), minutes
    col = {k: i for i, k in enumerate(PLAYER_COLS)}
    box, minutes, team_of = {}, {}, {}
    for r in player_rows:
        pid = r[col["player"]]
        b = box.setdefault(pid, {"stl": 0, "blk": 0, "dreb": 0})
        b["stl"] += r[col["stl"]]; b["blk"] += r[col["blk"]]; b["dreb"] += r[col["reb"]] - r[col["oreb"]]
        minutes[pid] = minutes.get(pid, 0) + r[col["min"]]
        team_of[pid] = r[col["team"]]
    # each team's defensive rating (points allowed per 100 possessions) and the league's
    by_game = {}
    for g in games:
        by_game.setdefault(g["gameId"], []).append(g)
    poss = lambda g: g["fga"] + 0.44 * g["fta"] - g["oreb"] + g["tov"]
    allowed, tposs = {}, {}
    for pair in by_game.values():
        if len(pair) != 2:
            continue
        for me, op in ((pair[0], pair[1]), (pair[1], pair[0])):
            p = (poss(me) + poss(op)) / 2
            allowed[me["team"]] = allowed.get(me["team"], 0) + op["pts"]
            tposs[me["team"]] = tposs.get(me["team"], 0) + p
    team_drtg = {t: allowed[t] / tposs[t] * 100 for t in allowed if tposs[t]}
    lg = sum(allowed.values()) / sum(tposs.values()) * 100
    dposs = {pid: v[1] for pid, v in drapm.items()}
    res = bb_lineups.dbpm({p: v[0] for p, v in drapm.items()}, box, team_of, minutes, team_drtg, lg, dposs)
    db, beta = res if res else ({}, [])
    out = {pid: {"drapm": v[0] if v[1] >= bb_lineups.MIN_POSS else None, "dbpm": db.get(pid), "dposs": v[1]}
           for pid, v in drapm.items() if v[1] >= 50}
    (OUT.parent / "defense.json").write_text(json.dumps({"updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
                                                         "minPoss": bb_lineups.MIN_POSS, "dbpmWeights": beta, "players": out},
                                                        separators=(",", ":"), sort_keys=True))
    print(f"Defense: D-RAPM for {sum(1 for v in out.values() if v['drapm'] is not None)} players, DBPM weights {beta}")


def load_shots():
    if TEAM_FILES:  # college: only new shots are kept in memory; the index says which games are done
        ix = SHOTS_DIR / "games.json"
        return {"__games__": json.loads(ix.read_text()) if ix.exists() else []}
    months = {}
    for f in sorted(SHOTS_DIR.glob("*.json")) if SHOTS_DIR.exists() else []:
        if f.name == "index.json":
            continue
        data = json.loads(f.read_text())
        if data.get("cols") == SHOT_COLS:
            months[f.stem] = data["rows"]
    return months


def parse_shots(game_id, summary, with_team=False):
    """[gameId, playerId, x, y, made, pts] for every field goal attempt with a court location.

    ESPN puts the hoop at x=25, y=0, in feet; free throws are left out.
    """
    rows = []
    for play in summary.get("plays") or []:
        if not play.get("shootingPlay") or play.get("pointsAttempted") not in (2, 3):
            continue
        c = play.get("coordinate") or {}
        x, y = c.get("x"), c.get("y")
        parts = play.get("participants") or []
        if x is None or y is None or not parts or not (-2 <= x <= 52 and -6 <= y <= 47):
            continue
        row = [game_id, str(parts[0]["athlete"]["id"]), round(x, 1), round(y, 1),
               1 if play.get("scoringPlay") else 0, play["pointsAttempted"]]
        rows.append((str((play.get("team") or {}).get("id", "")), row) if with_team else row)
    return rows


SIDE_ANGLE = 25            # same zones as the page (index.html shotZone)
COLLEGE_CORNER_Y = 4.7     # where the college corner three meets the arc, feet from the hoop


def shot_zone(x, y, pts):
    import math
    dx = x - 25
    angle = math.degrees(math.atan2(dx, y))
    side = "L" if angle < -SIDE_ANGLE else "R" if angle > SIDE_ANGLE else "C"
    if pts == 3:
        if y <= COLLEGE_CORNER_Y and abs(dx) >= 20:
            return "c3L" if dx < 0 else "c3R"
        return "atb" + side
    if math.hypot(dx, y) <= 4:
        return "ra"
    if abs(dx) <= 8 and y <= 13.75:
        return "paint"
    return "mid" + side


def write_team_shots(new_shots, have_games):
    """College: append each team's new shots to shots/ABBR/YYYY-MM.json (a month's file only changes that month)."""
    SHOTS_DIR.mkdir(parents=True, exist_ok=True)
    ix_path = SHOTS_DIR / "index.json"
    index = json.loads(ix_path.read_text()) if ix_path.exists() else {"teams": {}}
    if "league" not in index:  # Division I made/attempted by zone, for the shot chart's comparison
        index["league"] = {}
        for f in SHOTS_DIR.glob("*/*.json"):
            for r in json.loads(f.read_text())["rows"]:
                z = index["league"].setdefault(shot_zone(r[2], r[3], r[5]), [0, 0])
                z[0] += 1
                z[1] += r[4]
    league = index["league"]
    for (abbr, month), rows in new_shots.items():
        folder = SHOTS_DIR / team_dir(abbr)
        folder.mkdir(exist_ok=True)
        path = folder / f"{month}.json"
        old = json.loads(path.read_text())["rows"] if path.exists() else []
        seen = {r[0] for r in old}
        fresh = [r for r in rows if r[0] not in seen]
        for r in fresh:
            z = league.setdefault(shot_zone(r[2], r[3], r[5]), [0, 0])
            z[0] += 1
            z[1] += r[4]
        rows = old + fresh
        path.write_text(json.dumps({"cols": SHOT_COLS, "rows": rows}, separators=(",", ":")))
        months = set(index["teams"].get(abbr, [])) | {month}
        index["teams"][abbr] = sorted(months)
    index["teams"] = dict(sorted(index["teams"].items()))
    ix_path.write_text(json.dumps(index, separators=(",", ":")))
    (SHOTS_DIR / "games.json").write_text(json.dumps(sorted(have_games)))
    print(f"Saved {sum(len(r) for r in new_shots.values())} new shots for {len({k[0] for k in new_shots})} teams")


def write_shots(shots_by_month):
    SHOTS_DIR.mkdir(parents=True, exist_ok=True)
    for month, rows in shots_by_month.items():
        path = SHOTS_DIR / f"{month}.json"
        body = ('{"cols":' + json.dumps(SHOT_COLS) + ',"rows":[\n'
                + ",\n".join(json.dumps(r, separators=(",", ":")) for r in rows) + "\n]}")
        if not path.exists() or path.read_text() != body:
            path.write_text(body)
    (SHOTS_DIR / "index.json").write_text(json.dumps({"months": sorted(shots_by_month)}))
    print(f"Saved {sum(len(r) for r in shots_by_month.values())} shots in {SHOTS_DIR}")


NET_URL = "https://www.ncaa.com/rankings/basketball-men/d1/ncaa-mens-basketball-net-rankings"
NET_ALIASES = {  # NCAA's names that don't simplify to ESPN's
    "new orleans": "lsu new orleans", "mississippi valley": "mississippi valley state", "southeastern louisiana": "se louisiana",
    "southern california": "usc", "utrgv": "ut rio grande valley", "a m corpus christi": "texas am corpus christi",
    "am corpus christi": "texas am corpus christi", "american": "american university", "usc upstate": "south carolina upstate",
    "csu bakersfield": "cal state bakersfield", "saint francis": "saint francis", "west georgia": "west georgia",
    "uconn": "connecticut", "miami fl": "miami", "miami oh": "miami oh", "saint marys ca": "saint marys", "st johns ny": "st johns",
    "lmu ca": "loyola marymount", "loyola chicago": "loyola chicago", "loyola md": "loyola maryland", "ole miss": "ole miss",
    "unc greensboro": "unc greensboro", "uncw": "unc wilmington", "unc asheville": "unc asheville", "uic": "uic",
    "fiu": "florida international", "fgcu": "florida gulf coast", "utsa": "utsa", "utep": "utep", "ut arlington": "ut arlington",
    "app state": "app state", "southern miss": "southern miss", "ualbany": "ualbany", "umbc": "umbc", "umass lowell": "umass lowell",
    "csun": "cal state northridge", "cal st fullerton": "cal state fullerton", "cal st bakersfield": "cal state bakersfield",
    "long beach st": "long beach state", "sfa": "stephen f austin", "etsu": "east tennessee state", "siue": "siu edwardsville",
    "nc state": "nc state", "penn": "pennsylvania", "army west point": "army", "omaha": "omaha", "ga southern": "georgia southern",
    "southeastern la": "southeastern louisiana", "la tech": "louisiana tech", "louisiana": "louisiana", "ul monroe": "ul monroe",
    "fla atlantic": "florida atlantic", "western ky": "western kentucky", "eastern ky": "eastern kentucky", "northern ky": "northern kentucky",
    "central mich": "central michigan", "eastern mich": "eastern michigan", "western mich": "western michigan",
    "southern ill": "southern illinois", "northern ill": "northern illinois", "western ill": "western illinois", "eastern ill": "eastern illinois",
    "middle tenn": "middle tennessee", "south fla": "south florida", "central conn st": "central connecticut", "north ala": "north alabama",
    "ark pine bluff": "arkansas pine bluff", "alcorn": "alcorn state", "prairie view": "prairie view am", "texas am cc": "texas am corpus christi",
    "seattle u": "seattle u", "st thomas mn": "st thomas minnesota", "saint josephs": "saint josephs", "mt st marys": "mount st marys",
    "fdu": "fairleigh dickinson", "liu": "long island university", "njit": "njit", "vcu": "vcu", "byu": "byu", "tcu": "tcu", "smu": "smu",
    "lsu": "lsu", "ucf": "ucf", "usc": "usc", "ucla": "ucla", "unlv": "unlv", "uab": "uab", "utah tech": "utah tech",
    "southern u": "southern", "grambling": "grambling", "bethune cookman": "bethune cookman", "queens nc": "queens",
    "ut martin": "ut martin", "tarleton st": "tarleton state", "texas am commerce": "east texas am", "east texas am": "east texas am",
    "kansas city": "kansas city", "purdue fort wayne": "purdue fort wayne", "iu indy": "iu indianapolis", "detroit mercy": "detroit mercy",
    "col of charleston": "charleston", "charleston so": "charleston southern", "the citadel": "the citadel", "gardner webb": "gardner webb",
    "nicholls": "nicholls", "mcneese": "mcneese", "ut rio grande valley": "ut rio grande valley", "bowling green": "bowling green",
}


NET_WORDS = {"colo": "colorado", "ark": "arkansas", "wash": "washington", "caro": "carolina", "mo": "missouri", "ga": "georgia",
             "ariz": "arizona", "ind": "indiana", "conn": "connecticut", "la": "louisiana", "val": "valley", "mich": "michigan",
             "ill": "illinois", "ky": "kentucky", "tenn": "tennessee", "fla": "florida", "ala": "alabama", "miss": "mississippi",
             "okla": "oklahoma", "neb": "nebraska", "cal": "cal", "u": "university", "st": "state", "so": "southern"}


def _norm(name):
    n = str(name or "").lower().replace("&", "").replace("é", "e").replace("ʻ", "").replace("'", "").replace("’", "")
    keep = re.search(r"\((fl|oh)\)", n)                  # Miami (FL) / Miami (OH) are different schools
    n = re.sub(r"\([^)]*\)", " ", n) + (" " + keep.group(1) if keep else "")
    n = n.replace("n.c.", "north carolina ")
    words = [w for w in re.split(r"[\s.\-]+", n) if w]
    return " ".join(words)


def _expand(n):
    words = n.split()
    return " ".join(NET_WORDS.get(w, w) if i > 0 or w not in ("st",) else w for i, w in enumerate(words))


def net_name_index(teams):
    """{normalized ESPN team name: abbr} for Division I teams (location and full name)."""
    idx = {}
    for abbr, t in teams.items():
        if not t.get("d1"):
            continue
        for k in (t.get("short"), t.get("name"), abbr):
            if k:
                idx.setdefault(_norm(k), abbr)
    return idx


def match_net_name(school, idx):
    n = _norm(school)
    e = _expand(n)
    cands = [NET_ALIASES.get(n), NET_ALIASES.get(e), n, e, e.replace("saint ", "st ", 1), n.replace("st ", "saint ", 1),
             e + " university", e.replace(" university", ""), n.replace(" university", "")]
    for cand in cands:
        if cand and cand in idx:
            return idx[cand]
    return None


def write_net(teams, season_start):
    """College: the NCAA's NET rankings with each team's Quad 1-4 records (data/ncaab/net.json).
    The page shows last season's final rankings until the new NET comes out in early December; `current`
    says whether these are this season's."""
    import html as _html
    out_path = OUT.parent / "net.json"
    try:
        req = urllib.request.Request(NET_URL, headers={"User-Agent": "sports-tracker/1.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            page = resp.read().decode("utf-8", "ignore")
    except Exception as exc:
        print(f"  NET rankings: {exc}", file=sys.stderr)
        return
    rows = [[_html.unescape(re.sub(r"<[^>]+>", "", c)).strip() for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", r, re.S)]
            for r in re.findall(r"<tr>(.*?)</tr>", page, re.S)]
    rows = [r for r in rows if len(r) >= 13 and r[0].isdigit()]
    m = re.search(r"Through Games ([A-Za-z]{3})\.? (\d{1,2}) (\d{4})", page)
    through = None
    if m:
        try:
            through = datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}", "%b %d %Y").date().isoformat()
        except ValueError:
            through = None
    idx = net_name_index(teams)
    ranks, unmatched = {}, []
    for r in rows:
        abbr = match_net_name(r[1], idx)
        if not abbr:
            unmatched.append(r[1])
            continue
        ranks[abbr] = {"rank": int(r[0]), "record": r[2], "q": r[9:13]}
    current = bool(through and through >= season_start)
    out_path.write_text(json.dumps({"through": through, "current": current, "teams": ranks, "unmatched": unmatched},
                                   separators=(",", ":"), sort_keys=True))
    print(f"Saved NET rankings through {through} ({'this' if current else 'last'} season): {len(ranks)} teams, {len(unmatched)} unmatched")


def first_season(current_year):
    return current_year - 4 if LEAGUE == "ncaab" else FIRST_SEASON


def write_seasons(current_year):
    """League-wide player totals per season. Past seasons never change, so they're fetched once."""
    SEASONS_DIR.mkdir(parents=True, exist_ok=True)
    for year in range(first_season(current_year), current_year + 1):
        path = SEASONS_DIR / f"{year}.json"
        if path.exists() and year != current_year:
            continue
        try:
            data = get_json(f"{COMMON}/statistics/byathlete?isqualified=false&limit=1000&season={year}&seasontype=2")
            pages = (data.get("pagination") or {}).get("pages") or 1
            for page in range(2, pages + 1):  # college has ~10,000 players
                more = get_json(f"{COMMON}/statistics/byathlete?isqualified=false&limit=1000&season={year}&seasontype=2&page={page}")
                data["athletes"] = data.get("athletes", []) + more.get("athletes", [])
                time.sleep(0.2)
        except Exception as exc:  # ESPN times out now and then; this season is tried again next run
            print(f"  season {year}: {exc}", file=sys.stderr)
            continue
        cats = {c["name"]: c.get("names", []) for c in data.get("categories", [])}
        rows = []
        for entry in data.get("athletes", []):
            ath = entry["athlete"]
            vals = {}
            for c in entry.get("categories", []):
                names = cats.get(c["name"], [])
                for name, v in zip(names, c.get("totals") or c.get("values") or []):
                    vals.setdefault(name, v)  # first occurrence wins (names repeat for avg/total)

            def num(name):
                try:
                    return float(str(vals.get(name, 0)).replace(",", ""))
                except ValueError:
                    return 0.0

            rows.append([str(ath["id"]), ath.get("displayName", ""), (ath.get("position") or {}).get("abbreviation", ""),
                         ath.get("teamShortName", ""), int(num("gamesPlayed")), round(num("minutes")),
                         round(num("points")), round(num("rebounds")), round(num("assists")), round(num("steals")),
                         round(num("blocks")), round(num("turnovers")), round(num("fieldGoalsMade")),
                         round(num("fieldGoalsAttempted")), round(num("threePointFieldGoalsMade")),
                         round(num("threePointFieldGoalsAttempted")), round(num("freeThrowsMade")),
                         round(num("freeThrowsAttempted"))])
        label = (data.get("requestedSeason") or {}).get("displayName") or f"{year - 1}-{str(year)[2:]}"
        path.write_text(json.dumps({"season": label, "cols": SEASON_COLS, "rows": rows}, separators=(",", ":")))
        print(f"Saved {len(rows)} players for {label}")
        time.sleep(0.3)


def write_bios(players):
    """Bio for every player in this season's data; each is fetched once and refreshed every couple of months."""
    bios = json.loads(BIOS_OUT.read_text()) if BIOS_OUT.exists() else {}
    today = datetime.now(timezone.utc).date()
    due = [pid for pid in players
           if pid not in bios or (today - datetime.fromisoformat(bios[pid].get("fetched", "2000-01-01")).date()).days > BIO_REFRESH_DAYS]
    for pid in due[:BIO_MAX_PER_RUN]:
        try:
            a = get_json(f"{COMMON}/athletes/{pid}").get("athlete", {})
        except Exception as exc:
            print(f"  bio {pid}: {exc}", file=sys.stderr)
            continue
        dob = a.get("displayDOB") or ""  # day/month/year
        try:
            d, m, y = (int(p) for p in dob.split("/"))
            dob = f"{y:04d}-{m:02d}-{d:02d}"
        except ValueError:
            dob = ""
        bios[pid] = {
            "name": a.get("displayName", ""),
            "dob": dob,
            "college": (a.get("college") or {}).get("name", ""),
            "birthPlace": a.get("displayBirthPlace", ""),
            "height": a.get("displayHeight", ""),
            "weight": a.get("displayWeight", ""),
            "draft": a.get("displayDraft", ""),
            "debut": a.get("debutYear"),
            "jersey": a.get("displayJersey", ""),
            "position": (a.get("position") or {}).get("displayName", ""),
            "class": (a.get("experience") or {}).get("displayValue", "") if LEAGUE == "ncaab" else "",
            "fetched": today.isoformat(),
        }
        time.sleep(0.15)
    BIOS_OUT.write_text(json.dumps(dict(sorted(bios.items())), separators=(",", ":")))
    print(f"Saved {len(bios)} bios ({min(len(due), BIO_MAX_PER_RUN)} fetched this run)")


def write_season_teams(players, current_year):
    """College: the school each player was at in past seasons.

    ESPN's league-wide season lists tag every season with the player's current school, so transfers
    looked like they'd spent their whole career there. The player's own stats page lists each season
    with the school he played for. Past seasons don't change, so each player is looked up once
    (and again only when a season of his isn't in the file yet)."""
    cache = json.loads(SEASON_TEAMS_OUT.read_text()) if SEASON_TEAMS_OUT.exists() else {}
    past = {}
    for year in range(first_season(current_year), current_year):
        path = SEASONS_DIR / f"{year}.json"
        if path.exists():
            for r in json.loads(path.read_text())["rows"]:
                if r[0] in players and r[4] > 0:
                    past.setdefault(r[0], set()).add(str(year))
    due = [pid for pid, years in past.items() if not years <= set((cache.get(pid) or {}).keys())]
    done = 0
    for pid in due[:SEASON_TEAMS_MAX_PER_RUN]:
        try:
            d = get_json(f"{COMMON}/athletes/{pid}/stats")
        except Exception as exc:
            print(f"  season teams {pid}: {exc}", file=sys.stderr)
            continue
        teams = {t.get("id"): t for t in (d.get("teams") or {}).values()}
        seasons = {}
        for c in d.get("categories", []):
            if c.get("name") != "totals":
                continue
            for row in c.get("statistics", []):
                year = str((row.get("season") or {}).get("year", ""))
                t = teams.get(row.get("teamId")) or {}
                if year:
                    seasons.setdefault(year, []).append(
                        [t.get("abbreviation", ""), str(row.get("teamId", "")), t.get("shortDisplayName") or t.get("location", "")])
        for year in past[pid]:  # remember seasons ESPN has nothing for, so they aren't asked for again
            seasons.setdefault(year, [])
        cache[pid] = seasons
        done += 1
        time.sleep(0.1)
    SEASON_TEAMS_OUT.write_text(json.dumps(dict(sorted(cache.items())), separators=(",", ":"), sort_keys=True))
    print(f"Saved past schools for {len(cache)} players ({done} looked up this run, {max(0, len(due) - done)} left)")


# Stats shown on player pages, with how each is worked out from season totals.
# Shooting stats need some volume (per game) to be compared, so tiny samples don't skew percentiles.
CAREER_STATS = {
    "min": (lambda t: t["min"] / t["gp"], None),
    "pts": (lambda t: t["pts"] / t["gp"], None),
    "reb": (lambda t: t["reb"] / t["gp"], None),
    "ast": (lambda t: t["ast"] / t["gp"], None),
    "stl": (lambda t: t["stl"] / t["gp"], None),
    "blk": (lambda t: t["blk"] / t["gp"], None),
    "tov": (lambda t: t["tov"] / t["gp"], None),
    # true shooting: points per shooting chance (a free-throw trip is about 0.44 of one), on the FG% scale
    "ts": (lambda t: t["pts"] / (2 * (t["fga"] + 0.44 * t["fta"])) if t["fga"] + t["fta"] else None, ("fga", 5)),
    "tpr": (lambda t: t["tpa"] / t["fga"] if t["fga"] else None, ("fga", 5)),
    "tp": (lambda t: t["tpm"] / t["tpa"] if t["tpa"] else None, ("tpa", 2)),
    "ftr": (lambda t: t["fta"] / t["fga"] if t["fga"] else None, ("fga", 5)),
    "ftp": (lambda t: t["ftm"] / t["fta"] if t["fta"] else None, ("fta", 2)),
}
MIN_GP_SHARE = 0.25  # players need a quarter of the season's games to be compared
# Older seasons list five positions; compare within three groups.
POSITION_GROUP = {"PG": "G", "SG": "G", "G": "G", "SF": "F", "PF": "F", "F": "F", "GF": "F", "FC": "F", "C": "C"}


def write_careers(players, current_year):
    """Each current player's seasons, with percentiles among players at the same position that season."""
    wanted = set(players)
    careers = {pid: [] for pid in wanted}
    season_teams = json.loads(SEASON_TEAMS_OUT.read_text()) if LEAGUE == "ncaab" and SEASON_TEAMS_OUT.exists() else {}
    for year in range(first_season(current_year), current_year + 1):
        path = SEASONS_DIR / f"{year}.json"
        if not path.exists():
            continue
        data = json.loads(path.read_text())
        cols = data["cols"]
        rows = [dict(zip(cols, r)) for r in data["rows"]]
        rows = [r for r in rows if r["gp"] > 0]
        for r in rows:
            r["pos"] = POSITION_GROUP.get(r["pos"], "?")
        if not rows:
            continue
        min_gp = max(1, round(MIN_GP_SHARE * max(r["gp"] for r in rows)))
        # league-average true shooting that season (every player's points and shots), for rTS% on player pages
        lg_chances = sum(r["fga"] + 0.44 * r["fta"] for r in rows)
        lg_ts = round(sum(r["pts"] for r in rows) / (2 * lg_chances) * 100, 2) if lg_chances else None
        values = {}
        for r in rows:
            values[r["id"]] = {k: f(r) for k, (f, _) in CAREER_STATS.items()}

        def qualifies(r, stat):
            vol = CAREER_STATS[stat][1]
            return r["gp"] >= min_gp and values[r["id"]][stat] is not None and (
                vol is None or r[vol[0]] / r["gp"] >= vol[1])

        pools = {}
        for stat in CAREER_STATS:
            for r in rows:
                if qualifies(r, stat):
                    pools.setdefault((stat, r["pos"]), []).append(values[r["id"]][stat])
        for r in rows:
            if r["id"] not in wanted:
                continue
            pct = {}
            for stat in CAREER_STATS:
                pool = pools.get((stat, r["pos"]), [])
                if not qualifies(r, stat) or len(pool) < 2:
                    continue
                v = values[r["id"]][stat]
                below = sum(1 for o in pool if (o > v if stat == "tov" else o < v))
                equal = sum(1 for o in pool if abs(o - v) < 1e-9) - 1
                pct[stat] = round((below + equal / 2) / (len(pool) - 1) * 100)
            entry = {"season": data["season"], "team": r["team"]}
            schools = (season_teams.get(r["id"]) or {}).get(str(year)) if year != current_year else None
            if schools:  # where he actually played that season (two schools if he moved mid-season)
                entry["team"] = "/".join(x[0] for x in schools)
                entry["school"] = " / ".join(x[2] for x in schools)
                entry["teamId"] = schools[-1][1]
            careers[r["id"]].append({
                **entry, "pos": r["pos"], "gp": r["gp"], "lgTs": lg_ts,
                "tot": [r[k] for k in ("min", "pts", "reb", "ast", "stl", "blk", "tov",
                                        "fgm", "fga", "tpm", "tpa", "ftm", "fta")],
                "pct": pct,
            })
    tot_cols = ["min", "pts", "reb", "ast", "stl", "blk", "tov", "fgm", "fga", "tpm", "tpa", "ftm", "fta"]
    if TEAM_FILES:  # college: one file per team with its players' bios and careers
        bios = json.loads(BIOS_OUT.read_text()) if BIOS_OUT.exists() else {}
        by_team = {}
        for pid, info in players.items():
            b = by_team.setdefault(info.get("team", ""), {"tot": tot_cols, "players": {}, "bios": {}})
            if careers.get(pid):
                b["players"][pid] = careers[pid]
            if pid in bios:
                b["bios"][pid] = {k: v for k, v in bios[pid].items() if k != "fetched"}
        folder = CAREERS_OUT.parent / "teams"
        folder.mkdir(parents=True, exist_ok=True)
        for team, b in by_team.items():
            path = folder / f"{team_dir(team)}.json"
            body = json.dumps(b, separators=(",", ":"), sort_keys=True)
            if not path.exists() or path.read_text() != body:
                path.write_text(body)
    else:
        CAREERS_OUT.write_text(json.dumps({"tot": tot_cols, "players": {k: v for k, v in sorted(careers.items()) if v}},
                                          separators=(",", ":")))
    print(f"Saved careers for {sum(1 for v in careers.values() if v)} players")


def parse_players(summary, players):
    """Return [team, playerId, min, pts, reb, oreb, ast, stl, blk, tov, fgm, fga, tpm, tpa, ftm, fta] for everyone who played.

    Also records each player's name, headshot and most recent team in `players`.
    """
    rows = []
    for team_block in summary["boxscore"].get("players", []):
        team = team_block["team"]["abbreviation"]
        for table in team_block.get("statistics", []):
            keys = table.get("keys") or table.get("names") or []
            labels = table.get("labels") or keys
            idx = {name: i for i, name in enumerate(labels)}
            for a in table.get("athletes", []):
                stats = a.get("stats") or []
                if a.get("didNotPlay") or not stats:
                    continue

                def num(label):
                    try:
                        return int(stats[idx[label]])
                    except (KeyError, ValueError, IndexError):
                        return 0

                def made_att(label):  # "7-15" -> (7, 15)
                    try:
                        made, att = stats[idx[label]].split("-")
                        return int(made), int(att)
                    except (KeyError, ValueError, IndexError):
                        return 0, 0

                ath = a["athlete"]
                pid = str(ath["id"])
                players[pid] = {
                    "name": ath.get("displayName", ""),
                    "short": ath.get("shortName", ath.get("displayName", "")),
                    "team": team,
                    "pos": (ath.get("position") or {}).get("abbreviation", ""),
                }
                rows.append([team, pid, num("MIN"), num("PTS"), num("REB"), num("OREB"), num("AST"),
                             num("STL"), num("BLK"), num("TO"), *made_att("FG"), *made_att("3PT"), *made_att("FT")])
    return rows


def write_schedule(season_name):
    """Save upcoming regular-season games, grouped by US Eastern date."""
    today = datetime.now(EASTERN).date()
    days = []
    for offset in range(SCHEDULE_DAYS):
        day = today + timedelta(days=offset)
        sb = get_json(f"{BASE}/scoreboard?dates={day.strftime('%Y%m%d')}{SB_QUERY}")
        matchups = []
        for ev in sb.get("events", []):
            if ev["season"]["type"] not in SEASON_TYPES:
                continue
            comp = ev["competitions"][0]
            sides = {c["homeAway"]: c["team"]["abbreviation"] for c in comp["competitors"]}
            records = {c["homeAway"]: overall_record(c) for c in comp["competitors"]}
            matchups.append({
                "gameId": ev["id"],
                "start": ev["date"],
                "away": sides.get("away"),
                "home": sides.get("home"),
                "awayRecord": records.get("away"),
                "homeRecord": records.get("home"),
                "state": ev["status"]["type"]["state"],  # pre, in, post
                "detail": ev["status"]["type"].get("shortDetail", ""),
                "line": betting_line(comp),
                "tv": tv_of(comp),
            })
            if LEAGUE == "ncaab":
                rk = {c["homeAway"]: (c.get("curatedRank") or {}).get("current") for c in comp["competitors"]}
                matchups[-1]["awayRank"] = rk.get("away") if (rk.get("away") or 99) <= 25 else None
                matchups[-1]["homeRank"] = rk.get("home") if (rk.get("home") or 99) <= 25 else None
        matchups.sort(key=lambda m: (m["start"], m["gameId"]))
        days.append({"date": day.isoformat(), "games": matchups})
        time.sleep(0.2)
    SCHEDULE_OUT.write_text(json.dumps({"season": season_name, "days": days}, separators=(",", ":")))
    print(f"Saved schedule for {len(days)} days in {SCHEDULE_OUT}")


def overall_record(competitor):
    """The team's season record, like "10-7"."""
    recs = competitor.get("records") or []
    for r in recs:
        if r.get("type") == "total" or r.get("name", "").lower() == "overall":
            return r.get("summary")
    return recs[0].get("summary") if recs else None


def betting_line(comp):
    """Spread, over/under and moneylines from the first sportsbook ESPN lists, or None if not posted."""
    odds = comp.get("odds") or []
    if not odds:
        return None
    o = odds[0]

    def moneyline(side):
        block = (o.get("moneyline") or {}).get(side) or {}
        for when in ("close", "current", "open"):
            value = (block.get(when) or {}).get("odds")
            if value:
                return value
        return None

    line = {
        "book": (o.get("provider") or {}).get("name"),
        "spread": o.get("details"),  # e.g. "MEM -2.5" or "EVEN"
        "total": o.get("overUnder"),
        "mlAway": moneyline("away"),
        "mlHome": moneyline("home"),
    }
    return line if any(line[k] for k in ("spread", "total", "mlAway", "mlHome")) else None


if __name__ == "__main__":
    configure(sys.argv[1] if len(sys.argv) > 1 else "nba")
    main()
