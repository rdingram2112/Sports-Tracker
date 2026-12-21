"""Player photos for the soccer match popup: ESPN's where it has one, otherwise an openly licensed one from Wikipedia.

Reads data/epl/players.json and writes data/epl/photos.json:
  {espn: [player ids with an ESPN photo], wiki: {id: {src, page, by, lic}}, tried: {id: date last looked for}}

A Wikipedia page counts only if its short description says footballer and gives the birth year ESPN has, so a
namesake's photo isn't used. Players without a match are tried again after RETRY_DAYS. If Wikipedia says to slow
down, the script waits as long as it asks. After a few times, or when its time is up, it saves what it has and leaves
the rest for the next run.

Run: python3 scripts/fetch_soccer_photos.py          (add "espn" to skip Wikipedia)
"""
import html
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "data"
FOLDERS = ["epl"]
API = "https://en.wikipedia.org/w/api.php"
UA = {"User-Agent": "sports-tracker/1.0"}
RETRY_DAYS = 30
PAUSE = 3          # seconds between Wikipedia requests
MAX_WAIT = 90      # longest wait Wikipedia can ask for before we give up for the day
MAX_SEARCHES = 80  # one request each, so spread a new season's over a few runs
LOOKUP_TIME = 330  # seconds of looking up in all, waits included; the workflow stops this script at 10 minutes, before it could save
CREDIT_TIME = 120  # and this much more for the photos' credits
deadline = 0.0     # set in update()


class Stop(Exception):
    """Wikipedia wants us to stop for now."""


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


def wiki(**params):
    url = API + "?" + urllib.parse.urlencode({"action": "query", "format": "json", "formatversion": 2, **params})
    for attempt in range(4):
        if time.monotonic() + PAUSE > deadline:
            raise Stop("Out of time for today")
        time.sleep(PAUSE)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                return json.load(r).get("query", {})
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503):
                raise Stop(f"Wikipedia answered {e.code}")
            after = e.headers.get("Retry-After", "")
            wait = int(after) + 1 if after.isdigit() else 20 * (attempt + 1)
            if attempt == 3 or wait > MAX_WAIT or time.monotonic() + wait > deadline:
                raise Stop("Wikipedia asked us to slow down")
            print(f"  Wikipedia is busy; waiting {wait}s", file=sys.stderr)
            time.sleep(wait)
        except Exception as e:  # network trouble
            if attempt == 3:
                raise Stop(str(e))


def plain(s):
    return re.sub(r"[^a-z ]", "", unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower().replace("-", " "))


def is_him(page, born):
    d = page.get("description") or ""
    year = re.search(r"\bborn\D*(\d{4})", d)
    return bool(born and year and int(year[1]) == born and re.search(r"footballer|soccer player", d, re.I))


PAGE = {"prop": "pageimages|description", "piprop": "thumbnail|name", "pithumbsize": 250, "pilicense": "free", "pilimit": 50}


def chunks(seq, n):
    seq = list(seq)
    return [seq[i:i + n] for i in range(0, len(seq), n)]


def find_pages(players, todo, found, done):
    """Fill found {id: page} and done (ids settled, photo or not). Raises Stop part-way if Wikipedia says so."""
    left = []
    for ids in chunks(todo, 50):  # first by exact name, 50 at a time
        q = wiki(titles="|".join(dict.fromkeys(players[p]["name"] for p in ids)), redirects=1, **PAGE)
        to = {x["from"]: x["to"] for x in q.get("normalized", []) + q.get("redirects", [])}
        pages = {p["title"]: p for p in q.get("pages", [])}
        for pid in ids:
            title = players[pid]["name"]
            for _ in range(3):
                title = to.get(title, title)
            page = pages.get(title, {})
            if not is_him(page, players[pid].get("born")):
                left.append(pid)
                continue
            done.add(pid)
            if page.get("thumbnail"):
                found[pid] = page
    for pid in left[:MAX_SEARCHES]:  # then search for the rest (shared names, different spellings)
        p = players[pid]
        if p.get("born"):
            q = wiki(generator="search", gsrsearch=f'{p["name"]} footballer born {p["born"]}', gsrlimit=5, **PAGE)
            last = plain(p["name"]).split()[-1:]
            for page in sorted(q.get("pages", []), key=lambda x: x.get("index", 99)):
                if is_him(page, p["born"]) and last and last[0] in plain(page["title"]).split():
                    if page.get("thumbnail"):
                        found[pid] = page
                    break
        done.add(pid)


def credits(files):
    """{file name: (author, license)}"""
    out = {}
    for names in chunks(files, 50):
        q = wiki(titles="|".join("File:" + n for n in names), prop="imageinfo", iiprop="extmetadata", iiextmetadatafilter="Artist|LicenseShortName")
        for p in q.get("pages", []):
            meta = (p.get("imageinfo") or [{}])[0].get("extmetadata", {})
            text = lambda k: " ".join(html.unescape(re.sub(r"<[^>]+>", " ", str(meta.get(k, {}).get("value", "")))).split())
            out[p["title"].split(":", 1)[-1].replace(" ", "_")] = (text("Artist")[:80], text("LicenseShortName"))
    return out


def update(folder, use_wiki):
    global deadline
    src, path = ROOT / folder / "players.json", ROOT / folder / "photos.json"
    if not src.exists():
        return
    players = json.loads(src.read_text())["players"]
    old = json.loads(path.read_text()) if path.exists() else {}
    photos, tried = dict(old.get("wiki", {})), dict(old.get("tried", {}))
    espn = set(old.get("espn", []))
    today, stale = date.today().isoformat(), (date.today() - timedelta(days=RETRY_DAYS)).isoformat()
    todo = [p for p in players if p not in espn and p not in photos and tried.get(p, "") <= stale]

    with ThreadPoolExecutor(8) as pool:
        espn |= {p for p, has in zip(todo, pool.map(espn_has, todo)) if has}
    todo = [p for p in todo if p not in espn]

    if use_wiki and todo:
        found, done = {}, set()
        deadline = time.monotonic() + LOOKUP_TIME
        try:
            find_pages(players, todo, found, done)
        except Stop as e:
            print(f"  {e}; the rest wait for the next run", file=sys.stderr)
        deadline = time.monotonic() + CREDIT_TIME
        try:
            by = credits({p["pageimage"] for p in found.values()}) if found else {}
        except Stop as e:  # no photo goes up without its credit
            print(f"  {e}; no credits, so these photos wait for the next run", file=sys.stderr)
            by = {}
        for pid, page in found.items():
            who, lic = by.get(page["pageimage"].replace(" ", "_"), ("", ""))
            if lic:
                photos[pid] = {"src": page["thumbnail"]["source"], "page": "https://en.wikipedia.org/wiki/File:" + urllib.parse.quote(page["pageimage"].replace(" ", "_")), "by": who, "lic": lic}
            else:
                done.discard(pid)
        for pid in done:
            tried[pid] = today
    path.write_text(json.dumps({"espn": sorted(espn & set(players)), "wiki": {p: v for p, v in sorted(photos.items()) if p in players},
                                "tried": {p: d for p, d in sorted(tried.items()) if p in players and p not in photos}}, separators=(",", ":"), ensure_ascii=False))
    print(f"{folder}: {len(players)} players, {len(espn & set(players))} photos from ESPN, {len(set(photos) & set(players))} from Wikipedia")


def main():
    for folder in FOLDERS:
        update(folder, "espn" not in sys.argv[1:])


if __name__ == "__main__":
    main()
