"""MLB data for the site's MLB views (data/mlb/).

Sources:
  - FanGraphs leaderboards (the JSON behind fangraphs.com/leaders): every hitter and pitcher's standard,
    value (wOBA, wRC+, WAR, BsR, Def), plate-discipline, batted-ball, Statcast (EV, barrels, bat speed) and
    pitch-model (Stuff+, Location+, Pitching+) numbers, for the season and for the last 30 and 14 days of
    games; team totals, with starters and relievers apart. FanGraphs' xMLBAMID links its players to MLB ids.
  - Baseball Savant leaderboards: sprint speed, outs above average and fielding runs prevented, arm strength,
    expected stats for pitchers (xwOBA, xBA, xSLG allowed), and every pitcher's arsenal (usage, velocity, spin,
    movement, run value, whiff %, put-away %, xwOBA by pitch).
  - MLB Stats API: the season's dates, every player's position, handedness and age, and each team's fielding
    by position (put-outs, assists, errors), summed into infield and outfield (season only:
    the API has no player fielding splits for date ranges).
  - ESPN: team ids, names, logos and records (the rest of the site's MLB pages read ESPN in the browser).

Writes:
  data/mlb/season.json    season, dates, the stat windows, teams (ESPN abbreviations) with league, division and record
  data/mlb/hitters.json   {cols, players: {mlbId: bio}, rows: {season|l30|l14: [...]}, savant: {mlbId: [...]}}
  data/mlb/pitchers.json  the same for pitchers
  data/mlb/teams.json     team batting, pitching, starters and relievers per window, and season fielding
  data/mlb/arsenal.json   per-pitch numbers for every pitcher (player pages)
  data/mlb/careers/N.json season-by-season FanGraphs lines (since 2015) for this season's players, split into
                          files by MLB id so a player page downloads one small file
  data/mlb/past/YYYY.json each past season's lines, downloaded once

If FanGraphs can't be reached the existing files are left as they are, so the site keeps the last good data.
"""
import csv
import io
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

DIR = Path(__file__).resolve().parent.parent / "data" / "mlb"
FG = "https://www.fangraphs.com/api/leaders/major-league/data"
SAVANT = "https://baseballsavant.mlb.com"
STATSAPI = "https://statsapi.mlb.com/api/v1"
ESPN = "https://site.api.espn.com/apis/site/v2/sports/baseball/mlb"
FIRST_PAST_SEASON = 1871  # the first major-league season (the National Association); Statcast columns start in 2015
CAREER_SHARDS = 100
UA = "sports-tracker"  # a browser-like agent is turned away by FanGraphs' bot check

# ESPN abbreviation -> (MLB team id, FanGraphs abbreviation, league, division)
TEAMS = {
    "BAL": (110, "BAL", "AL", "East"), "BOS": (111, "BOS", "AL", "East"), "NYY": (147, "NYY", "AL", "East"),
    "TB": (139, "TBR", "AL", "East"), "TOR": (141, "TOR", "AL", "East"),
    "CHW": (145, "CHW", "AL", "Central"), "CLE": (114, "CLE", "AL", "Central"), "DET": (116, "DET", "AL", "Central"),
    "KC": (118, "KCR", "AL", "Central"), "MIN": (142, "MIN", "AL", "Central"),
    "ATH": (133, "ATH", "AL", "West"), "HOU": (117, "HOU", "AL", "West"), "LAA": (108, "LAA", "AL", "West"),
    "SEA": (136, "SEA", "AL", "West"), "TEX": (140, "TEX", "AL", "West"),
    "ATL": (144, "ATL", "NL", "East"), "MIA": (146, "MIA", "NL", "East"), "NYM": (121, "NYM", "NL", "East"),
    "PHI": (143, "PHI", "NL", "East"), "WSH": (120, "WSN", "NL", "East"),
    "CHC": (112, "CHC", "NL", "Central"), "CIN": (113, "CIN", "NL", "Central"), "MIL": (158, "MIL", "NL", "Central"),
    "PIT": (134, "PIT", "NL", "Central"), "STL": (138, "STL", "NL", "Central"),
    "ARI": (109, "ARI", "NL", "West"), "COL": (115, "COL", "NL", "West"), "LAD": (119, "LAD", "NL", "West"),
    "SD": (135, "SDP", "NL", "West"), "SF": (137, "SFG", "NL", "West"),
}
FG_TO_ESPN = {fg: abbr for abbr, (_, fg, _, _) in TEAMS.items()}
MLB_TO_ESPN = {mlb: abbr for abbr, (mlb, _, _, _) in TEAMS.items()}
ESPN_ALIASES = {"CWS": "CHW", "WAS": "WSH", "OAK": "ATH", "AZ": "ARI"}

# Column specs: (our key, FanGraphs key, kind). kind: int, a number of decimals, "pct" (FanGraphs sends
# rates as fractions; we keep percentages to 1 decimal) or "ip" (innings as outs: 174.2 -> 524).
HIT_COLS = [
    ("g", "G", "int"), ("pa", "PA", "int"), ("ab", "AB", "int"), ("h", "H", "int"), ("d", "2B", "int"), ("t", "3B", "int"),
    ("hr", "HR", "int"), ("r", "R", "int"), ("rbi", "RBI", "int"), ("sb", "SB", "int"), ("cs", "CS", "int"),
    ("bb", "BB", "int"), ("so", "SO", "int"), ("hbp", "HBP", "int"), ("bbe", "Events", "int"), ("tg", "TG", "int"),
    ("avg", "AVG", 3), ("obp", "OBP", 3), ("slg", "SLG", 3), ("iso", "ISO", 3), ("babip", "BABIP", 3),
    ("woba", "wOBA", 3), ("xwoba", "xwOBA", 3), ("xba", "xAVG", 3), ("xslg", "xSLG", 3),
    ("wrcp", "wRC+", 0), ("war", "WAR", 1), ("off", "Offense", 1), ("def", "Defense", 1), ("bsr", "BaseRunning", 1),
    ("wpa", "WPA", 2),
    ("bbp", "BB%", "pct"), ("kp", "K%", "pct"), ("oswing", "O-Swing%", "pct"), ("zswing", "Z-Swing%", "pct"),
    ("swing", "Swing%", "pct"), ("ocon", "O-Contact%", "pct"), ("zcon", "Z-Contact%", "pct"), ("con", "Contact%", "pct"),
    ("swstr", "SwStr%", "pct"), ("csw", "C+SwStr%", "pct"),
    ("gb", "GB%", "pct"), ("ld", "LD%", "pct"), ("fb", "FB%", "pct"), ("pull", "Pull%", "pct"), ("hrfb", "HR/FB", "pct"),
    ("ev", "EV", 1), ("ev90", "EV90", 1), ("maxev", "maxEV", 1), ("la", "LA", 1), ("brl", "Barrel%", "pct"),
    ("hh", "HardHit%", "pct"), ("bat", "AvgBatSpeed", 1), ("squp", "SquaredUpSwing%", "pct"), ("blast", "BlastSwing%", "pct"),
]
PIT_COLS = [
    ("g", "G", "int"), ("gs", "GS", "int"), ("ip", "IP", "ip"), ("tbf", "TBF", "int"), ("w", "W", "int"), ("l", "L", "int"),
    ("sv", "SV", "int"), ("hld", "HLD", "int"), ("so", "SO", "int"), ("bb", "BB", "int"), ("hr", "HR", "int"),
    ("er", "ER", "int"), ("tg", "TG", "int"), ("bbe", "Events", "int"),
    ("era", "ERA", 2), ("fip", "FIP", 2), ("xfip", "xFIP", 2), ("siera", "SIERA", 2), ("xera", "xERA", 2), ("war", "WAR", 1),
    ("kp", "K%", "pct"), ("bbp", "BB%", "pct"), ("kbb", "K-BB%", "pct"), ("k9", "K/9", 1), ("bb9", "BB/9", 1),
    ("hr9", "HR/9", 2), ("whip", "WHIP", 2), ("babip", "BABIP", 3), ("lob", "LOB%", "pct"),
    ("gb", "GB%", "pct"), ("ld", "LD%", "pct"), ("fb", "FB%", "pct"), ("hrfb", "HR/FB", "pct"),
    ("ev", "EV", 1), ("brl", "Barrel%", "pct"), ("hh", "HardHit%", "pct"),
    ("oswing", "O-Swing%", "pct"), ("zcon", "Z-Contact%", "pct"), ("con", "Contact%", "pct"), ("swstr", "SwStr%", "pct"),
    ("csw", "C+SwStr%", "pct"), ("fstrike", "F-Strike%", "pct"), ("zone", "Zone%", "pct"),
    ("stuff", "sp_stuff", 0), ("loc", "sp_location", 0), ("pitchp", "sp_pitching", 0), ("fbv", "FBv", 1),
    ("wpa", "WPA", 2), ("gmli", "gmLI", 2),
]
TEAM_BAT_COLS = [c for c in HIT_COLS if c[0] in {
    "pa", "r", "hr", "sb", "avg", "obp", "slg", "iso", "babip", "woba", "xwoba", "wrcp", "war", "off", "def", "bsr",
    "bbp", "kp", "oswing", "con", "swstr", "ev", "brl", "hh", "bat", "gb", "pull"}]
TEAM_PIT_COLS = [c for c in PIT_COLS if c[0] in {
    "ip", "era", "fip", "xfip", "siera", "war", "kp", "bbp", "kbb", "hr9", "whip", "babip", "lob", "gb", "ev", "brl", "hh",
    "swstr", "csw", "oswing", "stuff", "loc", "pitchp", "fbv", "sv", "er"}]
CAREER_HIT = ["g", "pa", "hr", "r", "rbi", "sb", "avg", "obp", "slg", "ops", "iso", "bbp", "kp", "woba", "xwoba", "wrcp",
              "ev", "brl", "hh", "oswing", "zcon", "bsr", "def", "war"]
CAREER_PIT = ["g", "gs", "ip", "w", "l", "sv", "era", "fip", "xfip", "siera", "xera", "kp", "bbp", "kbb", "swstr", "csw",
              "gb", "brl", "hh", "stuff", "fbv", "war"]
# Statcast pitch codes, in the order Savant lists them, with display names
PITCHES = {"ff": "4-Seam Fastball", "si": "Sinker", "fc": "Cutter", "sl": "Slider", "st": "Sweeper", "sv": "Slurve",
           "ch": "Changeup", "fs": "Splitter", "cu": "Curveball", "kc": "Knuckle Curve", "kn": "Knuckleball",
           "fo": "Forkball", "sc": "Screwball", "cs": "Slow Curve"}
# Savant pitch code -> FanGraphs Stuff+ key suffix (sp_s_XX)
FG_STUFF_KEY = {"ff": "FF", "si": "SI", "fc": "FC", "sl": "SL", "st": "SL", "ch": "CH", "fs": "FS", "cu": "CU", "kc": "KC", "fo": "FO"}


def download(url, retries=4, accept="application/json"):
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
            with urllib.request.urlopen(req, timeout=90) as r:
                return r.read()
        except Exception as e:
            if i == retries - 1:
                raise
            print(f"  retry {url[:90]}… ({e})", file=sys.stderr)
            time.sleep(3 * (i + 1))


def get_json(url):
    return json.loads(download(url))


def get_csv(url):
    raw = download(url, accept="text/csv").decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(raw)))


def num(v):
    if v is None or v == "":
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None  # NaN -> None


def conv(v, kind):
    x = num(v)
    if x is None:
        return None
    if kind == "int":
        return int(round(x))
    if kind == "pct":
        return round(x * 100, 1)
    if kind == "ip":
        whole = int(x)
        return whole * 3 + int(round((x - whole) * 10))
    return round(x, kind) if kind else int(round(x))


def fg_rows(stats, season, start=None, end=None, team=None, retries_label=""):
    """Every row of a FanGraphs leaderboard (200 rows a page)."""
    out, page = [], 1
    while True:
        q = {"age": "", "pos": "all", "stats": stats, "lg": "all", "qual": "0", "season": season, "season1": season,
             "ind": "0", "pageitems": "200", "pagenum": str(page), "type": "8", "month": "0"}
        if start:
            q.update(month="1000", startdate=start, enddate=end)
        if team:
            q["team"] = team
        d = get_json(FG + "?" + urllib.parse.urlencode(q))
        rows = d.get("data") or []
        out += rows
        total = d.get("totalCount") or 0
        if not rows or len(out) >= total or team:
            return out
        page += 1
        time.sleep(1)


def fg_team_map(team_rows):
    """FanGraphs team id -> ESPN abbreviation, from a team leaderboard."""
    return {r.get("teamid"): FG_TO_ESPN.get(r.get("TeamNameAbb")) or r.get("TeamNameAbb") for r in team_rows}


def player_rows(rows, cols, fg_team, kind):
    """FanGraphs rows -> ({mlbId: bio bits}, [[mlbId, team, n teams, ...cols]])."""
    players, out = {}, []
    for r in rows:
        mid = r.get("xMLBAMID")
        if not mid:
            continue
        mid = int(mid)
        raw = str(r.get("TeamNameAbb") or "")
        abbr = FG_TO_ESPN.get(raw) or ("" if re.match(r"^\d+ Tms$", raw) else raw)  # a team long gone keeps FanGraphs' abbreviation
        tms = 1
        if not abbr:  # "2 Tms": FanGraphs gives the team he finished with
            abbr = fg_team.get(r.get("playerTeamId")) or ""
            tms = int(str(r.get("TeamNameAbb", "2")).split()[0] or 2) if str(r.get("TeamNameAbb", "")).split()[0].isdigit() else 2
        players[str(mid)] = {"name": r.get("PlayerName"), "fg": r.get("playerid"), "team": abbr,
                             "age": conv(r.get("Age"), "int"), "hand": r.get("Bats" if kind == "hit" else "Throws"),
                             "fgpos": r.get("position") if kind == "hit" else None}
        out.append([mid, abbr, tms] + [conv(r.get(fk), k) for _, fk, k in cols])
    return players, out


def team_rows(rows, cols):
    out = []
    for r in rows:
        abbr = FG_TO_ESPN.get(r.get("TeamNameAbb"))
        if abbr:
            out.append([abbr] + [conv(r.get(fk), k) for _, fk, k in cols])
    return sorted(out)


def season_dates(today):
    """The season shown: this year's once its regular season has started, otherwise last year's."""
    year = today.year
    for y in (year, year - 1):
        s = get_json(f"{STATSAPI}/seasons/{y}?sportId=1")["seasons"]
        if not s:
            continue
        s = s[0]
        start = date.fromisoformat(s["regularSeasonStartDate"])
        end = date.fromisoformat(s["regularSeasonEndDate"])
        if today > start:
            return y, start, end
    raise SystemExit("no MLB season found")


def last_game_day(season, start, end, today):
    """The last day with a finished regular-season game (yesterday during the season)."""
    hi = min(end, today - timedelta(days=1))
    sched = get_json(f"{STATSAPI}/schedule?sportId=1&gameType=R&startDate={(hi - timedelta(days=10)).isoformat()}&endDate={hi.isoformat()}")
    days = [d["date"] for d in sched.get("dates", []) if any(g.get("status", {}).get("abstractGameState") == "Final" for g in d.get("games", []))]
    return date.fromisoformat(max(days)) if days else hi


def statsapi_bios(season):
    out = {}
    for p in get_json(f"{STATSAPI}/sports/1/players?season={season}").get("people", []):
        pos = p.get("primaryPosition", {}).get("abbreviation", "")
        out[str(p["id"])] = {"pos": "TWP" if pos == "TWP" else pos, "bats": p.get("batSide", {}).get("code"),
                             "throws": p.get("pitchHand", {}).get("code"), "born": p.get("birthDate"),
                             "num": p.get("primaryNumber"), "team": MLB_TO_ESPN.get(p.get("currentTeam", {}).get("id"))}
    return out


def savant_hitters(season):
    """mlbId -> [sprint speed, home-to-first, OAA, fielding runs prevented, arm strength, primary fielding position]."""
    out = {}

    def row(pid):
        return out.setdefault(str(pid), [None] * 6)
    try:
        for r in get_csv(f"{SAVANT}/leaderboard/sprint_speed?min_season={season}&max_season={season}&position=&team=&min=0&csv=true"):
            x = row(r["player_id"]); x[0] = num(r.get("sprint_speed")); x[1] = num(r.get("hp_to_1b"))
    except Exception as e:
        print("  sprint speed failed:", e, file=sys.stderr)
    try:
        for r in get_csv(f"{SAVANT}/leaderboard/outs_above_average?type=Fielder&startYear={season}&endYear={season}&split=no&team=&range=year&min=0&pos=&roles=&viz=hide&csv=true"):
            x = row(r["player_id"]); x[2] = conv(r.get("outs_above_average"), "int"); x[3] = conv(r.get("fielding_runs_prevented"), "int"); x[5] = r.get("primary_pos_formatted")
    except Exception as e:
        print("  OAA failed:", e, file=sys.stderr)
    try:
        for r in get_csv(f"{SAVANT}/leaderboard/arm-strength?type=player&year={season}&minThrows=10&pos=&team=&csv=true"):
            x = row(r["player_id"]); x[4] = num(r.get("arm_overall"))
    except Exception as e:
        print("  arm strength failed:", e, file=sys.stderr)
    return out


def savant_pitchers(season):
    """mlbId -> [xwOBA, xBA, xSLG, wOBA allowed] and the arsenal: mlbId -> [[code, name, usage, velo, spin, HB, IVB,
    Stuff+, run value, RV/100, whiff %, put-away %, xwOBA, hard-hit %, pitches]]."""
    xstats = {}
    try:
        for r in get_csv(f"{SAVANT}/leaderboard/expected_statistics?type=pitcher&year={season}&position=&team=&min=1&csv=true"):
            xstats[str(r["player_id"])] = [num(r.get("est_woba")), num(r.get("est_ba")), num(r.get("est_slg")), num(r.get("woba"))]
    except Exception as e:
        print("  pitcher expected stats failed:", e, file=sys.stderr)
    by = {}
    for typ, key in (("n_", "usage"), ("avg_speed", "velo"), ("avg_spin", "spin"), ("avg_break_x", "hb"), ("avg_break_z_induced", "ivb")):
        try:
            for r in get_csv(f"{SAVANT}/leaderboard/pitch-arsenals?year={season}&min=1&type={typ}&hand=&csv=true"):
                for code in PITCHES:
                    col = f"n_{code}" if typ == "n_" else f"{code}_{typ}"
                    v = num(r.get(col))
                    if v is not None:
                        by.setdefault(str(r["pitcher"]), {}).setdefault(code, {})[key] = v
        except Exception as e:
            print(f"  arsenal {typ} failed:", e, file=sys.stderr)
    try:
        for r in get_csv(f"{SAVANT}/leaderboard/pitch-arsenal-stats?type=pitcher&pitchType=&year={season}&team=&min=1&csv=true"):
            code = (r.get("pitch_type") or "").lower()
            p = by.setdefault(str(r["player_id"]), {}).setdefault(code, {})
            p.update(rv=num(r.get("run_value")), rv100=num(r.get("run_value_per_100")), whiff=num(r.get("whiff_percent")),
                     putaway=num(r.get("put_away")), xwoba=num(r.get("est_woba")), hh=num(r.get("hard_hit_percent")),
                     n=conv(r.get("pitches"), "int"), usage2=num(r.get("pitch_usage")))
    except Exception as e:
        print("  arsenal stats failed:", e, file=sys.stderr)
    return xstats, by


def arsenal_rows(by, throws, fg_raw):
    """Combine Savant's arsenal tables (and FanGraphs' Stuff+ by pitch) into one list per pitcher, most used first.
    Horizontal break is turned to arm side positive (Savant's is from the catcher's view)."""
    out = {}
    for pid, pitches in by.items():
        hand = throws.get(pid)
        fg = fg_raw.get(pid, {})
        rows = []
        for code, p in pitches.items():
            usage = p.get("usage") if p.get("usage") is not None else p.get("usage2")
            if code not in PITCHES or not usage or usage < 0.5:  # a handful of misread pitches
                continue
            hb = p.get("hb")
            if hb is not None and hand == "R":
                hb = -hb
            stuff = fg.get(f"sp_s_{FG_STUFF_KEY.get(code, '')}") if code in FG_STUFF_KEY and code != "st" else None
            r1 = lambda v, d=1: None if v is None else round(v, d)
            rows.append([code, PITCHES[code], r1(usage), r1(p.get("velo")), None if p.get("spin") is None else int(p["spin"]),
                         r1(hb), r1(p.get("ivb")), None if stuff is None else int(round(stuff)),
                         None if p.get("rv") is None else int(p["rv"]), r1(p.get("rv100")), r1(p.get("whiff")),
                         r1(p.get("putaway")), r1(p.get("xwoba"), 3), r1(p.get("hh")), p.get("n")])
        if rows:
            out[pid] = sorted(rows, key=lambda r: -(r[2] or 0))
    return out


FLD_COLS = ["team", "po", "a", "e", "ifpo", "ifa", "ife", "ofpo", "ofa", "ofe"]
INFIELD, OUTFIELD = {"1B", "2B", "3B", "SS"}, {"LF", "CF", "RF"}


def statsapi_fielding(season):
    """Each team's season fielding: all positions, infield (1B, 2B, 3B, SS) and outfield. One call per team,
    because the league-wide player list puts a traded player's whole season under one team."""
    rows = []
    for abbr, (mlb, *_rest) in TEAMS.items():
        j = get_json(f"{STATSAPI}/stats?stats=season&season={season}&group=fielding&sportId=1&playerPool=ALL&limit=2000&teamId={mlb}")
        t = dict.fromkeys(FLD_COLS[1:], 0)
        for x in (j.get("stats") or [{}])[0].get("splits", []):
            st, pos = x.get("stat", {}), x.get("position", {}).get("abbreviation")
            po, a, e = st.get("putOuts", 0), st.get("assists", 0), st.get("errors", 0)
            t["po"] += po; t["a"] += a; t["e"] += e
            for pre, group in (("if", INFIELD), ("of", OUTFIELD)):
                if pos in group:
                    t[pre + "po"] += po; t[pre + "a"] += a; t[pre + "e"] += e
        rows.append([abbr] + [t[k] for k in FLD_COLS[1:]])
        time.sleep(0.2)
    return rows


def espn_teams():
    out = {}
    try:
        j = get_json(f"{ESPN}/teams")
        for t in j["sports"][0]["leagues"][0]["teams"]:
            t = t["team"]
            abbr = ESPN_ALIASES.get(t["abbreviation"], t["abbreviation"])
            out[abbr] = {"id": t["id"], "name": t.get("displayName"), "short": t.get("shortDisplayName") or t.get("name"),
                         "logo": (t.get("logos") or [{}])[0].get("href", "")}
    except Exception as e:
        print("  ESPN teams failed:", e, file=sys.stderr)
    return out


def espn_records():
    """abbr -> [wins, losses, runs scored, runs allowed] from ESPN's standings."""
    out = {}
    try:
        j = get_json("https://site.api.espn.com/apis/v2/sports/baseball/mlb/standings?level=1")

        def walk(n):
            for c in n.get("children", []) or []:
                walk(c)
            for e in (n.get("standings") or {}).get("entries", []):
                by = {s.get("type") or s.get("name"): s.get("value") for s in e.get("stats", [])}
                abbr = ESPN_ALIASES.get(e["team"]["abbreviation"], e["team"]["abbreviation"])
                out[abbr] = [conv(by.get("wins"), "int"), conv(by.get("losses"), "int"),
                             conv(by.get("pointsfor"), "int"), conv(by.get("pointsagainst"), "int")]
        walk(j)
    except Exception as e:
        print("  ESPN standings failed:", e, file=sys.stderr)
    return out


def write(name, obj):
    p = DIR / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False))
    print(f"  wrote {name} ({p.stat().st_size // 1024} KB)")


def past_season(year):
    """One past season's FanGraphs lines (career columns only), downloaded once."""
    path = DIR / "past" / f"{year}.json"
    if path.exists():
        return json.loads(path.read_text())
    print(f"past season {year}…")
    hcols = [c for c in HIT_COLS if c[0] in CAREER_HIT]
    pcols = [c for c in PIT_COLS if c[0] in CAREER_PIT]
    teams = fg_team_map(fg_rows("bat", year, team="0,ts"))
    hp, hr = player_rows(fg_rows("bat", year), hcols, teams, "hit")
    pp, pr = player_rows(fg_rows("pit", year), pcols, teams, "pit")
    d = {"season": year, "hit": {"cols": ["id", "team", "tms"] + [c[0] for c in hcols], "rows": hr},
         "pit": {"cols": ["id", "team", "tms"] + [c[0] for c in pcols], "rows": pr},
         "names": {k: v["name"] for k, v in {**hp, **pp}.items()}}
    write(f"past/{year}.json", d)
    return d


# Percentile cards for past seasons (player pages): the columns the card ranks, from 2015 (Statcast) on
PCTL_FIRST = 2015
PCTL_HIT = ["g", "pa", "tg", "woba", "xwoba", "xba", "xslg", "iso", "wrcp", "war", "def", "bsr", "bbp", "kp", "oswing", "con",
            "ev", "ev90", "brl", "hh", "bat", "squp"]
PCTL_PIT = ["g", "gs", "ip", "tg", "era", "fip", "siera", "xera", "war", "kp", "bbp", "kbb", "gb", "ev", "brl", "hh", "oswing",
            "con", "csw", "fstrike", "stuff", "loc", "pitchp", "fbv"]


def pctl_season(year):
    """A past season's lines for the percentile card (FanGraphs plus Savant's running, fielding and expected
    stats), in the same shape as hitters.json / pitchers.json's season rows. Past seasons don't change: read once."""
    path = DIR / "pctl" / f"{year}.json"
    if path.exists():
        return
    print(f"percentile season {year}…")
    hcols = [c for c in HIT_COLS if c[0] in PCTL_HIT]
    pcols = [c for c in PIT_COLS if c[0] in PCTL_PIT]
    teams = fg_team_map(fg_rows("bat", year, team="0,ts"))
    hp, hr = player_rows(fg_rows("bat", year), hcols, teams, "hit")
    pp, pr = player_rows(fg_rows("pit", year), pcols, teams, "pit")
    sav_hit = savant_hitters(year)
    xstats = {}
    try:
        for r in get_csv(f"{SAVANT}/leaderboard/expected_statistics?type=pitcher&year={year}&position=&team=&min=1&csv=true"):
            xstats[str(r["player_id"])] = [num(r.get("est_woba")), num(r.get("est_ba")), num(r.get("est_slg")), num(r.get("woba"))]
    except Exception as e:
        print("  pitcher expected stats failed:", e, file=sys.stderr)
    if len(hr) < 300 or len(pr) < 300:
        print(f"  {year}: only {len(hr)} hitters / {len(pr)} pitchers, not saving", file=sys.stderr)
        return
    write(f"pctl/{year}.json", {
        "season": year,
        "hit": {"cols": ["id", "team", "tms"] + [c[0] for c in hcols], "players": {k: {"name": v["name"]} for k, v in hp.items()},
                "rows": {"season": hr}, "savantCols": ["sprint", "hp1b", "oaa", "frp", "arm", "fpos"],
                "savant": {k: v for k, v in sav_hit.items() if k in hp}},
        "pit": {"cols": ["id", "team", "tms"] + [c[0] for c in pcols], "players": {k: {"name": v["name"]} for k, v in pp.items()},
                "rows": {"season": pr}, "savantCols": ["xwoba", "xba", "xslg", "woba"],
                "savant": {k: v for k, v in xstats.items() if k in pp}},
    })


# Career-table shading: which way each stat runs (True: higher is better). Stats left out stay unshaded.
CAREER_PCT = {
    "hit": {"avg": True, "obp": True, "slg": True, "ops": True, "iso": True, "bbp": True, "kp": False, "woba": True, "xwoba": True,
            "wrcp": True, "ev": True, "brl": True, "hh": True, "oswing": False, "zcon": True, "bsr": True, "def": True, "war": True},
    "pit": {"era": False, "fip": False, "xfip": False, "siera": False, "xera": False, "kp": True, "bbp": False, "kbb": True,
            "swstr": True, "csw": True, "gb": True, "brl": False, "hh": False, "stuff": True, "fbv": True, "war": True},
}


def team_games(hit_rows, hit_cols):
    """Games each team played, read off its players (someone nearly always plays every game). Schedules ran from a
    few dozen games (1870s, the Negro Leagues) to 154 and 162, with strikes and 2020 in between."""
    ix = {k: i for i, k in enumerate(hit_cols)}
    tg = {}
    for r in hit_rows:
        if (r[ix["tms"]] or 1) == 1 and r[ix["team"]]:
            tg[r[ix["team"]]] = max(tg.get(r[ix["team"]], 0), r[ix["g"]] or 0)
    vals = sorted(v for v in tg.values() if v)
    return tg, (vals[len(vals) // 2] if vals else 162)


def with_ops(rows, cols):
    """Hitting rows with OPS (OBP + SLG) added as a last column, for the career tables."""
    if "ops" in cols:
        return rows, cols
    o, s = cols.index("obp"), cols.index("slg")
    return [r + [round(r[o] + r[s], 3) if r[o] is not None and r[s] is not None else None] for r in rows], cols + ["ops"]


def season_percentiles(kind, rows, cols, tgs):
    """{player id: ([percentile or None per career column], qualified)} for one season, against that season's qualified
    players: hitters 3.1 PA per team game; starters 1 IP and relievers 1/3 IP per team game, each against their own
    role. Team games are his own team's (the season's median for a player who changed teams)."""
    by_team, median = tgs
    ix = {k: i for i, k in enumerate(cols)}
    role = lambda r: "all" if kind == "hit" else ("SP" if (r[ix["gs"]] or 0) > 0 and (r[ix["gs"]] or 0) * 2 >= (r[ix["g"]] or 0) else "RP")
    def qual(r):
        tg = by_team.get(r[ix["team"]], median) if (r[ix["tms"]] or 1) == 1 else median
        if kind == "hit":
            return (r[ix["pa"]] or 0) >= 3.1 * tg
        return (r[ix["ip"]] or 0) >= (tg * 3 if role(r) == "SP" else tg)  # ip is in outs
    pools = {}
    for r in rows:
        if qual(r):
            for k in CAREER_PCT[kind]:
                if k in ix and r[ix[k]] is not None:
                    pools.setdefault((role(r), k), []).append(r[ix[k]])
    out = {}
    want = (CAREER_HIT if kind == "hit" else CAREER_PIT)
    for r in rows:
        q, pct = qual(r), []
        for k in want:
            higher, v, vals = CAREER_PCT[kind].get(k), r[ix[k]] if k in ix else None, pools.get((role(r), k), [])
            if higher is None or v is None or len(vals) < 5:
                pct.append(None)
                continue
            below = sum(1 for o in vals if (o < v if higher else o > v) and abs(o - v) > 1e-9)
            eq = sum(1 for o in vals if abs(o - v) <= 1e-9) - (1 if q else 0)
            n = len(vals) - (1 if q else 0)
            pct.append(max(0, min(100, round((below + eq / 2) / max(1, n) * 100))))
        out[str(r[0])] = (pct, q)
    return out


def build_careers(season, cur_hit, cur_pit, hit_cols, pit_cols, names):
    """Season-by-season lines for every major-leaguer since 1871, sharded by MLB id, plus people.json (name, first
    and last season, last team, games) for search."""
    hc = ["id", "team", "tms"] + CAREER_HIT
    pc = ["id", "team", "tms"] + CAREER_PIT
    pick = lambda row, cols, want: [row[cols.index(k)] for k in want]
    careers, people = {}, {}
    def add(year, kind, rows, cols, want, pcts, nm):
        gi = cols.index("g")
        for r in rows:
            pid = str(r[0])
            pct, q = pcts[pid]
            c = careers.setdefault(pid, {"hit": [], "pit": [], "hitPct": [], "pitPct": []})
            c[kind].append([year] + pick(r, cols, want)[1:])
            c[kind + "Pct"].append([1 if q else 0] + pct)
            p = people.setdefault(pid, [nm.get(pid) or pid, year, year, "", 0, 0, 0])
            p[1], p[2] = min(p[1], year), max(p[2], year)
            if year >= p[2] and r[1]:
                p[3] = r[1]
            p[4 if kind == "hit" else 5] += r[gi] or 0
            if nm.get(pid):
                p[0] = nm[pid]
    for year in range(FIRST_PAST_SEASON, season):
        try:
            d = past_season(year)
        except Exception as e:
            print(f"  past season {year} failed: {e}", file=sys.stderr)
            continue
        tgs = team_games(d["hit"]["rows"], d["hit"]["cols"])
        for kind, want in (("hit", hc), ("pit", pc)):
            rows, cols = (d[kind]["rows"], d[kind]["cols"]) if kind == "pit" else with_ops(d[kind]["rows"], d[kind]["cols"])
            add(year, kind, rows, cols, want, season_percentiles(kind, rows, cols, tgs), d.get("names", {}))
    tgs = team_games(cur_hit, hit_cols)
    cur_hit, hit_cols = with_ops(cur_hit, hit_cols)
    for kind, rows, cols, want in (("hit", cur_hit, hit_cols, hc), ("pit", cur_pit, pit_cols, pc)):
        add(season, kind, rows, cols, want, season_percentiles(kind, rows, cols, tgs), names)
    shards = [{} for _ in range(CAREER_SHARDS)]
    for pid, c in careers.items():
        shards[int(pid) % CAREER_SHARDS][pid] = {k: v for k, v in c.items() if v}
    for i, s in enumerate(shards):
        write(f"careers/{i}.json", {"cols": {"hit": ["season"] + hc[1:], "pit": ["season"] + pc[1:]}, "players": s})
    # people: name, first season, last season, last team, games batting, games pitching, 1 if active
    cur = {str(r[0]) for r in cur_hit} | {str(r[0]) for r in cur_pit}
    for pid in cur:
        if pid in people:
            people[pid][6] = 1
    write("people.json", {"cols": ["name", "first", "last", "team", "gHit", "gPit", "active"], "players": people})


def main():
    today = datetime.now(timezone.utc).astimezone(timezone(timedelta(hours=-5))).date()
    season, start, end = season_dates(today)
    last = last_game_day(season, start, end, today)
    windows = {"season": [start.isoformat(), last.isoformat()],
               "l30": [(last - timedelta(days=29)).isoformat(), last.isoformat()],
               "l14": [(last - timedelta(days=13)).isoformat(), last.isoformat()]}
    print(f"MLB {season}: games through {last}")
    hit_cols = ["id", "team", "tms"] + [c[0] for c in HIT_COLS]
    pit_cols = ["id", "team", "tms"] + [c[0] for c in PIT_COLS]
    try:
        tb = fg_rows("bat", season, team="0,ts")
        fg_team = fg_team_map(tb)
        hit, pit, teams = {}, {}, {}
        hplayers, pplayers, raw_pit = {}, {}, {}
        for w, (a, b) in windows.items():
            print(f"FanGraphs {w}…")
            rng = (None, None) if w == "season" else (a, b)
            bat_rows = fg_rows("bat", season, *rng)
            pit_raw = fg_rows("pit", season, *rng)
            hp, hit[w] = player_rows(bat_rows, HIT_COLS, fg_team, "hit")
            pp, pit[w] = player_rows(pit_raw, PIT_COLS, fg_team, "pit")
            if w == "season":
                hplayers, pplayers = hp, pp
                raw_pit = {str(int(r["xMLBAMID"])): r for r in pit_raw if r.get("xMLBAMID")}
            else:
                for k, v in hp.items():
                    hplayers.setdefault(k, v)
                for k, v in pp.items():
                    pplayers.setdefault(k, v)
            teams[w] = {
                "bat": team_rows(tb if w == "season" else fg_rows("bat", season, *rng, team="0,ts"), TEAM_BAT_COLS),
                "pit": team_rows(fg_rows("pit", season, *rng, team="0,ts"), TEAM_PIT_COLS),
                "sp": team_rows(fg_rows("sta", season, *rng, team="0,ts"), TEAM_PIT_COLS),
                "rp": team_rows(fg_rows("rel", season, *rng, team="0,ts"), TEAM_PIT_COLS),
            }
            time.sleep(1)
    except Exception as e:
        print(f"FanGraphs failed ({e}); keeping the existing MLB files.", file=sys.stderr)
        sys.exit(0)

    print("MLB Stats API bios…")
    bios = statsapi_bios(season)
    for players in (hplayers, pplayers):
        for pid, p in players.items():
            b = bios.get(pid, {})
            p["pos"] = b.get("pos") or (p.pop("fgpos", None) or "").split("/")[0] or ("P" if players is pplayers else "")
            p.pop("fgpos", None)
            p["bats"], p["throws"], p["born"], p["num"] = b.get("bats"), b.get("throws"), b.get("born"), b.get("num")
            if b.get("team"):
                p["cur"] = b["team"]  # on the roster now (may differ after a trade)
    print("Savant…")
    sav_hit = savant_hitters(season)
    for pid, x in sav_hit.items():  # a fielder's Savant position when MLB lists him only as a DH or two-way player
        if pid in hplayers and x[5] and hplayers[pid].get("pos") in ("", "DH", "TWP"):
            hplayers[pid]["fpos"] = x[5]
    xstats, arsenal_by = savant_pitchers(season)
    throws = {pid: p.get("throws") for pid, p in pplayers.items()}
    arsenal = arsenal_rows(arsenal_by, throws, raw_pit)

    print("MLB Stats API fielding…")
    try:
        fld = statsapi_fielding(season)
    except Exception as e:
        print(f"  fielding failed ({e}); keeping the last fielding numbers", file=sys.stderr)
        old = json.loads((DIR / "teams.json").read_text()) if (DIR / "teams.json").exists() else {}
        fld = old.get("fldRows") if old.get("season") == season else None
    print("ESPN teams…")
    et, rec = espn_teams(), espn_records()
    team_info = {}
    for abbr, (mlb, fg, lg, div) in TEAMS.items():
        e = et.get(abbr, {})
        r = rec.get(abbr) or [None] * 4
        team_info[abbr] = {"id": e.get("id"), "mlb": mlb, "name": e.get("name") or abbr, "short": e.get("short") or abbr,
                           "logo": e.get("logo", ""), "lg": lg, "div": div, "w": r[0], "l": r[1], "rs": r[2], "ra": r[3]}

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    write("season.json", {"season": season, "updated": now, "start": start.isoformat(), "end": end.isoformat(),
                          "last": last.isoformat(), "over": last >= end or today > end, "windows": windows, "teams": team_info})
    write("hitters.json", {"season": season, "cols": hit_cols, "players": hplayers, "rows": hit,
                           "savantCols": ["sprint", "hp1b", "oaa", "frp", "arm", "fpos"],
                           "savant": {k: v for k, v in sav_hit.items() if k in hplayers}})
    write("pitchers.json", {"season": season, "cols": pit_cols, "players": pplayers, "rows": pit,
                            "savantCols": ["xwoba", "xba", "xslg", "woba"], "savant": {k: v for k, v in xstats.items() if k in pplayers}})
    write("teams.json", {"season": season, "bat": ["team"] + [c[0] for c in TEAM_BAT_COLS],
                         "pit": ["team"] + [c[0] for c in TEAM_PIT_COLS], "windows": teams,
                         "fld": FLD_COLS, "fldRows": fld or []})
    write("arsenal.json", {"season": season, "cols": ["code", "name", "usage", "velo", "spin", "hb", "ivb", "stuff", "rv",
                                                      "rv100", "whiff", "putaway", "xwoba", "hh", "n"], "players": arsenal})
    print("Careers…")
    names = {**{k: v["name"] for k, v in hplayers.items()}, **{k: v["name"] for k, v in pplayers.items()}}
    build_careers(season, hit["season"], pit["season"], hit_cols, pit_cols, names)
    for y in range(PCTL_FIRST, season):  # past seasons' percentile cards (each read once)
        try:
            pctl_season(y)
        except Exception as e:
            print(f"  percentile season {y} failed: {e}", file=sys.stderr)


if __name__ == "__main__":
    main()
