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
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
from datetime import datetime, timezone

SPREAD = 13.0
ESPN_CORE = "https://sports.core.api.espn.com/v2/sports/football/leagues/college-football"
ESPN_SITE = "https://site.api.espn.com/apis/site/v2/sports/football/college-football"
_names = {}


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "sports-tracker/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def _key(name):
    """Loose player-name key: "D.J. Jacobs" and "DJ Jacobs" match; suffixes dropped."""
    n = re.sub(r"[^a-z ]", "", unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower())
    return " ".join(w for w in n.split() if w not in ("jr", "sr", "ii", "iii", "iv", "v"))


def espn_class(year):
    """ESPN's recruits for a class: {name key: [{state, team, status}]}; team is ESPN's id or None."""
    out = {}
    try:
        first = _get(f"{ESPN_CORE}/recruiting/{year}/athletes?limit=1000")
        items = first.get("items", [])
        for page in range(2, (first.get("pageCount") or 1) + 1):
            items += _get(f"{ESPN_CORE}/recruiting/{year}/athletes?limit=1000&page={page}").get("items", [])
    except Exception as exc:
        print(f"  ESPN recruits {year}: {exc}", file=sys.stderr)
        return out
    for x in items:
        a = x.get("athlete") or {}
        team, status = None, ""
        for s in x.get("schools") or []:
            if (s.get("status") or {}).get("id"):  # Verbal, Signed, ... (0 is just a school on his list)
                m = re.search(r"/teams/(\d+)", (s.get("team") or {}).get("$ref", ""))
                if m:
                    team, status = m.group(1), s["status"].get("description", "")
                    break
        st = ((a.get("hometown") or {}).get("stateAbbreviation") or ((a.get("highSchool") or {}).get("address") or {}).get("stateAbbreviation") or "")
        out.setdefault(_key(a.get("displayName")), []).append({"state": st, "team": team, "status": status})
    print(f"  ESPN {year}: {len(items)} recruits")
    return out


def espn_match(espn, p):
    """The ESPN entry for a CollegeFootballData recruit: same name, and same home state when the name repeats."""
    c = espn.get(_key(p.get("name")))
    if not c:
        return None
    if len(c) > 1:
        c = [e for e in c if e["state"] == (p.get("stateProvince") or "")]
    return c[0] if len(c) == 1 else None


def espn_team_name(tid, teams):
    if tid in teams:
        return teams[tid]["name"]
    if tid not in _names:
        try:
            t = _get(f"{ESPN_SITE}/teams/{tid}").get("team", {})
            _names[tid] = t.get("location") or t.get("displayName") or tid
        except Exception:
            _names[tid] = tid
    return _names[tid]  # how quickly later commits count less (fitted to 247's 2026 team points)


def class_points(ratings):
    return sum((r * 100 - 70) * math.exp(-(i / SPREAD) ** 2) for i, r in enumerate(sorted(ratings, reverse=True)))


def build(season_year, key, teams, out_path, cfbd_get, norm_name):
    # Flips and decommitments CollegeFootballData hasn't picked up yet (data/cfb/recruit_overrides.json)
    ov_path = out_path.parent / "recruit_overrides.json"
    overrides = json.loads(ov_path.read_text()) if ov_path.exists() else {}
    if not key:
        print("No CFBD_API_KEY set; keeping the saved recruiting data.")
        return
    moves_path = out_path.parent / "recruit_moves.json"
    moves = json.loads(moves_path.read_text()) if moves_path.exists() else {}
    moves.setdefault("_since", datetime.now(timezone.utc).date().isoformat())  # when tracking moves began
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
        # Commitments from ESPN (updated within a day of a flip); 247's grades stay from CollegeFootballData
        espn = espn_class(year)
        matched = 0
        for p in players:
            e = espn_match(espn, p)
            p["_status"] = ""
            if e is None:
                p["_tid"] = team_id(p.get("committedTo"))
                continue
            matched += 1
            p["_tid"], p["_status"] = e["team"], e["status"]
            p["committedTo"] = espn_team_name(e["team"], teams) if e["team"] else None
        for p in players:  # hand corrections (data/cfb/recruit_overrides.json) win over both sources
            o = (overrides.get(str(year)) or {}).get(p.get("name"))
            if o and "committedTo" in o and p.get("committedTo") != o["committedTo"]:
                print(f"  override: {p['name']} {p.get('committedTo') or 'uncommitted'} -> {o['committedTo'] or 'uncommitted'}")
                p["committedTo"] = o["committedTo"] or None
                p["_tid"] = team_id(p["committedTo"])
        # When each commitment changed, as first seen by this update (ESPN doesn't publish dates)
        hist = moves.setdefault(str(year), {})
        today = datetime.now(timezone.utc).date().isoformat()
        for p in players:
            pid, cur = str(p.get("id")), p.get("_tid") or (p.get("committedTo") or "")
            h = hist.get(pid)
            if h is None:
                hist[pid] = {"team": cur, "since": None, "prev": None}
            elif h["team"] != cur:
                hist[pid] = {"team": cur, "since": today, "prev": h["team"] or ""}
                print(f"  move: {p['name']} {h['team'] or 'uncommitted'} -> {cur or 'uncommitted'}")
        rows, commits = [], {}
        for p in players:
            school = p.get("committedTo") or ""
            if school:
                commits.setdefault(p.get("_tid") or school, []).append(p)
            h = hist[str(p.get("id"))]
            prev = h["prev"]
            rows.append([p.get("ranking"), p.get("name", ""), p.get("position", ""), p.get("stars") or 0, round(p["rating"], 4),
                         p.get("height"), p.get("weight"), p.get("school", ""), p.get("city", ""), p.get("stateProvince", ""),
                         school, p.get("_tid"), p["_status"], h["since"],
                         (espn_team_name(prev, teams) if prev and prev.isdigit() else prev) if h["since"] else None,
                         prev if h["since"] and prev and prev.isdigit() else None])
        off = {}
        for t in official:
            if t.get("points"):
                off[team_id(t["team"]) or t["team"]] = t
        tl = []
        for k, list_ in commits.items():
            stars = [p.get("stars") or 0 for p in list_]
            ratings = [p["rating"] for p in list_]
            pts = off[k]["points"] if k in off else class_points(ratings)
            tl.append({"team": list_[0]["committedTo"], "id": list_[0].get("_tid"), "points": round(pts, 2), "commits": len(list_),
                       "five": stars.count(5), "four": stars.count(4), "three": stars.count(3),
                       "avg": round(sum(ratings) / len(ratings), 4), "top": list_[0].get("name", ""), "_k": k})
        tl.sort(key=lambda t: -t["points"])
        for i, t in enumerate(tl):
            t["rank"] = off[t["_k"]]["rank"] if t["_k"] in off else i + 1
            del t["_k"]
        cycles.append({"year": year, "official": bool(off), "espn": matched, "teams": tl, "players": rows})
        print(f"Recruiting {year}: {len(rows)} recruits ({matched} with ESPN commitments), {len(tl)} schools with commits "
              f"({'247 official' if off else 'points worked out here'})")
    moves_path.write_text(json.dumps(moves, separators=(",", ":"), sort_keys=True))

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
           "playerCols": ["rank", "name", "pos", "stars", "rating", "ht", "wt", "hs", "city", "st", "school", "id", "status", "since", "prevName", "prevId"],
           "portalCols": ["name", "pos", "stars", "rating", "from", "fromId", "to", "toId", "date", "elig"],
           "cycles": cycles, "portal": portal, "movesSince": moves.get("_since")}
    out_path.write_text(json.dumps(out, separators=(",", ":")))
    print(f"Saved recruiting ({portal['year'] or 'no'} portal: {len(portal['rows'])} transfers); "
          f"{len(missing)} school names without an ESPN match")
