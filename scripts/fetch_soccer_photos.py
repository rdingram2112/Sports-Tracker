"""Photos of soccer players, from three places, best first. The rest show their shirt number or initials.

  espn  ESPN's own headshots, which few soccer players have. Asked about once a week, a seventh of the misses each day.
  pl    The Premier League's studio photos, from Fantasy Premier League's player list (one download). Matched on
        name and birth year to the Premier League players; codes with no photo (403 from the Premier League) are dropped.
  wiki  Freely licensed photos on Wikimedia Commons, found through Wikidata: by ESPN FC id where Wikidata records it,
        otherwise by exact name and birth year among footballers with a photo. They need a credit (photographer and
        licence), which the player page shows.

Reads data/<league>/players.json and writes data/<league>/photos.json:
  {espn: [player ids], pl: {player id: photo code}, wiki: {player id: ["a/ab/Commons_file.jpg", photographer, licence]}}
Credits are kept in data/soccer/commons.json, {file: [photographer, licence]}, so each file is asked about once; a photo
shows only once its credit is known, and each run asks for credits for up to five minutes.

Run: python3 scripts/fetch_soccer_photos.py
"""
import hashlib
import html
import json
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from fetch_soccer import LEAGUES

ROOT = Path(__file__).resolve().parent.parent / "data"
UA = {"User-Agent": "sports-tracker/1.0"}
WM_UA = {"User-Agent": "sports-tracker/1.0 (soccer player photos; python-urllib)"}  # Wikimedia throttles browser-like agents
COMMONS = ROOT / "soccer" / "commons.json"


def get_json(url, tries=6):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=WM_UA), timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429:  # too fast: wait as long as it asks
                time.sleep(min(int(e.headers.get("Retry-After") or 30), 180) + 2 * (i + 1))
                continue
            if e.code < 500:
                return None
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            pass
        time.sleep(5 * (i + 1))
    return None


def words(s):
    s = unicodedata.normalize("NFKD", s.replace("ø", "o").replace("Ø", "O").replace("ß", "ss").replace("ł", "l").replace("đ", "d"))
    return re.sub(r"[^a-z ]", "", s.encode("ascii", "ignore").decode().lower().replace("-", " ")).split()


def espn_has(pid):
    """True or False, or None if ESPN couldn't be asked."""
    req = urllib.request.Request(f"https://a.espncdn.com/i/headshots/soccer/players/full/{pid}.png", headers=UA, method="HEAD")
    try:
        with urllib.request.urlopen(req, timeout=20):
            return True
    except urllib.error.HTTPError as e:
        return False if e.code == 404 else None
    except Exception:
        return None


def pl_codes():
    """ESPN id -> Premier League photo code, for the Premier League's players. {} if FPL couldn't be read."""
    d = get_json("https://fantasy.premierleague.com/api/bootstrap-static/")
    src = ROOT / "epl" / "players.json"
    if not d or not src.exists():
        return {}
    fpl = [(set(words(e["first_name"] + " " + e["second_name"])), words(e["web_name"]), (e.get("birth_date") or "")[:4], e["code"])
           for e in d["elements"]]
    out = {}
    for pid, p in json.loads(src.read_text())["players"].items():
        n = words(p["name"])
        if not n:
            continue
        born = str(p.get("born") or "")
        found = {code for full, web, by, code in fpl
                 if (not born or not by or by == born)
                 and (all(w in full for w in n) or n == web or (n[-1] in full and n[0] in full))}
        if len(found) == 1:
            out[pid] = found.pop()
    with ThreadPoolExecutor(8) as pool:  # FPL lists a code for everyone, but some have no photo yet
        has = dict(zip(out, pool.map(pl_has, out.values())))
    return {pid: code for pid, code in out.items() if has[pid] is not False}


def pl_has(code):
    """True or False, or None if the Premier League couldn't be asked."""
    req = urllib.request.Request(f"https://resources.premierleague.com/premierleague25/photos/players/110x140/{code}.png", headers=UA, method="HEAD")
    try:
        with urllib.request.urlopen(req, timeout=20):
            return True
    except urllib.error.HTTPError as e:
        return False if e.code in (403, 404) else None
    except Exception:
        return None


def wiki_files(people, skip):
    """ESPN id -> Wikimedia Commons file name, from Wikidata: by ESPN FC id where Wikidata has one, otherwise by
    exact name and birth year among footballers with a photo (only when exactly one fits). None if Wikidata couldn't be read."""
    linked = sparql("SELECT ?id ?img WHERE { ?p wdt:P3681 ?id; wdt:P18 ?img }")
    named = sparql('SELECT ?p ?b ?img ?name WHERE { ?p wdt:P106 wd:Q937857; wdt:P18 ?img; wdt:P569 ?b . '
                   'FILTER(?b >= "%d-01-01"^^xsd:dateTime) ?p rdfs:label ?name FILTER(lang(?name)="en") }' % (date.today().year - 45))
    if linked is None or named is None:
        return None
    file = lambda url: urllib.parse.unquote(url.rsplit("/Special:FilePath/", 1)[-1])
    photo = lambda f: re.search(r"\.(jpe?g|png|webp)$", f, re.I)
    linked = [r for r in linked if photo(file(r["img"]["value"]))]
    named = [r for r in named if photo(file(r["img"]["value"]))]
    direct = {r["id"]["value"]: file(r["img"]["value"]) for r in linked}
    by = {}
    for r in named:
        by.setdefault((" ".join(words(r["name"]["value"])), r["b"]["value"][:4]), {})[r["p"]["value"]] = file(r["img"]["value"])
    out = {}
    for pid, (name, born) in people.items():
        if pid in skip:
            continue
        if pid in direct:
            out[pid] = direct[pid]
        elif born and len(c := by.get((" ".join(words(name)), str(born)), {})) == 1:
            out[pid] = next(iter(c.values()))
    return out


def commons_path(f):
    """Where Commons keeps a file, "a/ab/File_name.jpg", so the page can ask for a thumbnail straight from upload.wikimedia.org."""
    f = f.replace(" ", "_")
    h = hashlib.md5(f.encode()).hexdigest()
    return f"{h[0]}/{h[:2]}/{f}"


def sparql(q):
    url = "https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": q, "format": "json"})
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={**WM_UA, "Accept": "application/sparql-results+json"})
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.load(r)["results"]["bindings"]
        except Exception:
            time.sleep(20 * (i + 1))
    return None


def credits(files):
    """Commons file -> [photographer, licence], for the credit line. Kept in data/soccer/commons.json; new files asked once."""
    cache = json.loads(COMMONS.read_text()) if COMMONS.exists() else {}
    todo, start = sorted(set(files) - set(cache)), time.time()
    for i in range(0, len(todo), 50):
        if time.time() - start > 300:  # Commons slows down busy askers: the rest wait for the next run
            break
        q = urllib.parse.urlencode({"action": "query", "format": "json", "prop": "imageinfo", "iiprop": "extmetadata",
                                    "iiextmetadatafilter": "Artist|LicenseShortName", "titles": "|".join("File:" + f for f in todo[i:i + 50])})
        d = get_json("https://commons.wikimedia.org/w/api.php?" + q)
        if not d:
            continue
        back = {x["to"]: x["from"] for k in ("normalized",) for x in d["query"].get(k, [])}
        for page in d["query"]["pages"].values():
            meta = (page.get("imageinfo") or [{}])[0].get("extmetadata", {})
            artist = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html.unescape(meta.get("Artist", {}).get("value", "")))).strip()
            lic = meta.get("LicenseShortName", {}).get("value", "")
            title = back.get(page["title"], page["title"])[5:]
            if lic:
                cache[title] = [artist[:80], lic]
        time.sleep(2)
    COMMONS.write_text(json.dumps({f: cache[f] for f in sorted(cache) if f in files}, separators=(",", ":"), ensure_ascii=False))
    return cache


def espn_update(folder):
    src, path = ROOT / folder / "players.json", ROOT / folder / "photos.json"
    if not src.exists():
        return None
    players = json.loads(src.read_text())["players"]
    espn = set(json.loads(path.read_text()).get("espn", [])) if path.exists() else set()
    today = date.today().toordinal() % 7
    todo = [p for p in players if p not in espn and (not path.exists() or int(p) % 7 == today)]
    with ThreadPoolExecutor(8) as pool:
        espn |= {p for p, has in zip(todo, pool.map(espn_has, todo)) if has}
    return players, espn & set(players)


if __name__ == "__main__":
    found = {f: r for f in LEAGUES if (r := espn_update(f))}
    old = {f: json.loads((ROOT / f / "photos.json").read_text()) for f in found if (ROOT / f / "photos.json").exists()}
    pl = pl_codes() or {k: v for o in old.values() for k, v in o.get("pl", {}).items()}  # FPL down: keep what we had
    people = {pid: (p["name"], p.get("born")) for players, _ in found.values() for pid, p in players.items()}
    covered = set(pl).union(*(espn for _, espn in found.values()))
    wiki = wiki_files(people, covered)
    if wiki is None:  # Wikidata down: keep what we had
        wiki = {k: v[0].split("/")[-1].replace("_", " ") for o in old.values() for k, v in o.get("wiki", {}).items()}
    cred = credits(set(wiki.values()))
    for f, (players, espn) in found.items():
        mine = {p: pl[p] for p in players if p in pl and p not in espn}
        wk = {p: [commons_path(wiki[p]), *cred[wiki[p]]] for p in players if p in wiki and p not in espn and p not in mine and wiki[p] in cred}
        (ROOT / f / "photos.json").write_text(json.dumps({"espn": sorted(espn), "pl": mine, "wiki": wk}, separators=(",", ":"), sort_keys=True, ensure_ascii=False))
        print(f"{f}: {len(players)} players; photos from ESPN {len(espn)}, Premier League {len(mine)}, Wikimedia Commons {len(wk)}")
