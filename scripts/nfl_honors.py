"""NFL Pro Bowl and AP All-Pro selections from Wikipedia, for player-page accolades (ESPN's awards data has neither).

Each season's "{year} All-Pro Team" page and its Pro Bowl page ("{year+1} Pro Bowl Games", earlier "{year+1} Pro Bowl")
are read once through the Wikipedia API and kept in data/nfl/honors_seasons.json; the current season is tried again
each run until its pages exist. Players are matched to ESPN ids through the career files (name, then season and team
when two players share a name). Writes data/nfl/honors.json: {espnId: [[award, season], ...]}.
"""
import json
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request

API = "https://en.wikipedia.org/w/api.php"
FIRST = 2010
HEADERS = {"User-Agent": "sports-tracker/1.0 (personal sports stats site; github.com/rdingram2112/Sports-Tracker)"}
# A player and his team on these pages: '''[[Name]]''', [[2024 Dallas Cowboys season|Dallas]] (newer) or [[Dallas Cowboys|Dallas]] (older),
# then whatever follows on that line (footnotes like {{ref label|replacement}}, or All-Pro tags like "(AP, PFWA)")
ENTRY = re.compile(r"('{3,5})?\[\[([^\[\]|]+)(?:\|([^\[\]]+))?\]\]('{3,5})?\s*,\s*\[\[([^\[\]|]+?)(?:\|[^\[\]]*)?\]\]([^\n]*?)(?=<br|\n|$)")
NICKNAMES = ("Bills Dolphins Patriots Jets Ravens Bengals Browns Steelers Texans Colts Jaguars Titans Oilers Broncos Chiefs Raiders "
             "Chargers Cowboys Giants Eagles Commanders Redskins Washington Bears Lions Packers Vikings Falcons Panthers Saints "
             "Buccaneers Cardinals Rams 49ers Seahawks").split()


def wikitext(title):
    url = API + "?" + urllib.parse.urlencode({"action": "parse", "page": title, "prop": "wikitext", "format": "json",
                                              "formatversion": 2, "redirects": 1})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=40) as r:
                d = json.load(r)
            return d.get("parse", {}).get("wikitext")  # None: no such page (yet)
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 3:
                time.sleep(10 * (attempt + 1))
                continue
            raise


def key(name):
    n = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    n = re.sub(r"\(.*?\)", "", n)
    n = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b\.?", "", n)
    return re.sub(r"[^a-z]", "", n)


def entries(text):
    """(player name, team, bold, rest of the line) for each player listed with an NFL team."""
    out = []
    for m in ENTRY.finditer(text or ""):
        b1, title, shown, b2, team, rest = m.groups()
        team = re.sub(r"^\d{4} | season$", "", team.strip())
        if not any(n in team for n in NICKNAMES):
            continue
        out.append(((shown or re.sub(r"\s*\(.*?\)$", "", title)).strip(), team, bool(b1 and b2), rest))
    return out


def pro_bowlers(text):
    """Everyone selected: starters and reserves, plus alternates added to the roster (bold or marked as a replacement)."""
    picked = []
    for table in re.findall(r"\{\|.*?\n\|\}", text or "", flags=re.S):
        head = table.split("\n|-", 1)[0]
        if "Starter" not in head and "Reserve" not in head:
            continue
        alt_col = None
        cols = [c for c in re.split(r"\n!", head)[1:]]
        for i, c in enumerate(cols):
            if "Alternate" in c:
                alt_col = i
        for row in table.split("\n|-")[1:]:
            cells = re.split(r"\n\|(?![-}])", "\n" + row.strip("\n"))[1:]
            for i, cell in enumerate(cells):
                for name, team, bold, rest in entries(cell):
                    if i == alt_col and not (bold or "replacement" in rest.lower()):
                        continue
                    if [name, team] not in picked:
                        picked.append([name, team])
    # 2014-2016 "unconferenced" games list rosters with a template: {{NFLplayer|9| Drew Brees |([[New Orleans Saints]])}}
    for name, team in re.findall(r"\{\{NFLplayer\|[^|{}]*\|\s*([^|{}]+?)\s*\|\s*\(\s*\[\[([^\]|]+)", text or ""):
        if any(n in team for n in NICKNAMES) and [name.strip(), team.strip()] not in picked:
            picked.append([name.strip(), team.strip()])
    return picked


def all_pros(text):
    ap1, ap2 = [], []
    for name, team, _bold, rest in entries(text):
        tags = re.search(r"\(([^)]*)\)", rest)
        tags = [t.strip() for t in tags.group(1).split(",")] if tags else []
        if "AP" in tags and [name, team] not in ap1:
            ap1.append([name, team])
        elif "AP-2" in tags and [name, team] not in ap2:
            ap2.append([name, team])
    return ap1, ap2


def season_honors(year, fetch=None):
    """{"probowl": [[name, team]], "ap1": [...], "ap2": [...], "complete"} or None while the pages don't exist."""
    fetch = fetch or (lambda t: (time.sleep(3), wikitext(t))[1])
    ap = fetch(f"{year} All-Pro Team")
    pb = fetch(f"{year + 1} Pro Bowl Games") or fetch(f"{year + 1} Pro Bowl")
    if not ap and not pb:
        return None
    ap1, ap2 = all_pros(ap)
    return {"probowl": pro_bowlers(pb), "ap1": ap1, "ap2": ap2, "complete": bool(ap and pb)}


def build(DIR, current_year, fetch=None):
    cache_path = DIR / "honors_seasons.json"
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
    for year in range(FIRST, int(current_year) + 1):
        if cache.get(str(year), {}).get("complete"):
            continue
        try:
            h = season_honors(year, fetch)
        except Exception as exc:
            print(f"  honors {year}: {exc}", file=sys.stderr)
            continue
        if h:
            cache[str(year)] = h
            print(f"Honors {year}: {len(h['probowl'])} Pro Bowl, {len(h['ap1'])} AP 1st team, {len(h['ap2'])} AP 2nd team")
    cache_path.write_text(json.dumps(cache, separators=(",", ":"), sort_keys=True))

    # Players with pages, by name; their seasons and teams settle shared names
    people = {}
    for kind in ("qb", "rb", "wr", "dl"):
        path = DIR / f"{kind}careers.json"
        if not path.exists():
            continue
        for pid, p in json.loads(path.read_text()).items():
            people.setdefault(key(p.get("name")), {})[pid] = {s["season"]: s.get("teamSlug", "") for s in p.get("seasons", [])}
    out, missed = {}, 0
    labels = {"probowl": "Pro Bowl", "ap1": "AP First-Team All-Pro", "ap2": "AP Second-Team All-Pro"}
    for year, h in cache.items():
        for kind, label in labels.items():
            for name, team in h.get(kind, []):
                cands = people.get(key(name), {})
                if len(cands) > 1:  # same name: the one who played that season, for that team
                    tw = key(team)[:5]
                    cands = {pid: s for pid, s in cands.items() if year in s and (not tw or tw in key(s[year]))} or \
                            {pid: s for pid, s in cands.items() if year in s}
                if len(cands) != 1:
                    missed += not cands
                    continue
                pid = next(iter(cands))
                if [label, int(year)] not in out.setdefault(pid, []):
                    out[pid].append([label, int(year)])
    for v in out.values():
        v.sort(key=lambda x: (x[1], x[0]))
    (DIR / "honors.json").write_text(json.dumps(out, separators=(",", ":"), sort_keys=True))
    print(f"Saved Pro Bowl / All-Pro honors for {len(out)} players with pages")
