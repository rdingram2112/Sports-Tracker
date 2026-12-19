"""NFL data for the site's NFL views (same file formats as college football, in data/nfl/).

Sources:
  - ESPN's public API: schedule, scores, records, team logos, betting lines before kickoff, total yards
    per game (box scores, downloaded once per game), and player bios and career stats.
  - nflverse (github.com/nflverse): play-by-play with EPA, win probability, air yards and expected
    completion probability; the schedule's ESPN game ids, division-game flags and closing lines; and the
    player list that links nflverse ids to ESPN ids (for photos and bios).

Writes:
  data/nfl/season.json   weeks and games, plus one row per team per completed game with points, yards,
                         EPA (raw and opponent-adjusted) and play-by-play rates, like data/cfb/season.json
  data/nfl/qbs.json, rbs.json, wrs.json      per player per game, like the college files
  data/nfl/qbcareers.json, rbcareers.json, wrcareers.json   bios and season-by-season careers
  data/nfl/pastepa.json  EPA per dropback / rush / target for past seasons (each season computed once)

Garbage time: plays where the offense's win probability is under 5% or over 95% are left out of EPA,
success and the other rate stats (box-score totals count every play). Success uses the same yardage
rule as college: 50% of the yards to go on 1st down, 70% on 2nd, 100% on 3rd/4th.
"""
import csv
import gzip
import io
import json
import sys
from tv import tv_of  # noqa: E402
import time
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_cfb import (RESULT_COLS, EPA_COLS, ADJ_COLS, PBP_KEYS, PBP_COLS, RATE_SPLITS, ADJ_RATE_COLS,  # noqa: E402
                      SIT_COLS, TAO_COLS, AY_COLS, box_numbers, adjust_for_opponents, betting_line, calendar_weeks, get_json, load, overall_record)

BASE = "https://site.api.espn.com/apis/site/v2/sports/football/nfl"
ATHLETE = "https://site.api.espn.com/apis/common/v3/sports/football/nfl/athletes"
NFLVERSE = "https://github.com/nflverse/nflverse-data/releases/download"
SCHEDULE_CSV = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
DIR = Path(__file__).resolve().parent.parent / "data" / "nfl"
FIRST_PAST_SEASON = 2016

DIVISIONS = {
    "afc-east": ("AFC East", ["BUF", "MIA", "NE", "NYJ"]), "afc-north": ("AFC North", ["BAL", "CIN", "CLE", "PIT"]),
    "afc-south": ("AFC South", ["HOU", "IND", "JAX", "TEN"]), "afc-west": ("AFC West", ["DEN", "KC", "LAC", "LV"]),
    "nfc-east": ("NFC East", ["DAL", "NYG", "PHI", "WSH"]), "nfc-north": ("NFC North", ["CHI", "DET", "GB", "MIN"]),
    "nfc-south": ("NFC South", ["ATL", "CAR", "NO", "TB"]), "nfc-west": ("NFC West", ["ARI", "LAR", "SEA", "SF"]),
}
DIV_OF = {abbr: div for div, (_, teams) in DIVISIONS.items() for abbr in teams}
# nflverse abbreviations that differ from ESPN's
NFLVERSE_ABBR = {"LA": "LAR", "WAS": "WSH"}

QB_COLS = ["gameId", "week", "player", "team", "opp", "confGame", "comp", "att", "yds", "td", "int", "db", "epa",
           "cpAtt", "cpComp", "cpExp", "car", "ryds", "rtd", "airN", "air"]
RB_COLS = ["gameId", "week", "player", "team", "opp", "confGame", "car", "ryds", "rtd", "rec", "recYds", "recTd",
           "n", "epa", "succ", "expl12", "expl20", "stuff", "hl", "hlOpp", "rz", "gl", "syAtt", "syConv",
           "tgt", "tgtN", "tgtEpa", "teamRush"]
WR_COLS = ["gameId", "week", "player", "team", "opp", "confGame", "rec", "recYds", "recTd", "car", "ryds", "rtd",
           "tgt", "cat", "tyds", "rz", "airN", "air", "yacN", "yac", "n", "epa", "succ", "expl", "teamTgt", "teamAir"]


def download(url, retries=3):
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "sports-tracker"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except Exception:
            if i == retries - 1:
                raise
            time.sleep(2 * (i + 1))


def read_csv(url):
    raw = download(url)
    if url.endswith(".gz"):
        raw = gzip.decompress(raw)
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8"))))


def num(v, default=0.0):
    try:
        return float(v) if v not in ("", "NA", None) else default
    except ValueError:
        return default


def flag(v):
    return v in ("1", "1.0", "TRUE", "True")


def is_garbage(p):
    wp = num(p.get("wp"), 0.5)
    return wp < 0.05 or wp > 0.95


def yard_success(p):
    if flag(p.get("touchdown")) and p.get("td_team") == p.get("posteam"):
        return True
    if flag(p.get("interception")) or flag(p.get("fumble_lost")):
        return False
    down, dist = int(num(p.get("down"))), num(p.get("ydstogo"))
    need = dist * (0.5 if down == 1 else 0.7 if down == 2 else 1.0)
    return num(p.get("yards_gained")) >= need


def scrimmage_plays(rows):
    """Real snaps: passes (incl. sacks and scrambles) and runs with a down, no two-point tries or no-plays."""
    for p in rows:
        if p.get("season_type") not in ("REG", "POST") or p.get("play_type") not in ("pass", "run", "qb_kneel", "qb_spike"):
            continue
        if flag(p.get("two_point_attempt")) or p.get("down") in ("", "NA") or p.get("epa") in ("", "NA"):
            continue
        yield p


def team_counts(plays):
    """PBP_KEYS counts for one offense in one game (garbage time excluded)."""
    c = dict.fromkeys(PBP_KEYS, 0)
    for p in plays:
        if is_garbage(p) or p.get("play_type") in ("qb_kneel", "qb_spike"):
            continue
        down, dist = int(num(p["down"])), num(p["ydstogo"])
        s = yard_success(p)
        c["N"] += 1
        c["Succ"] += s
        early = down <= 2
        c["EarlyN" if early else "LateN"] += 1
        c["EarlyS" if early else "LateS"] += s
        std = down == 1 or (down == 2 and dist <= 7) or (down >= 3 and dist <= 4)
        c["StdN" if std else "PdN"] += 1
        c["StdS" if std else "PdS"] += s
        sack = flag(p.get("sack"))
        if flag(p.get("qb_dropback")):
            c["Db"] += 1
            c["Sacks"] += sack
            c["Press"] += sack or flag(p.get("qb_hit"))
        c["Havoc"] += (sack or flag(p.get("interception")) or flag(p.get("fumble_forced")) or flag(p.get("fumble"))
                       or flag(p.get("tackled_for_loss")) or p.get("pass_defense_1_player_id") not in ("", "NA", None))
    return [c[k] for k in PBP_KEYS]


def team_epa(plays):
    """EPA_COLS offense half: plays, EPA, dropbacks, dropback EPA, designed runs, run EPA (garbage time excluded)."""
    out = [0, 0.0, 0, 0.0, 0, 0.0]
    for p in plays:
        if is_garbage(p) or p.get("play_type") in ("qb_kneel", "qb_spike"):
            continue
        e = num(p["epa"])
        out[0] += 1
        out[1] += e
        if flag(p.get("qb_dropback")):
            out[2] += 1
            out[3] += e
        elif flag(p.get("rush")):
            out[4] += 1
            out[5] += e
    return [round(v, 3) if isinstance(v, float) else v for v in out]


def highlight(gain):
    return 0.5 * min(gain - 4, 6) + max(gain - 10, 0) if gain >= 4 else 0.0


def nfl_edge_of(players):
    """edge_of(our player id) for defensive linemen: PFF's position (ED or DI), else Next Gen Stats', else DE/DT."""
    import fb_def
    edge = {}
    for p in players:
        pff, ngs, pos = p.get("pff_position"), p.get("ngs_position"), p.get("position")
        if pff in ("ED", "DI"):
            e = pff == "ED"
        elif ngs in ("EDGE", "INTERIOR_LINE"):
            e = ngs == "EDGE"
        elif pos in ("DE", "DT", "NT"):
            e = pos == "DE"
        else:
            e = fb_def.college_edge(pos, p.get("weight"))
        edge[p.get("espn_id") or p.get("gsis_id")] = e
    return lambda pid: edge.get(pid, False)


def add_routes(wrs, plays_by_game, teams_by_abbr, year, gid_map, id_of_pfr):
    """Adds "routes" to each receiver-game: an estimate of routes run, his share of the team's offensive snaps
    times the team's dropbacks (real route charting isn't public; receivers run a route on nearly every dropback
    they're on the field for, tight ends a little less). None when the game has no snap counts yet."""
    drops = {}
    for gid, plays in plays_by_game.items():
        for p in plays:
            if p.get("play_type") in ("pass", "run") and flag(p.get("qb_dropback")):
                t = teams_by_abbr.get(p.get("posteam"))
                if t:
                    drops[(gid, t)] = drops.get((gid, t), 0) + 1
    snaps, team_snaps = {}, {}
    try:
        for r in read_csv(f"{NFLVERSE}/snap_counts/snap_counts_{year}.csv"):
            gid, team = gid_map.get(r.get("game_id")), teams_by_abbr.get(r.get("team"))
            if not gid or not team:
                continue
            n = int(float(r.get("offense_snaps") or 0))
            team_snaps[(gid, team)] = max(team_snaps.get((gid, team), 0), n)
            pid = id_of_pfr.get(r.get("pfr_player_id"))
            if pid:
                snaps[(gid, pid)] = n
    except Exception as exc:
        print(f"  snap counts (routes): {exc}", file=sys.stderr)
    wrs["cols"] = wrs["cols"] + ["routes"]
    have = 0
    for row in wrs["rows"]:
        gid, pid, team = row[0], row[2], row[3]
        n, total, d = snaps.get((gid, pid)), team_snaps.get((gid, team)), drops.get((gid, team))
        est = round(n / total * d, 1) if n is not None and total and d is not None else None
        have += est is not None
        row.append(est)
    print(f"Routes estimated for {have} of {len(wrs['rows'])} receiver-games")


class Ids:
    """nflverse player ids -> our ids (ESPN's when known, so photos and bios work), names and positions."""

    def __init__(self, players):
        self.by_gsis = {}
        for p in players:
            g = p.get("gsis_id")
            if g:
                self.by_gsis[g] = {"id": p.get("espn_id") or g, "name": p.get("display_name") or "",
                                   "pos": p.get("position") or "", "espn": p.get("espn_id") or ""}

    def get(self, gsis):
        return self.by_gsis.get(gsis) or {"id": gsis, "name": gsis, "pos": "", "espn": ""}


def player_games(plays_by_game, ids, meta, teams_by_abbr):
    """qbs/rbs/wrs rows from every snap of every completed game."""
    qb, rb, wr, players = {}, {}, {}, {}
    team_rush, team_tgt, team_air = {}, {}, {}

    def row(store, gid, pid, team, cols):
        return store.setdefault((gid, pid, team), dict.fromkeys(cols[6:], 0))

    for gid, plays in plays_by_game.items():
        for p in plays:
            team = teams_by_abbr.get(p["posteam"])
            if not team:
                continue
            garbage = is_garbage(p)
            e = num(p["epa"])
            gain = num(p.get("yards_gained"))
            ytg = num(p.get("yardline_100"), 100)
            down, dist = int(num(p["down"])), num(p["ydstogo"])
            if p.get("play_type") == "qb_spike":  # an official incompletion, but not a real play
                qid = p.get("passer_player_id") or p.get("passer_id")
                if qid not in ("", "NA", None):
                    who = ids.get(qid)
                    players[who["id"]] = who
                    row(qb, gid, who["id"], team, QB_COLS)["att"] += 1
                continue
            dropback = flag(p.get("qb_dropback"))
            attempt = p.get("play_type") == "pass" and not flag(p.get("sack")) and p.get("passer_player_id") not in ("", "NA")
            # Quarterback: every dropback (incl. sacks and scrambles) for EPA; official passing for the box score
            qid = p.get("passer_id") or p.get("passer_player_id")
            if dropback and qid not in ("", "NA", None):
                who = ids.get(qid)
                r = row(qb, gid, who["id"], team, QB_COLS)
                players[who["id"]] = who
                if attempt:
                    r["att"] += 1
                    r["comp"] += flag(p.get("complete_pass"))
                    r["yds"] += num(p.get("passing_yards"))
                    r["td"] += flag(p.get("pass_touchdown"))
                    r["int"] += flag(p.get("interception"))
                    if p.get("air_yards") not in ("", "NA", None):  # aDOT: every attempt, like the official depth stats
                        r["airN"] += 1
                        r["air"] += num(p.get("air_yards"))
                if not garbage:
                    r["db"] += 1
                    r["epa"] += e
                    if attempt and p.get("cp") not in ("", "NA"):
                        r["cpAtt"] += 1
                        r["cpComp"] += flag(p.get("complete_pass"))
                        r["cpExp"] += num(p.get("cp"))
            # Rushing (designed runs and scrambles count as carries, like the official stats)
            rid = p.get("rusher_player_id")
            if p.get("play_type") in ("run", "qb_kneel") and rid not in ("", "NA", None):
                who = ids.get(rid)
                players[who["id"]] = who
                ryds, rtd = num(p.get("rushing_yards")), flag(p.get("rush_touchdown")) and p.get("td_player_id") in (rid, "", "NA", None)
                if flag(p.get("rush")):
                    team_rush[(gid, team)] = team_rush.get((gid, team), 0) + 1
                for store, cols in ((qb, QB_COLS), (rb, RB_COLS), (wr, WR_COLS)):
                    if store is qb and who["pos"] != "QB":
                        continue
                    if store is not qb and who["pos"] == "QB":
                        continue
                    r = row(store, gid, who["id"], team, cols)
                    r["car"] += 1
                    r["ryds"] += ryds
                    r["rtd"] += rtd
                if who["pos"] != "QB":
                    r = row(rb, gid, who["id"], team, RB_COLS)
                    r["rz"] += ytg <= 20
                    r["gl"] += ytg <= 5
                    if down >= 3 and dist <= 2:
                        r["syAtt"] += 1
                        r["syConv"] += gain >= dist or rtd
                    if not garbage and flag(p.get("rush")) and p.get("play_type") == "run":
                        r["n"] += 1
                        r["epa"] += e
                        r["succ"] += yard_success(p)
                        r["expl12"] += gain >= 12
                        r["expl20"] += gain >= 20
                        r["stuff"] += gain <= 0
                        if gain >= 4:
                            r["hlOpp"] += 1
                            r["hl"] += highlight(gain)
            # Targets
            if attempt:
                team_tgt[(gid, team)] = team_tgt.get((gid, team), 0) + 1
                air = p.get("air_yards")
                if air not in ("", "NA"):
                    team_air[(gid, team)] = team_air.get((gid, team), 0) + num(air)
                tid = p.get("receiver_player_id")
                if tid in ("", "NA", None):
                    continue
                who = ids.get(tid)
                players[who["id"]] = who
                caught = flag(p.get("complete_pass"))
                recyds = num(p.get("receiving_yards"))
                # After a catch-and-lateral, the yards past the lateral (and the TD) go to whoever got the ball
                lat = p.get("lateral_receiver_player_id")
                if caught and lat not in ("", "NA", None):
                    lw = ids.get(lat)
                    players[lw["id"]] = lw
                    for store, cols in ((rb, RB_COLS), (wr, WR_COLS)):
                        lr = row(store, gid, lw["id"], team, cols)
                        lr["recYds"] += num(p.get("lateral_receiving_yards"))
                        lr["recTd"] += flag(p.get("pass_touchdown")) and p.get("td_player_id") == lat
                for store, cols in ((rb, RB_COLS), (wr, WR_COLS)):
                    r = row(store, gid, who["id"], team, cols)
                    r["tgt"] += 1
                    r["rec"] += caught
                    r["recYds"] += recyds
                    r["recTd"] += caught and flag(p.get("pass_touchdown")) and p.get("td_player_id") in (tid, "", "NA", None)
                    if store is rb:
                        if not garbage:
                            r["tgtN"] += 1
                            r["tgtEpa"] += e
                    else:
                        r["cat"] += caught
                        r["tyds"] += recyds
                        r["rz"] += ytg <= 20
                        if air not in ("", "NA"):
                            r["airN"] += 1
                            r["air"] += num(air)
                            if caught:
                                r["yacN"] += 1
                                r["yac"] += num(p.get("yards_after_catch"))
                        if not garbage:
                            r["n"] += 1
                            r["epa"] += e
                            r["succ"] += caught and yard_success(p)
                            r["expl"] += caught and gain >= 20

    def out(store, cols, positions, team_cols):
        rows, used = [], {}
        for (gid, pid, team), v in store.items():
            who = players.get(pid, {})
            if who.get("pos") not in positions or (gid, team) not in meta:
                continue
            week, opp, conf = meta[(gid, team)]
            vals = [round(v[k], 3) if isinstance(v[k], float) else int(v[k]) if isinstance(v[k], bool) else v[k] for k in cols[6:]]
            vals = [int(x) if isinstance(x, float) and x.is_integer() and k not in ("epa", "tgtEpa", "hl", "cpExp") else x
                    for k, x in zip(cols[6:], vals)]
            extra = team_cols(gid, team)
            if extra:
                vals = vals[:len(vals) - len(extra)] + extra
            rows.append([gid, week, pid, team, opp, conf] + vals)
            used[pid] = {"name": who.get("name") or pid, "team": team, "pos": who.get("pos")}
        rows.sort(key=lambda r: (r[1], r[0], r[2]))
        return {"cols": cols, "players": dict(sorted(used.items())), "rows": rows}

    qbs = out(qb, QB_COLS, {"QB"}, lambda g, t: None)
    rbs = out(rb, RB_COLS, {"RB", "FB"}, lambda g, t: [team_rush.get((g, t), 0)])
    wrs = out(wr, WR_COLS, {"WR", "TE"}, lambda g, t: [team_tgt.get((g, t), 0), round(team_air.get((g, t), 0), 1)])
    # RB/FB show as RB, positions besides WR/TE never reach the receiver file
    for pid in rbs["players"]:
        rbs["players"][pid]["pos"] = "RB"
    for d in (qbs, rbs, wrs):
        for p in d["players"].values():
            p.pop("pos", None) if d is not wrs else None
    return qbs, rbs, wrs


def past_epa(ids, cache_path, current_year):
    """{season: {player id: [EPA per dropback, EPA per designed run, EPA per target, CPOE, CPOE attempts,
    target share %, air-yards share %, WOPR, RACR, aDOT (quarterbacks, every attempt with air yards)]}} for past seasons.

    Target and air-yards shares are of his team's in the games he was targeted in (so trades work), like this season's.

    CPOE (completion % over expected) uses nflverse's expected completion (cp) on each pass attempt, like this season's.

    Each season's play-by-play (about 15 MB) is downloaded once; garbage time is excluded like this season's."""
    cache = load(cache_path, {})
    for season in range(FIRST_PAST_SEASON, int(current_year)):
        # seasons saved before CPOE (and then QB aDOT) was added are worked out again
        if str(season) in cache and all(len(v) >= 10 for v in cache[str(season)].values()):
            continue
        try:
            rows = read_csv(f"{NFLVERSE}/pbp/play_by_play_{season}.csv.gz")
        except Exception as exc:
            print(f"  past play-by-play {season}: {exc}", file=sys.stderr)
            continue
        acc, cp, depth = {}, {}, {}  # depth: passer -> [attempts with air yards, air yards]
        team_tg, team_ay, rec = {}, {}, {}   # (game, team) totals; (player) -> {game: [tgt, air, yds]} and team
        for p in scrimmage_plays(rows):
            if p.get("season_type") != "REG":
                continue
            # Targets and air yards, every play (like this season's shares)
            if p.get("play_type") == "pass" and not flag(p.get("sack")) and p.get("passer_player_id") not in ("", "NA"):
                k = (p.get("game_id"), p.get("posteam"))
                air = p.get("air_yards")
                team_tg[k] = team_tg.get(k, 0) + 1
                if air not in ("", "NA"):
                    team_ay[k] = team_ay.get(k, 0) + num(air)
                    qb = depth.setdefault(ids.get(p["passer_player_id"])["id"], [0, 0.0])
                    qb[0] += 1
                    qb[1] += num(air)
                tid = p.get("receiver_player_id")
                if tid not in ("", "NA", None):
                    r = rec.setdefault(ids.get(tid)["id"], {}).setdefault(k, [0, 0, 0.0, 0.0])  # tgt, airN, air, yds
                    r[0] += 1
                    if air not in ("", "NA"):
                        r[1] += 1
                        r[2] += num(air)
                    r[3] += num(p.get("receiving_yards"))
            if is_garbage(p):
                continue
            e = num(p["epa"])
            g = p.get("passer_id")
            if flag(p.get("pass_attempt")) and not flag(p.get("sack")) and g not in ("", "NA", None) and p.get("cp") not in ("", "NA", None):
                c = cp.setdefault(ids.get(g)["id"], [0, 0.0, 0.0])  # attempts, completions, expected completions
                c[0] += 1
                c[1] += flag(p.get("complete_pass"))
                c[2] += num(p.get("cp"))
            for col, slot, ok in (("passer_id", 0, flag(p.get("qb_dropback"))),
                                  ("rusher_player_id", 1, flag(p.get("rush"))),
                                  ("receiver_player_id", 2, p.get("play_type") == "pass" and not flag(p.get("sack")))):
                g = p.get(col)
                if ok and g not in ("", "NA", None):
                    a = acc.setdefault(ids.get(g)["id"], [0.0, 0, 0.0, 0, 0.0, 0])
                    a[slot * 2] += e
                    a[slot * 2 + 1] += 1
        def share(pid):
            """[target share %, air-yards share %, WOPR, RACR] for receivers with 20+ targets."""
            games = rec.get(pid)
            if not games:
                return [None] * 4
            tgt = sum(v[0] for v in games.values())
            air_n = sum(v[1] for v in games.values())
            air = sum(v[2] for v in games.values())
            yds = sum(v[3] for v in games.values())
            ttg = sum(team_tg.get(k, 0) for k in games)
            tay = sum(team_ay.get(k, 0) for k in games)
            if tgt < 20 or not ttg or tay <= 0 or air_n < tgt * 0.6:
                return [None] * 4
            ts, ays = tgt / ttg, max(0.0, air) / tay
            racr = yds / (air / air_n * tgt) if air > 0 else None
            return [round(ts * 100, 1), round(ays * 100, 1), round(1.5 * ts + 0.7 * ays, 3), round(racr, 3) if racr is not None else None]

        for pid in [*rec, *depth]:  # receivers and passers with no garbage-free plays still get shares and aDOT
            acc.setdefault(pid, [0.0, 0, 0.0, 0, 0.0, 0])
        cache[str(season)] = {pid: [round(a[0] / a[1], 3) if a[1] >= 20 else None,
                                    round(a[2] / a[3], 3) if a[3] >= 20 else None,
                                    round(a[4] / a[5], 3) if a[5] >= 10 else None,
                                    round((cp[pid][1] - cp[pid][2]) / cp[pid][0] * 100, 2) if cp.get(pid, [0])[0] >= 20 else None,
                                    cp.get(pid, [0])[0]] + share(pid)
                                   + [round(depth[pid][1] / depth[pid][0], 2) if depth.get(pid, [0])[0] >= 20 else None]
                                   for pid, a in acc.items()}
        print(f"Past EPA {season}: {len(cache[str(season)])} players")
        cache_path.write_text(json.dumps(cache, separators=(",", ":"), sort_keys=True))
    return cache


# Every player with a page gets his career (a veteran in a small role this season still has a long history),
# so "min" is just: played at least one game here.
CAREER_KINDS = {
    "qb": {"file": "qbs.json", "touch": ("att",), "min": 1, "cats": ("passing", "rushing"), "epa": 0},
    "rb": {"file": "rbs.json", "touch": ("car", "rec"), "min": 1, "cats": ("rushing", "receiving"), "epa": 1},
    "wr": {"file": "wrs.json", "touch": ("tgt",), "min": 1, "cats": ("rushing", "receiving"), "epa": 2},
    "dl": {"file": "dls.json", "touch": ("tkl", "press"), "min": 1, "cats": ("defensive",), "epa": None},
}


def three_and_outs(pbp, gid_map, teams_by_abbr):
    """{(ESPN game id, team id): [drives, three-and-outs]}: a three-and-out is a drive that ends in a punt without a
    first down. Drives that just run out the half or the game aren't counted."""
    drives = {}
    for p in pbp:
        team = teams_by_abbr.get(p.get("posteam") or "")
        gid = gid_map.get(p.get("game_id"))
        if not team or not gid or not p.get("fixed_drive"):
            continue
        d = drives.setdefault((gid, team, p["fixed_drive"]), {"result": "", "fd": 0.0})
        d["result"] = p.get("fixed_drive_result") or d["result"]
        try:
            d["fd"] = max(d["fd"], float(p.get("drive_first_downs") or 0))
        except ValueError:
            pass
    out = {}
    for (gid, team, _), d in drives.items():
        if not d["result"] or d["result"] == "End of half":
            continue
        c = out.setdefault((gid, team), [0, 0])
        c[0] += 1
        c[1] += d["result"] == "Punt" and d["fd"] == 0
    return out


KICK_TYPES = {"punt", "field_goal"}
SNAP_TYPES = {"pass", "run", "qb_kneel", "qb_spike", "punt", "field_goal", "no_play"}


def available_yards(pbp, gid_map, teams_by_abbr):
    """{(ESPN game id, team id): [yards gained, yards available]} over a team's drives: a drive's available yards are
    the distance from where it started to the end zone; it gains what it covered (a touchdown covers all of it; a
    punt, field goal try or turnover ends at the final snap). Drives that run out the half or game don't count."""
    drives = {}
    for p in pbp:
        team = teams_by_abbr.get(p.get("posteam") or "")
        gid = gid_map.get(p.get("game_id"))
        if not team or not gid or not p.get("fixed_drive") or p.get("play_type") not in SNAP_TYPES:
            continue
        try:
            ytg = float(p.get("yardline_100") or "nan")
        except ValueError:
            continue
        if ytg != ytg:
            continue
        d = drives.setdefault((gid, team, p["fixed_drive"]), {"start": ytg, "last": None, "result": ""})
        d["last"] = p
        d["result"] = p.get("fixed_drive_result") or d["result"]
    out = {}
    for (gid, team, _), d in drives.items():
        res, last = d["result"], d["last"]
        if not res or res == "End of half" or last is None:
            continue
        snap = float(last.get("yardline_100") or d["start"])
        if res == "Touchdown":
            end = 0.0
        elif res in ("Punt", "Field goal", "Missed field goal", "Turnover", "Opp touchdown") or last.get("play_type") in KICK_TYPES:
            end = snap  # the final snap (a turnover's return isn't the offense's)
        else:  # turnover on downs, safety: where the last play ended
            try:
                end = snap - float(last.get("yards_gained") or 0)
            except ValueError:
                end = snap
        end = max(0.0, min(100.0, end))
        c = out.setdefault((gid, team), [0.0, 0.0])
        c[0] += d["start"] - end
        c[1] += d["start"]
    return {k: [round(v[0], 1), round(v[1], 1)] for k, v in out.items()}


def build_careers(kind, past, extra_bio, year, season_charting=None):
    """ESPN bio and career lines (refreshed weekly) plus our past-season EPA, like data/cfb/*careers.json."""
    cfg = CAREER_KINDS[kind]
    q = json.loads((DIR / cfg["file"]).read_text())
    c = {k: i for i, k in enumerate(q["cols"])}
    touches = {}
    for r in q["rows"]:
        touches[r[c["player"]]] = touches.get(r[c["player"]], 0) + sum(r[c[k]] for k in cfg["touch"]) + 1  # +1: a game
    wanted = [pid for pid, t in touches.items() if t >= cfg["min"] and pid.isdigit()]  # ESPN ids only
    cache_path = DIR / f"{kind}careercache.json"
    cache = load(cache_path, {"players": {}})
    today = date.today()
    due = [pid for pid in wanted if pid not in cache["players"]
           or (today - date.fromisoformat(cache["players"][pid].get("fetched", "2000-01-01"))).days > 7]
    due.sort(key=lambda pid: (pid in cache["players"], cache["players"].get(pid, {}).get("fetched", "")))  # missing first, then stalest
    for pid in due[:300]:
        try:
            a = get_json(f"{ATHLETE}/{pid}").get("athlete", {})
            st = get_json(f"{ATHLETE}/{pid}/stats")
        except Exception as exc:
            print(f"  {kind} {pid}: {exc}", file=sys.stderr)
            continue
        seasons = {}
        for cat in st.get("categories", []):
            if cat.get("name") not in cfg["cats"]:
                continue
            labels = cat.get("labels", [])
            for row in cat.get("statistics", []):
                season = str((row.get("season") or {}).get("year") or "")
                team = row.get("teamSlug") or ""
                if not row.get("teamId") or "total" in team.lower():
                    continue  # a traded player's combined line; each team has its own
                s = seasons.setdefault((season, team), {"season": season, "teamSlug": team, "teamId": str(row.get("teamId") or "")})
                vals = dict(zip(labels, row.get("stats", [])))

                def n(k):
                    try:
                        return int(float(str(vals.get(k, "0")).replace(",", "")))
                    except ValueError:
                        return 0
                s["gp"] = max(s.get("gp", 0), n("GP"))
                if cat["name"] == "defensive":
                    try:
                        sk = float(str(vals.get("SACK", "0")).replace(",", ""))
                    except ValueError:
                        sk = 0.0
                    s.update(tkl=n("TOT"), solo=n("SOLO"), sacks=sk, ff=n("FF"), pd=n("PD"), int=n("INT"), stf=n("STF"))
                elif cat["name"] == "passing":
                    s.update(cmp=n("CMP"), att=n("ATT"), yds=n("YDS"), td=n("TD"), int=n("INT"), sacks=n("SACK"))
                elif cat["name"] == "rushing":
                    s.update(car=n("CAR"), ryds=n("YDS"), rtd=n("TD"), rlng=n("LNG"))
                else:
                    s.update(rec=n("REC"), recYds=n("YDS"), recTd=n("TD"), tgt=n("TGTS"))
        cache["players"][pid] = {
            "name": a.get("displayName", ""), "height": a.get("displayHeight", ""), "weight": a.get("displayWeight", ""),
            "birthPlace": a.get("displayBirthPlace", ""), "jersey": a.get("displayJersey", ""),
            "position": (a.get("position") or {}).get("abbreviation", ""),
            "college": (a.get("college") or {}).get("name", ""), "draft": a.get("displayDraft", ""),
            "age": a.get("age"), "experience": a.get("displayExperience", ""),
            "seasons": sorted(seasons.values(), key=lambda s: s["season"]),  # within a season, ESPN's order (by date)
            "fetched": today.isoformat(),
        }
        time.sleep(0.1)
    cache_path.write_text(json.dumps(cache, separators=(",", ":"), sort_keys=True))
    out = {}
    for pid in wanted:
        p = cache["players"].get(pid)
        if not p:
            continue
        out[pid] = {k: p.get(k) for k in ("name", "height", "weight", "birthPlace", "jersey", "position",
                                          "college", "draft", "age", "experience")}
        def past_row(s):
            v = past.get(s["season"], {}).get(pid) or [None] * 5
            row = dict(s, epa=None if cfg["epa"] is None else v[cfg["epa"]])
            if kind == "qb" and len(v) >= 5:
                row.update(cpoe=v[3], cpAtt=v[4])  # completion % over expected, and the throws it covers
            if kind == "qb" and len(v) >= 10:
                row.update(adot=v[9])  # average depth of his throws (attempts with air yards)
            if kind == "wr" and len(v) >= 9:
                row.update(tgtShare=v[5], airShare=v[6], wopr=v[7], racr=v[8])
            if kind == "dl" and season_charting:
                row.update(season_charting.get(pid, {}).get(s["season"], {}))  # coverage and missed tackles (2018+)
            return row
        out[pid]["seasons"] = [past_row(s) for s in p["seasons"] if s["season"] != str(year)] + \
                              [dict(s, epa=None) for s in p["seasons"] if s["season"] == str(year)]
        out[pid]["seasons"].sort(key=lambda s: s["season"])
        if kind == "dl" and season_charting:
            # charting is one line per season: a traded player's goes on his last team that season, not on each
            ch_keys = {k for v in season_charting.get(pid, {}).values() for k in v}
            rows = out[pid]["seasons"]
            for i, r in enumerate(rows):
                if any(o["season"] == r["season"] for o in rows[i + 1:]):
                    for k in ch_keys:
                        r.pop(k, None)
    (DIR / f"{kind}careers.json").write_text(json.dumps(out, separators=(",", ":"), sort_keys=True))
    print(f"Saved careers for {len(out)} {kind.upper()}s ({min(len(due), 300)} fetched this run)")


def main():
    DIR.mkdir(parents=True, exist_ok=True)
    first = get_json(f"{BASE}/scoreboard")
    year = first.get("season", {}).get("year")
    weeks = [w for w in calendar_weeks(first) if w["label"] != "Pro Bowl"]
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    current = next((i for i, w in enumerate(weeks) if (w["end"] or "") >= now), len(weeks) - 1)

    box_cache = load(DIR / "boxscores.json", {})
    line_cache = load(DIR / "lines.json", {})
    sit_cache = load(DIR / "situational.json", {})
    sched = {g["espn"]: g for g in read_csv(SCHEDULE_CSV) if g.get("season") == str(year) and g.get("espn")}
    teams, results, out_weeks = {}, [], []
    confs = {div: {"name": name, "short": name} for div, (name, _) in DIVISIONS.items()}

    for wi, w in enumerate(weeks):
        events = first["events"] if (w["stype"], w["week"]) == (first["season"]["type"], first["week"]["number"]) else \
            get_json(f"{BASE}/scoreboard?seasontype={w['stype']}&week={w['week']}&dates={year}").get("events", [])
        games = []
        for ev in events:
            if not ev.get("competitions"):
                continue
            comp = ev["competitions"][0]
            st = ev["status"]["type"]
            sides = {}
            for c in comp["competitors"]:
                t = c["team"]
                tid, abbr = str(t["id"]), t.get("abbreviation", "")
                if abbr not in DIV_OF:
                    continue
                teams[tid] = {"name": t.get("shortDisplayName") or t.get("name", ""), "full": t.get("displayName", ""),
                              "abbr": abbr, "mascot": t.get("name", ""),
                              "logo": f"https://a.espncdn.com/i/teamlogos/nfl/500/{abbr.lower()}.png", "conf": DIV_OF[abbr]}
                sides[c["homeAway"]] = {"id": tid, "score": c.get("score"), "record": overall_record(c), "rank": None}
            if len(sides) != 2:
                continue
            line = betting_line(comp)
            if line and st.get("state") == "pre":
                line_cache[ev["id"]] = line
            line = line or line_cache.get(ev["id"])
            s = sched.get(ev["id"])
            if not line and s and s.get("spread_line") not in ("", "NA"):
                # nflverse closing line: spread_line is how many points the home team is favored by
                sp = num(s["spread_line"])
                home, away = teams[sides["home"]["id"]]["abbr"], teams[sides["away"]["id"]]["abbr"]
                ml = lambda v: None if v in ("", "NA", None) else f"{int(num(v)):+d}"
                line = {"book": "Closing line", "spread": "EVEN" if sp == 0 else f"{home} -{sp:g}" if sp > 0 else f"{away} -{-sp:g}",
                        "total": num(s.get("total_line"), None), "mlAway": ml(s.get("away_moneyline")), "mlHome": ml(s.get("home_moneyline"))}
            a, h = sides["away"], sides["home"]
            div_game = int(DIV_OF[teams[a["id"]]["abbr"]] == DIV_OF[teams[h["id"]]["abbr"]])
            games.append({
                "id": ev["id"], "start": ev["date"], "state": st.get("state"), "detail": st.get("shortDetail", ""),
                "away": a, "home": h, "neutral": comp.get("neutralSite", False), "confGame": bool(div_game),
                "venue": (comp.get("venue") or {}).get("fullName", ""),
                "tv": tv_of(comp),
                "note": ((comp.get("notes") or [{}])[0] or {}).get("headline", ""), "line": line,
            })
            if st.get("state") == "post":
                if ev["id"] not in box_cache or ev["id"] not in sit_cache:
                    try:
                        y, third, rz = box_numbers(ev["id"], BASE)
                        box_cache[ev["id"]], sit_cache[ev["id"]] = y, {"third": third, "rz": rz}
                        time.sleep(0.2)
                    except Exception as exc:
                        print(f"  box score {ev['id']}: {exc}", file=sys.stderr)
                yards = box_cache.get(ev["id"], {})
                neutral = comp.get("neutralSite", False)
                ap, hp = int(num(a["score"])), int(num(h["score"]))
                for me, opp, pf, pa, site in ((a, h, ap, hp, -1), (h, a, hp, ap, 1)):
                    results.append([ev["id"], wi, ev["date"], me["id"], opp["id"], div_game, pf, pa,
                                    yards.get(me["id"]), yards.get(opp["id"]), 0 if neutral else site])
        games.sort(key=lambda g: (g["start"], g["id"]))
        out_weeks.append({**{k: w[k] for k in ("label", "dates", "stype", "week", "start", "end")}, "games": games})
        print(f"{w['label']}: {len(games)} games")
        time.sleep(0.2)
    results.sort(key=lambda r: (r[2], r[0], r[3]))

    # Play-by-play: nflverse game ids -> ESPN ids, nflverse team abbreviations -> ESPN team ids
    by_abbr = {t["abbr"]: tid for tid, t in teams.items()}
    teams_by_abbr = {k: by_abbr[NFLVERSE_ABBR.get(k, k)] for k in set(DIV_OF) | set(NFLVERSE_ABBR) if NFLVERSE_ABBR.get(k, k) in by_abbr}
    gid_map = {g["game_id"]: e for e, g in sched.items()}
    try:
        pbp = read_csv(f"{NFLVERSE}/pbp/play_by_play_{year}.csv.gz")
    except Exception as exc:
        print(f"  play-by-play: {exc}", file=sys.stderr)
        pbp = []
    done = {r[0] for r in results}
    plays_by_game = {}
    for p in scrimmage_plays(pbp):
        gid = gid_map.get(p.get("game_id"))
        if gid in done:
            plays_by_game.setdefault(gid, []).append(p)
    print(f"Play-by-play: {sum(len(v) for v in plays_by_game.values())} snaps in {len(plays_by_game)} of {len(done)} completed games")

    by_offense = {}
    for gid, plays in plays_by_game.items():
        for p in plays:
            by_offense.setdefault((gid, teams_by_abbr.get(p["posteam"])), []).append(p)
    for r in results:
        mine, theirs = by_offense.get((r[0], r[3])), by_offense.get((r[0], r[4]))
        r.extend((team_epa(mine) if mine else [None] * 6) + (team_epa(theirs) if theirs else [None] * 6))
    col = {k: i for i, k in enumerate(RESULT_COLS + EPA_COLS)}
    fbs = set(teams)
    adjust_for_opponents(results, fbs, col, [("offEpa", "offPlays", 250), ("offPassEpa", "offPassPlays", 120),
                                             ("offRushEpa", "offRushPlays", 120)])
    for r in results:
        mine, theirs = by_offense.get((r[0], r[3])), by_offense.get((r[0], r[4]))
        r.extend((team_counts(mine) if mine else [None] * len(PBP_KEYS)) + (team_counts(theirs) if theirs else [None] * len(PBP_KEYS)))
    col = {k: i for i, k in enumerate(RESULT_COLS + EPA_COLS + ADJ_COLS + PBP_COLS)}
    adjust_for_opponents(results, fbs, col, [("off" + e, "off" + n, sh) for e, n, sh in RATE_SPLITS])

    # Players
    players_path = DIR / "nflverse_players.json"
    plist = load(players_path, {})
    stale = not plist.get("fetched") or (date.today() - date.fromisoformat(plist["fetched"])).days > 6
    if stale or any("pff_position" not in p for p in plist.get("players", [])[:5]):
        try:
            rows = read_csv(f"{NFLVERSE}/players/players.csv")
            plist = {"fetched": date.today().isoformat(),
                     "players": [{k: p.get(k, "") for k in ("gsis_id", "espn_id", "display_name", "position", "rookie_season", "pfr_id",
                                                        "pff_position", "ngs_position", "weight")}
                                 for p in rows if p.get("gsis_id") and (p.get("last_season") or "0") >= str(FIRST_PAST_SEASON)]}
            players_path.write_text(json.dumps(plist, separators=(",", ":")))
        except Exception as exc:
            print(f"  players: {exc}", file=sys.stderr)
    ids = Ids(plist.get("players", []))
    # This season's rookies (the Players page's Rookies switch), by the ids player pages use: ESPN's, else nflverse's
    rookies = sorted({p.get("espn_id") or p["gsis_id"] for p in plist.get("players", []) if p.get("rookie_season") == str(year)})
    (DIR / "rookies.json").write_text(json.dumps({"season": year, "ids": rookies}, separators=(",", ":")))
    print(f"Saved {len(rookies)} rookies")
    meta = {(r[0], r[3]): (r[1], r[4], r[5]) for r in results}
    qbs, rbs, wrs = player_games(plays_by_game, ids, meta, teams_by_abbr)
    # Pro Football Reference ids -> ours, for its charting (coverage, missed tackles) and snap counts
    id_of_pfr = {p["pfr_id"]: (p.get("espn_id") or p["gsis_id"]) for p in plist.get("players", []) if p.get("pfr_id")}
    add_routes(wrs, plays_by_game, teams_by_abbr, year, gid_map, id_of_pfr)
    for name, d in (("qbs", qbs), ("rbs", rbs), ("wrs", wrs)):
        (DIR / f"{name}.json").write_text(json.dumps(d, separators=(",", ":")))
        print(f"Saved {len(d['rows'])} {name[:-1].upper()}-games for {len(d['players'])} players")
    import fb_def
    snap_pos = {}
    charting = fb_def.nfl_charting(year, read_csv, NFLVERSE, gid_map, id_of_pfr, snap_pos)
    fb_def.nfl_penalties(pbp, gid_map, ids, charting, num)
    dls = fb_def.nfl_rows(plays_by_game, ids, meta, teams_by_abbr, yard_success, flag, num, charting, snap_pos,
                          nfl_edge_of(plist.get("players", [])))
    (DIR / "dls.json").write_text(json.dumps(dls, separators=(",", ":")))
    print(f"Saved {len(dls['rows'])} defender-games for {len(dls['players'])} DL, edge rushers, linebackers and DBs")
    past = past_epa(ids, DIR / "pastepa.json", year)
    try:
        season_charting = fb_def.nfl_season_charting(read_csv, NFLVERSE, id_of_pfr)
    except Exception as exc:
        print(f"  season charting: {exc}", file=sys.stderr)
        season_charting = {}
    for kind in ("qb", "rb", "wr", "dl"):
        try:
            build_careers(kind, past, None, year, season_charting if kind == "dl" else None)
        except Exception as exc:
            print(f"  {kind} careers failed: {exc}", file=sys.stderr)
    # Pro Bowl and AP All-Pro selections for player-page accolades (Wikipedia; past seasons read once)
    try:
        import nfl_honors
        nfl_honors.build(DIR, year)
    except Exception as exc:
        print(f"  honors failed: {exc}", file=sys.stderr)

    tao = three_and_outs(pbp, gid_map, teams_by_abbr)
    ayd = available_yards(pbp, gid_map, teams_by_abbr)
    print(f"Three-and-outs: {sum(v[1] for v in tao.values())} of {sum(v[0] for v in tao.values())} drives")
    for r in results:
        gid, me, opp = r[0], r[3], r[4]
        sc = sit_cache.get(gid) or {}
        t3, rz = sc.get("third") or {}, sc.get("rz") or {}
        r.extend((t3.get(me) or [None, None]) + (rz.get(me) or [None, None]) + (t3.get(opp) or [None, None]) + (rz.get(opp) or [None, None]))
        r.extend(tao.get((gid, me), [None, None]) + tao.get((gid, opp), [None, None]))  # drives and three-and-outs: offense, defense
        r.extend(ayd.get((gid, me), [None, None]) + ayd.get((gid, opp), [None, None]))  # available yards: offense, defense
    (DIR / "situational.json").write_text(json.dumps(sit_cache, separators=(",", ":"), sort_keys=True))
    (DIR / "boxscores.json").write_text(json.dumps(box_cache, separators=(",", ":"), sort_keys=True))
    (DIR / "lines.json").write_text(json.dumps(line_cache, separators=(",", ":"), sort_keys=True))
    (DIR / "season.json").write_text(json.dumps({
        "season": year, "updated": now, "current": current, "poll": None, "ranks": {},
        "conferences": confs, "teams": dict(sorted(teams.items())), "weeks": out_weeks,
        "resultCols": RESULT_COLS + EPA_COLS + ADJ_COLS + PBP_COLS + ADJ_RATE_COLS + SIT_COLS + TAO_COLS + AY_COLS,
        "results": results,
    }, separators=(",", ":")))
    print(f"Saved data/nfl/season.json: {len(out_weeks)} weeks, {len(done)} completed games")


if __name__ == "__main__":
    main()
