#!/usr/bin/env python3
"""MLB farm systems from MLB Pipeline: each organization's Top 30 prospects and the overall Top 100.

The prospect pages on mlb.com carry their data in the page (a GraphQL cache in <span data-init-state="...">):
each ranked player's position, ETA, current affiliate and level, bats/throws, height/weight, age, how he was
acquired (draft pick or international signing), school, and MLB Pipeline's scouting reports, whose first lines
hold the 20-80 scouting grades.

Writes data/mlb/prospects.json:
  {updated, season, top100: {mlbamId: rank}, teams: {abbr: [prospect, ...]}}
  prospect: {rank, id, name, pos, eta, age, lvl, aff, b, t, ht, wt, how, school, grades: [[tool, grade], ...], ovr}
and data/mlb/prospect_bios.json: {mlbamId: "latest scouting report, plain paragraphs separated by \\n\\n"}
"""
import html
import json
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data" / "mlb"
OUT, BIOS = DATA / "prospects.json", DATA / "prospect_bios.json"
UA = "sports-tracker/1.0 (daily prospect lists)"
URL = "https://www.mlb.com/milb/prospects/{}"
PAUSE = 2.0

# site abbreviation -> MLB Pipeline list slugs to try
TEAMS = {
    "BAL": ["orioles"], "BOS": ["redsox"], "NYY": ["yankees"], "TB": ["rays"], "TOR": ["bluejays"],
    "CHW": ["whitesox"], "CLE": ["guardians"], "DET": ["tigers"], "KC": ["royals"], "MIN": ["twins"],
    "ATH": ["athletics"], "HOU": ["astros"], "LAA": ["angels"], "SEA": ["mariners"], "TEX": ["rangers"],
    "ATL": ["braves"], "MIA": ["marlins"], "NYM": ["mets"], "PHI": ["phillies"], "WSH": ["nationals"],
    "CHC": ["cubs"], "CIN": ["reds"], "MIL": ["brewers"], "PIT": ["pirates"], "STL": ["cardinals"],
    "ARI": ["dbacks"], "COL": ["rockies"], "LAD": ["dodgers"], "SD": ["padres"], "SF": ["giants"],
}
LEVELS = {"1": "MLB", "11": "AAA", "12": "AA", "13": "A+", "14": "A", "16": "Rk", "17": "Win"}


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


def ranking(slug):
    """(season, ranked entries, normalized cache) for one list page."""
    page = fetch(URL.format(slug))
    m = re.search(r'<span data-init-state="([^"]*)"', page)
    state = json.loads(html.unescape(m.group(1)))["payload"]
    root = state["ROOT_QUERY"]
    key = next(k for k in root if k.startswith("getPlayerRankingsFromSelection("))
    season = int(re.search(r'sel-pr-(\d{4})-', key).group(1))
    return season, root[key] or [], state


def text(h):
    h = re.sub(r"<br\s*/?>", "\n", h or "")
    paras = [html.unescape(re.sub(r"<[^>]+>", "", p)).replace("\xa0", " ").strip() for p in re.split(r"</p>\s*", h)]
    return [p for p in paras if p]


def grades(bios):
    for b in reversed(bios):
        for p in text(b.get("contentText")):
            if p.lower().startswith("scouting grades:"):
                g = re.findall(r"([A-Za-z][A-Za-z ]*?):\s*(\d{2})", p.split(":", 1)[1])
                if g:
                    return [[k.strip(), int(v)] for k, v in g]
    return []


def report(bios):
    """the newest report, without the grades line and video links"""
    for b in reversed(bios):
        paras = [p for p in text(b.get("contentText")) if not p.lower().startswith(("scouting grades:", "video scouting report"))]
        if paras:
            return "\n\n".join(paras)
    return ""


def prospect(entry, state):
    pe = entry["playerEntity"]
    ref = (pe.get("player") or {}).get("__ref")
    per = state.get(ref, {}) if ref else {}
    team = state.get((per.get("activeRoster") or {}).get("__ref"), {})
    sport = state.get((team.get("sport") or {}).get("__ref"), {})
    lvl = LEVELS.get(str(sport.get("id"))) or sport.get("abbreviation", "")
    if (per.get("activeRosterMLB") or {}).get("__ref"):
        lvl = "MLB"
    drafts = per.get("drafts") or []
    how = ""
    if drafts:
        d = drafts[-1]
        how = f"{d.get('year')} draft, round {d.get('pickRound')}" + (f" (#{d['pickNumber']})" if d.get("pickNumber") else "")
    elif pe.get("signed"):
        how = "Signed " + re.sub(r"\s*-+\s*", " · ", pe["signed"]).strip()
    edu = per.get("education") or {}
    school = ((edu.get("colleges") or edu.get("highschools") or [{}])[-1] or {}).get("name") or pe.get("prospectSchoolCommitted") or ""
    g = grades(pe.get("prospectBio") or [])
    ovr = next((v for k, v in g if k.lower() == "overall"), None)
    p = {
        "rank": entry.get("rank"), "id": per.get("id"),
        "name": f"{per.get('useName', '')} {per.get('useLastName', '')}".strip() or per.get("boxscoreName"),
        "pos": pe.get("position") or (per.get("primaryPosition") or {}).get("abbreviation", ""),
        "eta": pe.get("eta"), "age": per.get("currentAge"), "lvl": lvl, "aff": team.get("name", ""),
        "b": per.get("batSideCode", ""), "t": per.get("pitchHandCode", ""), "ht": per.get("height", ""), "wt": per.get("weight"),
        "how": how, "school": school, "grades": [x for x in g if x[0].lower() != "overall"], "ovr": ovr,
    }
    return {k: v for k, v in p.items() if v not in ("", None, [])}, report(pe.get("prospectBio") or [])


def main():
    teams, bios, season = {}, {}, None
    for abbr, slugs in TEAMS.items():
        got = None
        for slug in slugs:
            try:
                got = ranking(slug)
                if got[1]:
                    break
            except Exception as exc:
                print(f"{abbr}: {slug} failed ({exc})", file=sys.stderr)
            time.sleep(PAUSE)
        if not got or not got[1]:
            continue
        yr, entries, state = got
        season = max(season or 0, yr)
        rows = []
        for e in entries:
            p, bio = prospect(e, state)
            rows.append(p)
            if bio and p.get("id"):
                bios[str(p["id"])] = bio
        teams[abbr] = sorted(rows, key=lambda p: p.get("rank") or 99)
        print(f"{abbr}: {len(rows)} prospects ({yr})", flush=True)
        time.sleep(PAUSE)
    top100 = {}
    try:
        _, entries, state = ranking("top100")
        for e in entries:
            p, bio = prospect(e, state)
            if p.get("id"):
                top100[str(p["id"])] = p.get("rank")
                if bio:
                    bios.setdefault(str(p["id"]), bio)
        print(f"top 100: {len(top100)}")
    except Exception as exc:
        print(f"top 100 failed ({exc})", file=sys.stderr)
    if len(teams) < 25:
        print(f"only {len(teams)} teams: keeping the old files", file=sys.stderr)
        return
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    OUT.write_text(json.dumps({"updated": stamp, "season": season, "top100": top100, "teams": teams},
                              separators=(",", ":"), ensure_ascii=False))
    BIOS.write_text(json.dumps(bios, separators=(",", ":"), ensure_ascii=False))
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB) and {BIOS} ({BIOS.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
