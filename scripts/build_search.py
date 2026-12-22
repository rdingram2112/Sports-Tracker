"""Builds data/search.json: every team and player the site has a page for, for the header search.

Rows are [name, league, kind, id, team, extra, logo, games]:
  league  nba | ncaab | nfl | cfb | mlb | a soccer competition (epl, ucl, ...)
  kind    team | player (basketball, baseball) | qb | rb | wr | dl (football page types)
  id      what the page's link uses (team abbreviation or id, player id)
  team    the player's team abbreviation (blank for teams)
  extra   position for players; nickname / short name for teams (searched too)
  logo    team logo URL (teams only)
  games   games played this season (players), to rank well-known players first among equal matches
Run after the league updates; it only reads files they wrote.
"""
import json
from pathlib import Path

from fetch_soccer import LEAGUES as SOCCER

DATA = Path(__file__).resolve().parent.parent / "data"
OUT = DATA / "search.json"


def read(path):
    p = DATA / path
    return json.loads(p.read_text()) if p.exists() else None


def basketball(league, rows):
    games = read(f"{league}/games.json")
    players = read(f"{league}/players.json")
    if not games:
        return
    teams = games["teams"]
    for abbr, t in teams.items():
        if league == "ncaab" and not t.get("d1"):
            continue
        rows.append([t.get("name") or abbr, league, "team", abbr, abbr, t.get("short", ""), t.get("logo", ""), 0])
    if players:
        pi = players["cols"].index("player") if "player" in players["cols"] else None
        gp = {}
        for r in players["rows"] if pi is not None else []:
            gp[str(r[pi])] = gp.get(str(r[pi]), 0) + 1
        for pid, p in players["players"].items():
            if league == "ncaab" and not teams.get(p.get("team"), {}).get("d1"):
                continue
            rows.append([p["name"], league, "player", pid, p.get("team", ""), p.get("pos", ""), "", gp.get(pid, 0)])


def football(league, rows):
    season = read(f"{league}/season.json")
    if not season:
        return
    teams, confs = season["teams"], season.get("conferences", {})
    for tid, t in teams.items():
        if league == "cfb" and t.get("conf") not in confs:
            continue  # FBS teams only: the ones with team pages
        name = t.get("full") or (f'{t["name"]} {t["mascot"]}' if t.get("mascot") and t["mascot"] not in t["name"] else t["name"])
        rows.append([name, league, "team", tid, t.get("abbr", ""), t.get("mascot", ""), t.get("logo", ""), 0])
    # A player can be in more than one file (a receiver who also runs): use the one he has the most games in
    best = {}
    for kind, f in (("qb", "qbs"), ("rb", "rbs"), ("wr", "wrs"), ("dl", "dls")):
        d = read(f"{league}/{f}.json")
        if not d:
            continue
        pi = d["cols"].index("player")
        games = {}
        for r in d["rows"]:
            games[str(r[pi])] = games.get(str(r[pi]), 0) + 1
        for pid, p in d["players"].items():
            if not pid.isdigit():
                continue  # the page links need ESPN ids
            n = games.get(pid, 0)
            if n and (pid not in best or n > best[pid][0]):
                pos = p.get("pos") or {"qb": "QB", "rb": "RB"}.get(kind, "")
                best[pid] = (n, [p["name"], league, kind, pid, teams.get(str(p.get("team")), {}).get("abbr", ""), pos, "", n])
    rows.extend(v[1] for v in best.values())


def baseball(rows):
    season = read("mlb/season.json")
    if not season:
        return
    for abbr, t in season["teams"].items():
        rows.append([t.get("name") or abbr, "mlb", "team", abbr, abbr, t.get("short", ""), t.get("logo", ""), 0])
    best = {}
    for f in ("hitters", "pitchers"):
        d = read(f"mlb/{f}.json")
        if not d:
            continue
        gi = d["cols"].index("g")
        for r in d["rows"].get("season", []):
            pid, n = str(r[0]), r[gi] or 0
            p = d["players"].get(pid, {})
            if pid not in best or n > best[pid][0]:
                best[pid] = (n, [p.get("name", pid), "mlb", "player", pid, r[1], p.get("pos", ""), "", n])
    # every major-leaguer since 1871 (people.json, from the career files): retired players show their years,
    # and everyone ranks by career games
    people = read("mlb/people.json")
    if people:
        for pid, (name, first, last, team, gh, gp, active) in people["players"].items():
            games = max(gh, gp)
            if pid in best:
                best[pid][1][7] = games
            elif not active:
                best[pid] = (games, [name, "mlb", "player", pid, team, f"{first}–{last}" if first != last else str(first), "", games])
    rows.extend(v[1] for v in best.values())


def soccer(rows):
    """Clubs and players once each: a club under its domestic league if it's one of ours, a player where he plays most."""
    clubs, best = set(), {}
    for lg in SOCCER:   # the domestic leagues come before the European cups
        season, d = read(f"{lg}/season.json"), read(f"{lg}/players.json")
        if not season or not d:
            continue
        for tid, t in season["teams"].items():
            if tid not in clubs:
                clubs.add(tid)
                rows.append([t["name"], lg, "team", tid, t.get("abbr", ""), t.get("short", ""), t.get("logo", ""), 0])
        n, team = {}, {}
        for r in d["rows"]:
            n[r[1]] = n.get(r[1], 0) + 1
            team[r[1]] = r[2]
        for pid, p in d["players"].items():
            if n.get(pid, 0) > best.get(pid, (0,))[0]:
                best[pid] = (n[pid], [p["name"], lg, "player", pid, season["teams"].get(team[pid], {}).get("abbr", ""), p.get("pos", ""), "", n[pid]])
    rows.extend(v[1] for v in best.values())


def main():
    rows = []
    for lg in ("nba", "ncaab"):
        basketball(lg, rows)
    for lg in ("nfl", "cfb"):
        football(lg, rows)
    baseball(rows)
    soccer(rows)
    OUT.write_text(json.dumps({"cols": ["name", "league", "kind", "id", "team", "extra", "logo", "games"], "rows": rows},
                              separators=(",", ":"), ensure_ascii=False))
    print(f"search index: {len(rows)} entries, {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
