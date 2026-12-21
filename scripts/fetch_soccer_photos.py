"""Which soccer players ESPN has a photo of. The rest show their shirt number or initials.

Reads data/epl/players.json and writes data/epl/photos.json: {espn: [player ids with a photo]}

Run: python3 scripts/fetch_soccer_photos.py
"""
import json
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "data"
FOLDERS = ["epl"]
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
    todo = [p for p in players if p not in espn]
    with ThreadPoolExecutor(8) as pool:
        espn |= {p for p, has in zip(todo, pool.map(espn_has, todo)) if has}
    path.write_text(json.dumps({"espn": sorted(espn & set(players))}, separators=(",", ":")))
    print(f"{folder}: {len(players)} players, {len(espn & set(players))} photos from ESPN")


if __name__ == "__main__":
    for f in FOLDERS:
        update(f)
