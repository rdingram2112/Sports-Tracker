"""Team colors for the 8-bit theme, from ESPN's team lists.

Writes data/team_colors.json: {"nba": {"bos": ["007a33", "ffffff"], ...}, "nfl": {...}, "mlb": {...}, "ncaa": {"2010": [...], ...}, "soccer": {"359": [...], ...}}
Each team is keyed by the name of its ESPN logo file (".../teamlogos/nfl/500/dal.png" -> nfl/dal), which is
how the page tells which team a logo belongs to. College basketball and football share ESPN's ids, so they
share one "ncaa" table. Colors are [primary, alternate] without the "#".

Run: python3 scripts/fetch_team_colors.py
"""
import json
import pathlib
import re
import sys
import urllib.request

from fetch_soccer import LEAGUES

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "team_colors.json"
LISTS = [
    ("nba", "basketball/nba"),
    ("nfl", "football/nfl"),
    ("mlb", "baseball/mlb"),
    ("ncaa", "basketball/mens-college-basketball"),
    ("ncaa", "football/college-football"),
    *(("soccer", f"soccer/{code}") for code in LEAGUES.values()),
]
LOGO = re.compile(r"/teamlogos/(?:[a-z]+)/500(?:-dark)?/([A-Za-z0-9_-]+)\.png", re.I)
HEX = re.compile(r"^[0-9a-fA-F]{6}$")


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "sports-tracker/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def main():
    out = {}
    for league, path in LISTS:
        url = f"https://site.api.espn.com/apis/site/v2/sports/{path}/teams?limit=1000"
        try:
            data = get(url)
        except Exception as e:  # keep whatever the other lists gave
            print(f"{path}: {e}", file=sys.stderr)
            continue
        teams = [t["team"] for lg in data.get("sports", [{}])[0].get("leagues", []) for t in lg.get("teams", [])]
        table = out.setdefault(league, {})
        n = 0
        for t in teams:
            c, a = str(t.get("color") or ""), str(t.get("alternateColor") or "")
            if not HEX.match(c):
                continue
            keys = {str(t.get("id", ""))} if league in ("ncaa", "soccer") else set()
            for logo in t.get("logos", []):
                m = LOGO.search(logo.get("href", ""))
                if m:
                    keys.add(m.group(1).lower())
            if league not in ("ncaa", "soccer") and t.get("abbreviation"):
                keys.add(t["abbreviation"].lower())
            for k in keys - {""}:
                table.setdefault(k, [c.lower(), a.lower() if HEX.match(a) else ""])
            n += 1
        print(f"{path}: {n} teams")
    if not any(out.values()):
        sys.exit("no team colors downloaded; keeping the old file")
    if OUT.exists():  # keep teams the lists no longer return
        old = json.loads(OUT.read_text())
        for league, table in old.items():
            for k, v in table.items():
                out.setdefault(league, {}).setdefault(k, v)
    OUT.write_text(json.dumps(out, separators=(",", ":"), sort_keys=True))
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
