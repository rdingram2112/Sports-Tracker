"""College football recruiting: class rankings and top recruits for this cycle and next, plus the
transfer portal, from CollegeFootballData (whose recruiting data is the 247Sports Composite).

Writes data/cfb/recruiting.json:
  {"updated", "cycles": [{"year", "official", "teams": [...], "players": [...]}], "portal": {"year", "rows": [...]}}

Team rankings: CollegeFootballData publishes 247's official team points once a cycle closes. Until
then (and for next year's class) the points are worked out here from each school's commits with
247's formula: each commit's rating on a 100 scale, minus 70, weighted by a bell curve on where he
ranks in the class (the best commit counts fully, later ones less and less). Checked against 247's
2026 points, this lands within about 1.5 places in the top 50.
"""
import json
import math
import sys
import urllib.parse
from datetime import datetime, timezone

SPREAD = 13.0  # how quickly later commits count less (fitted to 247's 2026 team points)


def class_points(ratings):
    return sum((r * 100 - 70) * math.exp(-(i / SPREAD) ** 2) for i, r in enumerate(sorted(ratings, reverse=True)))


def build(season_year, key, teams, out_path, cfbd_get, norm_name):
    # Flips and decommitments CollegeFootballData hasn't picked up yet (data/cfb/recruit_overrides.json)
    ov_path = out_path.parent / "recruit_overrides.json"
    overrides = json.loads(ov_path.read_text()) if ov_path.exists() else {}
    if not key:
        print("No CFBD_API_KEY set; keeping the saved recruiting data.")
        return
    # CollegeFootballData school name -> ESPN team id (for logos and team pages)
    by_name = {}
    for tid, t in teams.items():
        for n in (t.get("name"), t.get("abbr")):
            if n:
                by_name.setdefault(norm_name(n), tid)
    alias = {"miami": "Miami", "olemiss": "Ole Miss", "usc": "USC", "ucf": "UCF", "smu": "SMU", "byu": "BYU", "tcu": "TCU",
             "lsu": "LSU", "uconn": "UConn", "utsa": "UTSA", "utep": "UTEP", "unlv": "UNLV", "uab": "UAB", "fiu": "FIU"}
    missing = set()

    def team_id(name):
        if not name:
            return None
        k = norm_name(name)
        tid = by_name.get(k) or by_name.get(norm_name(alias.get(k, ""))) or by_name.get(k.replace("state", "st"))
        if not tid:
            missing.add(name)
        return tid

    cycles = []
    for year in (season_year + 1, season_year + 2):  # this cycle (signing this winter) and next year's
        try:
            players = cfbd_get(f"/recruiting/players?year={year}&classification=HighSchool", key)
            official = cfbd_get(f"/recruiting/teams?year={year}", key)
        except Exception as exc:
            print(f"  recruiting {year}: {exc}", file=sys.stderr)
            continue
        players = sorted((p for p in players if p.get("rating")), key=lambda p: (p.get("ranking") or 99999, -p["rating"]))
        for p in players:
            o = (overrides.get(str(year)) or {}).get(p.get("name"))
            if o and "committedTo" in o and p.get("committedTo") != o["committedTo"]:
                print(f"  override: {p['name']} {p.get('committedTo') or 'uncommitted'} -> {o['committedTo'] or 'uncommitted'}")
                p["committedTo"] = o["committedTo"] or None
        rows, commits = [], {}
        for p in players:
            school = p.get("committedTo") or ""
            if school:
                commits.setdefault(school, []).append(p)
            rows.append([p.get("ranking"), p.get("name", ""), p.get("position", ""), p.get("stars") or 0, round(p["rating"], 4),
                         p.get("height"), p.get("weight"), p.get("school", ""), p.get("city", ""), p.get("stateProvince", ""),
                         school, team_id(school)])
        off = {t["team"]: t for t in official if t.get("points")}
        tl = []
        for school, list_ in commits.items():
            stars = [p.get("stars") or 0 for p in list_]
            ratings = [p["rating"] for p in list_]
            pts = off[school]["points"] if school in off else class_points(ratings)
            tl.append({"team": school, "id": team_id(school), "points": round(pts, 2), "commits": len(list_),
                       "five": stars.count(5), "four": stars.count(4), "three": stars.count(3),
                       "avg": round(sum(ratings) / len(ratings), 4), "top": list_[0].get("name", "")})
        tl.sort(key=lambda t: -t["points"])
        for i, t in enumerate(tl):
            t["rank"] = off[t["team"]]["rank"] if t["team"] in off else i + 1
        cycles.append({"year": year, "official": bool(off), "teams": tl, "players": rows})
        print(f"Recruiting {year}: {len(rows)} recruits, {len(tl)} schools with commits ({'247 official' if off else 'points worked out here'})")

    # Transfer portal: the coming season's if it has opened, else this season's
    portal = {"year": None, "rows": []}
    for year in (season_year + 1, season_year):
        try:
            rows = cfbd_get(f"/player/portal?year={year}", key)
        except Exception as exc:
            print(f"  portal {year}: {exc}", file=sys.stderr)
            continue
        if rows:
            portal = {"year": year, "rows": [[f"{r.get('firstName', '')} {r.get('lastName', '')}".strip(), r.get("position", ""),
                                              r.get("stars") or 0, r.get("rating"), r.get("origin", ""), team_id(r.get("origin")),
                                              r.get("destination") or "", team_id(r.get("destination")),
                                              (r.get("transferDate") or "")[:10], r.get("eligibility") or ""] for r in rows]}
            # only moves to or from a team on this site's schedule (keeps the file small)
            portal["rows"] = [r for r in portal["rows"] if r[5] or r[7]]
            break

    if not cycles:
        return
    out = {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
           "playerCols": ["rank", "name", "pos", "stars", "rating", "ht", "wt", "hs", "city", "st", "school", "id"],
           "portalCols": ["name", "pos", "stars", "rating", "from", "fromId", "to", "toId", "date", "elig"],
           "cycles": cycles, "portal": portal}
    out_path.write_text(json.dumps(out, separators=(",", ":")))
    print(f"Saved recruiting ({portal['year'] or 'no'} portal: {len(portal['rows'])} transfers); "
          f"{len(missing)} school names without an ESPN match")
