#!/usr/bin/env python3
"""MLB depth charts and projected lineups from FanGraphs' RosterResource depth chart pages (one per team).

Each team page carries its data in the page (Next.js __NEXT_DATA__): the projected batting order with platoon tags,
the bench, the five-man rotation, bullpen roles (closer, setup, middle, long relief), injured players and everyone
else on the 40-man roster, each with bats/throws, age, options, service time, how he was acquired and FanGraphs'
projections for the season. Only the major-league roster is kept here; farm systems come from MLB Pipeline
(scripts/fetch_mlb_prospects.py).

Writes data/mlb/depth.json:
  {updated, season, offseason, teams: {abbr: {asOf, lineup, bench, rotation, bullpen, injured, forty}}}
Each list holds players: {id (MLBAM), name, pos (spot on this chart), elig (all positions, when different), role, b, t, age, plat ("vsR"/"vsL"), note, inj, injDate, opt, st,
  acq, lvl (minor-league level, 40-man only), proj: {pt, war, ...}}
lineup role is the batting-order spot (1-9); rotation SP1-SP5; bullpen CL, SU8, SU7, MID, LR.
"""
import json
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data" / "mlb" / "depth.json"
UA = "sports-tracker/1.0 (daily depth charts)"
FG = "https://www.fangraphs.com/roster-resource/depth-charts/{}"
PAUSE = 2.0

# site abbreviation -> FanGraphs slug
TEAMS = {
    "BAL": "orioles", "BOS": "red-sox", "NYY": "yankees", "TB": "rays", "TOR": "blue-jays",
    "CHW": "white-sox", "CLE": "guardians", "DET": "tigers", "KC": "royals", "MIN": "twins",
    "ATH": "athletics", "HOU": "astros", "LAA": "angels", "SEA": "mariners", "TEX": "rangers",
    "ATL": "braves", "MIA": "marlins", "NYM": "mets", "PHI": "phillies", "WSH": "nationals",
    "CHC": "cubs", "CIN": "reds", "MIL": "brewers", "PIT": "pirates", "STL": "cardinals",
    "ARI": "diamondbacks", "COL": "rockies", "LAD": "dodgers", "SD": "padres", "SF": "giants",
}
BULLPEN_ORDER = {"CL": 0, "SU8": 1, "SU7": 2, "SU": 3, "MID": 4, "LR": 5}
# FanGraphs projection fields -> short keys
PROJ_BAT = {"proj_bat_AVG": "avg", "proj_bat_OBP": "obp", "proj_bat_SLG": "slg", "proj_bat_wRC+": "wrcp",
            "proj_bat_HR": "hr", "proj_bat_SB": "sb", "proj_bat_BB%": "bbp", "proj_bat_K%": "kp"}
PROJ_PIT = {"proj_pit_IP": "ip", "proj_pit_GS": "gs", "proj_pit_SV": "sv", "proj_pit_ERA": "era",
            "proj_pit_K/9": "k9", "proj_pit_BB/9": "bb9"}


def fetch(url, retries=3):
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=40) as resp:
                return resp.read().decode("utf-8", "replace")
        except Exception as exc:
            if attempt == retries - 1:
                raise
            print(f"  retry {url}: {exc}", file=sys.stderr)
            time.sleep(8 * (attempt + 1))


def num(v, nd=None):
    if v in (None, ""):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return round(f, nd) if nd is not None else int(round(f))


def player(x, pitcher):
    proj = {"pt": num(x.get("proj_PT")), "war": num(x.get("proj_WAR"), 1)}
    for k, short in (PROJ_PIT if pitcher else PROJ_BAT).items():
        nd = 3 if short in ("avg", "obp", "slg", "bbp", "kp") else 2 if short in ("era", "k9", "bb9") else None
        proj[short] = num(x.get(k), nd)
    proj = {k: v for k, v in proj.items() if v is not None}
    p = {
        "id": x.get("mlbamid") or None, "name": x.get("playerNameDisplay") or x.get("player"),
        "pos": x.get("position") or x.get("position1") or "", "role": x.get("role") or "",
        "elig": x.get("position1") if x.get("position1") and x.get("position1") != x.get("position") else "",
        "b": x.get("bats") or "", "t": x.get("throws") or "", "age": num(x.get("age"), 1),
        "plat": x.get("platoon") or "", "note": x.get("notes") or "",
        "inj": x.get("injurynotes") or "", "injDate": x.get("injurydate") or "",
        "opt": x.get("options") or "", "st": x.get("servicetime") or "", "acq": x.get("acquired") or "",
        "proj": proj,
    }
    return {k: v for k, v in p.items() if v not in ("", None, {})}


def team_data(slug):
    page = fetch(FG.format(slug))
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
    q = json.loads(m.group(1))["props"]["pageProps"]["dehydratedState"]["queries"]
    q = next(x for x in q if "depth-charts" in json.dumps(x.get("queryKey")))
    return q["state"]["data"]


def build(data):
    roster = data.get("dataRoster", [])
    lineup, bench, rotation, bullpen, injured, forty = [], [], [], [], [], []
    on_mlb = set()
    for x in roster:
        t = (x.get("type") or "").lower()
        is_p = x.get("position") in ("SP", "RP", "P") or t in ("mlb-sp", "mlb-bp")
        if t == "mlb-sl":
            lineup.append(player(x, False))
        elif t == "mlb-bn":
            bench.append(player(x, False))
        elif t == "mlb-sp":
            rotation.append(player(x, True))
        elif t == "mlb-bp":
            bullpen.append(player(x, True))
        elif t.startswith("mlb-") or "il" in t.split("-") or t in ("inj", "injured"):
            injured.append(player(x, is_p))
        else:
            continue
        on_mlb.add(x.get("mlbamid") or x.get("player"))
    # the rest of the 40-man roster: optioned to the minors, or waiting for a spot
    for x in roster:
        if x.get("roster40") == "Y" and (x.get("mlbamid") or x.get("player")) not in on_mlb:
            p = player(x, x.get("position") in ("SP", "RP", "P"))
            p["lvl"] = x.get("role") or x.get("mlevel") or ""
            forty.append(p)
            on_mlb.add(x.get("mlbamid") or x.get("player"))
    lineup.sort(key=lambda p: num(p.get("role")) or 99)
    rotation.sort(key=lambda p: p.get("role", ""))
    bullpen.sort(key=lambda p: BULLPEN_ORDER.get(p.get("role", ""), 9))
    pos_rank = {"C": 0, "1B": 1, "2B": 2, "3B": 3, "SS": 4, "LF": 5, "CF": 6, "RF": 7, "OF": 8, "DH": 9, "SP": 10, "RP": 11}
    forty.sort(key=lambda p: (pos_rank.get(p.get("pos", "").split("/")[0], 12), p.get("name", "")))
    return {"lineup": lineup, "bench": bench, "rotation": rotation, "bullpen": bullpen, "injured": injured, "forty": forty}


def main():
    out, season, offseason, kinds = {}, None, None, {}
    for abbr, slug in TEAMS.items():
        try:
            data = team_data(slug)
        except Exception as exc:
            print(f"{abbr}: depth chart page failed ({exc})", file=sys.stderr)
            time.sleep(PAUSE)
            continue
        for x in data.get("dataRoster", []):
            if (x.get("type") or "").startswith("mlb"):
                kinds[x["type"]] = kinds.get(x["type"], 0) + 1
            season = season or x.get("season")
        settings = (data.get("dataSettings") or {}).get("value") or {}
        if offseason is None:
            offseason = bool((settings.get("isOffseason") or {}).get("mlb"))
        team = build(data)
        load = data.get("dataLoadDate")
        team["asOf"] = datetime.fromtimestamp(int(load), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if str(load or "").isdigit() else None
        out[abbr] = team
        print(f"{abbr}: {len(team['lineup'])} in lineup, {len(team['bench'])} bench, {len(team['rotation'])} SP, "
              f"{len(team['bullpen'])} RP, {len(team['injured'])} injured, {len(team['forty'])} other 40-man", flush=True)
        time.sleep(PAUSE)
    print("roster groups seen:", kinds, file=sys.stderr)
    if len(out) < 25:
        print(f"only {len(out)} teams: keeping the old file", file=sys.stderr)
        return
    OUT.write_text(json.dumps({
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "season": season,
        "offseason": offseason, "teams": out,
    }, separators=(",", ":"), ensure_ascii=False))
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
