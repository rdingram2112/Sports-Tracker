"""The FIFA men's world ranking, official and live, for the International tab's Rankings page.

Writes data/intl/rankings.json:
  {updated, release: {date, prev, next, id}, teams: [{c, n, conf, r, pr, p, pp, lr, lp, espn, logo}]}
    c: FIFA country code, n: name, conf: confederation
    r / p: rank and points in the latest official release; pr / pp: the same in the release before it
    lr / lp: FIFA's live ranking (official points plus matches played since the release; equal to r / p between windows)
    espn: ESPN's team id (for rosters and fixtures), logo: ESPN's flag

FIFA's site doesn't let other sites read its ranking from the browser, so the page reads this file. FIFA's live ranking
moves only during international windows; the page adds matches in play itself.

Run: python3 scripts/fetch_fifa_ranking.py
"""
import json
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data" / "intl" / "rankings.json"
FIFA = "https://inside.fifa.com"
RANKINGS = FIFA + "/api/live-world-ranking/get-rankings?mode={mode}&gender=1&locale=en&count=300{extra}"
ESPN = "https://site.api.espn.com/apis/site/v2/sports/soccer/{}/teams?limit=500"
# ESPN lists national teams under its international competitions; between them these cover every FIFA member it has
ESPN_COMPS = ["fifa.friendly", "fifa.world", "uefa.nations", "uefa.euroq", "concacaf.nations.league", "caf.nations_qual",
              "afc.asian.cup", "fifa.worldq.afc", "fifa.worldq.caf", "fifa.worldq.concacaf", "fifa.worldq.uefa",
              "fifa.worldq.ofc", "fifa.worldq.conmebol"]


def get(url, retries=4, as_json=True):
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (sports-tracker)", "Accept": "application/json, text/html"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp) if as_json else resp.read().decode("utf-8", "replace")
        except Exception as exc:  # network hiccup: back off and retry
            if attempt == retries - 1:
                raise
            print(f"  retry {url}: {exc}", file=sys.stderr)
            time.sleep(2 * (attempt + 1))


def releases():
    """The official releases, newest first, as listed on FIFA's ranking page: [(schedule id, release date)], and the next date."""
    html = get(FIFA + "/fifa-world-ranking/men", as_json=False)
    out = [(m.group(1), m.group(2)[:10]) for m in re.finditer(r'\{"id":"([^"]+)","iso":"([^"]+)","dateText"', html)]
    nxt = re.search(r'"nextUpdateDate":"([^"]+)"', html)
    return out, nxt.group(1)[:10] if nxt else None


def norm(name):
    return re.sub(r"[^a-z]", "", name.lower().replace("&", "and").replace("st.", "saint").replace("ir iran", "iran"))


def espn_teams():
    by_code, by_name = {}, {}
    for comp in ESPN_COMPS:
        try:
            teams = get(ESPN.format(comp))["sports"][0]["leagues"][0]["teams"]
        except Exception as exc:
            print(f"  ESPN {comp}: {exc}", file=sys.stderr)
            continue
        for t in teams:
            t = t["team"]
            x = {"id": t["id"], "logo": (t.get("logos") or [{}])[0].get("href", "")}
            by_code.setdefault(t["abbreviation"], x)
            by_name.setdefault(norm(t["displayName"]), x)
    return by_code, by_name


def main():
    old = json.loads(OUT.read_text()) if OUT.exists() else {}
    try:
        dates, nxt = releases()
    except Exception as exc:
        print(f"FIFA's ranking page couldn't be read: {exc}", file=sys.stderr)
        dates, nxt = [], (old.get("release") or {}).get("next")
    live = get(RANKINGS.format(mode="live", extra=""))["rankings"]
    official = {}
    if dates:
        try:
            official = {r["countryCode"]: r for r in get(RANKINGS.format(mode="schedule", extra="&scheduleId=" + dates[0][0]))["rankings"]}
        except Exception as exc:
            print(f"Official release {dates[0][0]} couldn't be read, using the live ranking for it: {exc}", file=sys.stderr)
    if len(live) < 150:
        sys.exit(f"Only {len(live)} teams in FIFA's live ranking: keeping the old file")
    by_code, by_name = espn_teams()
    teams = []
    for x in live:
        o = official.get(x["countryCode"], x)
        e = by_code.get(x["countryCode"]) or by_name.get(norm(x["teamName"])) or {}
        teams.append({"c": x["countryCode"], "n": x["teamName"], "conf": x["confederationName"],
                      "r": o["rank"], "pr": o.get("previousRank") or o["rank"], "p": round(o["totalPoints"], 2), "pp": round(o.get("previousPoints") or o["totalPoints"], 2),
                      "lr": x["rank"], "lp": round(x["totalPoints"], 2), "espn": e.get("id", ""), "logo": e.get("logo", "")})
    teams.sort(key=lambda t: t["lr"])
    missing = [t["n"] for t in teams if not t["espn"]]
    if missing:
        print(f"No ESPN team for: {', '.join(missing)}")
    out = {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
           "release": {"id": dates[0][0] if dates else (old.get("release") or {}).get("id"), "date": dates[0][1] if dates else (old.get("release") or {}).get("date"),
                       "prev": dates[1][1] if len(dates) > 1 else (old.get("release") or {}).get("prev"), "next": nxt},
           "teams": teams}
    if old and {k: v for k, v in old.items() if k != "updated"} == {k: v for k, v in out.items() if k != "updated"}:
        print("FIFA ranking unchanged.")
        return
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False))
    print(f"FIFA ranking: {len(teams)} teams, release {out['release']['date']}, next {nxt}")


if __name__ == "__main__":
    main()
