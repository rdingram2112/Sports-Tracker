"""Players on loan, for every club in the soccer competitions, wherever the other club is.

Reads the squad lists in each club's English Wikipedia article (text under CC BY-SA; the page credits it), which mark
who is on loan from another club and who is out on loan at one. Writes data/soccer/loans.json:
  {updated, year, clubs: {ESPN id: [[player, other name or "", "from" | "at", club, ESPN club id or ""], ...]}}
other name: his article's title, when it differs from the name shown. The page matches players by name within a club.
A loan one club's article has and the other's lacks is added to both.

Wikipedia asks for slow reading (about four minutes in all), so the daily update runs this while a transfer window is
open or just shut, and on Mondays otherwise: see `due`.

Run: python3 scripts/fetch_soccer_loans.py          (add --due to stop unless today is one of those days)
"""
import re
import sys
from datetime import datetime, timezone

from fetch_soccer import LEAGUES, ROOT, read, write
from fetch_soccer_honours import articles, simple

OUT = ROOT / "soccer" / "loans.json"
LINK = r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]+))?\]\]"
LOAN = re.compile(r"\bloan(?:ed)?\s+(from|at|to|with)\s+(?:" + LINK + r"|([^\[\]{}|<()]+))", re.I)
AWAY = re.compile(r"\bother\s*=\s*(at|to)\s+(?:" + LINK + r"|([^\[\]{}|<()]+))", re.I)   # as listed under "Out on loan"


def due(today):
    """Every day from January 1 to February 10 and June 15 to September 15; otherwise Mondays."""
    day = (today.month, today.day)
    return today.weekday() == 0 or day <= (2, 10) or (6, 15) <= day <= (9, 15)


def players(text):
    """The inside of every squad-list template, whatever is nested in it."""
    text = re.sub(r"<!--.*?-->|<ref[^>/]*/>|<ref[^>]*>.*?</ref>|</?small>|\{\{\s*(?:flag\w*|fbaicon)\s*\|[^{}]*\}\}", "", text, flags=re.S)
    text = re.sub(r"\{\{\s*(?:nowrap|small|nobold)\s*\|([^{}]*)\}\}", r"\1", text)
    for m in re.finditer(r"\{\{\s*(?:fs|football squad|extended football squad) player2?\s*\|", text, re.I):
        depth, i = 1, m.end()
        while i < len(text) and depth:
            two = text[i:i + 2]
            depth += (two == "{{") - (two == "}}")
            i += 2 if two in ("{{", "}}") else 1
        yield text[m.end():i - 2]


def over(p):
    """Is its "until 30 June 2026" in the past?"""
    m = re.search(r"until\s+(\d{1,2}\s+\w+\s+\d{4})", p)
    try:
        return bool(m) and datetime.strptime(m[1], "%d %B %Y").date() < datetime.now(timezone.utc).date()
    except ValueError:
        return False


def loans(text, ids):
    """(players in the squad lists, [[player, other name, "from" | "at", club, club id], ...])"""
    n, out = 0, []
    for p in players(text):
        n += 1
        who, how = re.search(r"\bname\s*=\s*(?:" + LINK + r"|([^|\[{<(]+))", p), LOAN.search(p) or AWAY.search(p)
        if not (who and how) or over(p):
            continue
        name = (who[2] or who[1] or who[3]).replace("'''", "").strip()
        title = re.sub(r"\s*\(.*\)$", "", who[1] or "").strip()
        club = re.sub(r"\s+(until|till|with)\b.*$", "", (how[3] or how[2] or how[4]).replace("''", "")).strip(" .,;")
        tid = next((ids[k] for k in (simple(how[2] or ""), simple(club)) if k in ids), "")
        if re.sub(r"\s*\(.*\)$", "", name) and club:
            out.append([re.sub(r"\s*\(.*\)$", "", name), title if simple(title) != simple(name) else "", "from" if how[1].lower() == "from" else "at", club, tid])
    return n, out


def main():
    today = datetime.now(timezone.utc).date()
    if "--due" in sys.argv and not due(today):
        print("loans: read on Mondays outside the transfer windows")
        return
    seasons = [read(ROOT / k / "season.json") for k in LEAGUES]
    year = max(s.get("year", 0) for s in seasons)
    clubs = {i: t for s in seasons if s.get("year") == year for i, t in s["teams"].items()}
    honours = read(ROOT / "soccer" / "honours.json").get("clubs", {})   # has each club's article; new clubs join on a Monday
    title = {i: honours[i]["wiki"] for i in clubs if honours.get(i, {}).get("wiki")}
    ids = {simple(n): i for i, t in clubs.items() for n in (t["name"], t["short"])} | {simple(t): i for i, t in title.items()}
    old = read(OUT)
    old = old.get("clubs", {}) if old.get("year") == year else {}

    texts, out = articles(sorted(title.values())), {}
    for i, t in title.items():
        n, got = loans(texts.get(t, ""), ids)
        if n < 15:   # no squad list: a rewrite, or vandalism
            print(f"  {t}: {n} players listed, keeping the old list", file=sys.stderr)
            got = old.get(i, [])
        out[i] = got
    names = {i: t["short"] for i, t in clubs.items()}
    for i, l in [(i, list(l)) for i, l in out.items()]:
        for name, other, way, _, tid in l:
            keys = {simple(name), simple(other)} - {""}
            if tid in out and tid != i and not any(keys & {simple(x[0]), simple(x[1])} for x in out[tid]):
                out[tid].append([name, other, "at" if way == "from" else "from", names[i], i])
    for x in (x for l in out.values() for x in l if x[4]):
        x[3] = names[x[4]]   # the site's own name for the club
    write(OUT, {"updated": today.isoformat(), "year": year, "clubs": {i: sorted(l) for i, l in sorted(out.items(), key=lambda x: int(x[0]))}})
    flat = [x for l in out.values() for x in l]
    print(f"loans: {sum(x[2] == 'from' for x in flat)} in and {sum(x[2] == 'at' for x in flat)} out at {len(out)} clubs; no article for {[clubs[i]['name'] for i in clubs if i not in title]}")


if __name__ == "__main__":
    main()
