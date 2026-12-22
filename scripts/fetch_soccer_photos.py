"""Which soccer players ESPN has a photo of. The rest show their shirt number or initials.

Reads data/<league>/players.json and writes data/<league>/photos.json: {espn: [player ids with a photo]}
Players without one are asked about once a week, a seventh of them each day.

Run: python3 scripts/fetch_soccer_photos.py
"""
import json
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from fetch_soccer import LEAGUES

ROOT = Path(__file__).resolve().parent.parent / "data"
UA = {"User-Agent": "sports-tracker/1.0"}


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


def update(folder):
    src, path = ROOT / folder / "players.json", ROOT / folder / "photos.json"
    if not src.exists():
        return
    players = json.loads(src.read_text())["players"]
    espn = set(json.loads(path.read_text()).get("espn", [])) if path.exists() else set()
    today = date.today().toordinal() % 7
    todo = [p for p in players if p not in espn and (not path.exists() or int(p) % 7 == today)]
    with ThreadPoolExecutor(8) as pool:
        espn |= {p for p, has in zip(todo, pool.map(espn_has, todo)) if has}
    path.write_text(json.dumps({"espn": sorted(espn & set(players))}, separators=(",", ":")))
    print(f"{folder}: {len(players)} players, {len(espn & set(players))} photos from ESPN")


if __name__ == "__main__":
    for f in LEAGUES:
        update(f)
