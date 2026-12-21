"""ESPN player ids for MLB players, so the site has a second source of headshots (data/mlb/photos.json).

The MLB pages use MLB's own headshots, by MLB id. MLB takes down the photos of everyone on a 40-man roster during
a lockout (and has none for some players), sending a generic graphic instead; the site then shows ESPN's photo.
ESPN numbers players its own way, so this matches the two lists on birth date and name.

Sources: ESPN's list of every MLB athlete; names and birth dates from MLB's Stats API.
Covers players seen in the last few seasons plus everyone in the depth chart, payroll and prospect files (run
those scripts first). If a source can't be reached the existing file is left as it is.

Writes data/mlb/photos.json  {"espn": {mlbId: espnId}}
"""
import json
import re
import sys
import unicodedata

from fetch_mlb import DIR, STATSAPI, get_json

ESPN_ATHLETES = "https://sports.core.api.espn.com/v3/sports/baseball/mlb/athletes"
RECENT_SEASONS = 4


def norm(name):
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z ]", "", s.replace("-", " "))
    return " ".join(w for w in s.split() if w not in ("jr", "sr", "ii", "iii", "iv"))


def load(name):
    try:
        return json.loads((DIR / name).read_text())
    except (OSError, ValueError):
        return {}


def wanted_ids():
    players = load("people.json").get("players", {})
    newest = max((p[2] for p in players.values()), default=0)
    ids = {int(k) for k, p in players.items() if p[2] > newest - RECENT_SEASONS}
    ids |= {int(k) for k in load("prospect_bios.json") if k.isdigit()}

    def walk(o):  # depth.json: {"id": mlbId, "name": ...}
        if isinstance(o, dict):
            if "name" in o and str(o.get("id") or "").isdigit():
                ids.add(int(o["id"]))
            o = list(o.values())
        if isinstance(o, list):
            for x in o:
                walk(x)
    walk(load("depth.json").get("teams", {}))
    for t in load("payroll.json").get("teams", {}).values():  # rows start [mlbId, name, ...]
        for p in t.get("players", []):
            if p and str(p[0] or "").isdigit():
                ids.add(int(p[0]))
    return sorted(ids)


def mlb_people(ids):
    out = []
    for i in range(0, len(ids), 200):
        q = ",".join(map(str, ids[i:i + 200]))
        out += get_json(f"{STATSAPI}/people?personIds={q}").get("people", [])
    return out


def espn_athletes():
    out, page = [], 1
    while True:
        d = get_json(f"{ESPN_ATHLETES}?limit=1000&page={page}")
        out += d.get("items", [])
        if page >= d.get("pageCount", 1):
            return out
        page += 1


def match(people, athletes):
    """{mlbId: espnId}. Same birth date and the same full or last name; otherwise the same full name, if only one
    player on each side has it and the birth dates don't contradict (one is missing, or they're a typo apart)."""
    by_born, by_name, mlb_names = {}, {}, {}
    for a in athletes:
        a["_names"] = {n for n in (norm(a.get("fullName")), norm(a.get("displayName"))) if n}
        a["_born"] = (a.get("dateOfBirth") or "")[:10]
        if a["_born"]:
            by_born.setdefault(a["_born"], []).append(a)
        for n in a["_names"]:
            by_name.setdefault(n, []).append(a)
    names = lambda p: {n for n in (norm(p.get("fullName")), norm(p.get("firstLastName")), norm(p.get("nameFirstLast"))) if n}
    for p in people:
        for n in names(p):
            mlb_names[n] = mlb_names.get(n, 0) + 1
    last = lambda n: n.split()[-1]

    def close(a, b):  # two of year, month and day agree
        return not a or not b or sum(x == y for x, y in zip(a.split("-"), b.split("-"))) >= 2
    out = {}
    for p in people:
        mine, born = names(p), p.get("birthDate") or ""
        same_day = by_born.get(born, []) if born else []
        hits = [a for a in same_day if a["_names"] & mine] or \
               [a for a in same_day if {last(n) for n in a["_names"]} & {last(n) for n in mine}]
        if not hits:
            hits = list({a["id"]: a for n in mine if mlb_names[n] == 1 for a in by_name.get(n, [])}.values())
            hits = hits if len(hits) == 1 and close(born, hits[0]["_born"]) else []
        if hits:  # ESPN has a few players twice: prefer the active, then the newer entry
            out[p["id"]] = int(max(hits, key=lambda a: (bool(a.get("active")), int(a["id"])))["id"])
    return out


def main():
    ids = wanted_ids()
    try:
        people, athletes = mlb_people(ids), espn_athletes()
    except Exception as e:
        print(f"MLB photos failed ({e}); keeping the existing file.", file=sys.stderr)
        return
    m = match(people, athletes)
    print(f"MLB photos: {len(m)} of {len(ids)} players matched to ESPN")
    if len(m) < len(ids) / 3:
        print("  too few matches, not saving", file=sys.stderr)
        return
    (DIR / "photos.json").write_text(json.dumps({"espn": {str(k): m[k] for k in sorted(m)}}, separators=(",", ":")))


if __name__ == "__main__":
    main()
