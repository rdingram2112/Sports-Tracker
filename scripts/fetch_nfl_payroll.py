#!/usr/bin/env python3
"""NFL salary caps from OverTheCap: every team's cap sheet for this league year and the next five.

OverTheCap's team pages list each season's cap charges: every player's cap number (with this season's base salary,
prorated bonus, guaranteed salary and the dead money / cap savings if he were cut before June 1), dead money,
practice squad and injured reserve charges, and the team's total cap liabilities and cap space. Its contracts page
adds positions and each deal's total value, average per year (APY) and guarantees; its cap space page the league's
base cap (this season, and its projections for the next two). ESPN's rosters add player ids so names link to
player pages, matched by name within a team.

Writes data/nfl/payroll.json:
  {season, years, updated, caps: {year: base cap}, teams: {ESPN abbr: {id, name, short, logo, liabilities: [per year],
   space: [per year], top51: [per year], players: [[otcId, espnId|null, page kind|null, name, pos, [cap number per year],
   base, prorated bonus, guaranteed salary, dead if cut, savings if cut, contract total, APY, total guaranteed,
   then per year: dead money and cap savings if cut before June 1, and the same for a post-June 1 cut]],
   dead: [[name, [cap per year]]], deadTotal: [per year], ps: [[name, cap]], ir: [[name, cap]]}}}
"""
import html
import json
import re
import sys
import time
import unicodedata
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "data" / "nfl"
OUT = ROOT / "payroll.json"
SITE = "https://site.api.espn.com/apis/site/v2/sports/football/nfl"
OTC = "https://overthecap.com"
UA = "sports-tracker/1.0 (daily payroll table)"
PAUSE = 3.0
NYEARS = 6
# player-page files: a player has a page if he's in one of these (key = the page kind in the address)
KINDS = {"qb": "qbs.json", "rb": "rbs.json", "wr": "wrs.json", "dl": "dls.json"}


def fetch(url, as_json=False, retries=3):
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=40) as resp:
                body = resp.read().decode("utf-8", "replace")
                return json.loads(body) if as_json else body
        except Exception as exc:
            if attempt == retries - 1:
                raise
            print(f"  retry {url}: {exc}", file=sys.stderr)
            time.sleep(8 * (attempt + 1))


def norm(name):
    n = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    n = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b\.?", "", n)
    return re.sub(r"[^a-z]", "", n)


def text(cell):
    return html.unescape(re.sub(r"<[^>]+>", "", cell)).strip()


def money(s):
    s = text(s or "")
    neg = s.startswith("(") or s.startswith("-")
    d = re.sub(r"[^\d]", "", s)
    return (-int(d) if neg else int(d)) if d else None


def first_div(cell, cls):
    m = re.search(rf'<div class="{cls}"[^>]*>(.*?)</div>', cell, re.S)
    return money(m.group(1)) if m else None


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def league():
    page = fetch(f"{OTC}/salary-cap-space")
    years = [int(y) for y in re.findall(r"<li[^>]*>\s*(?:<a[^>]*>)?\s*(20\d\d)\s*(?:</a>)?\s*</li>", page)]
    caps = [money(c) for c in re.findall(r"Base Salary Cap: (\$[\d,]+)", page)]
    if len(years) < len(caps):
        y0 = int(re.search(r"(20\d\d) salary cap space", page, re.I).group(1)) if re.search(r"(20\d\d) salary cap space", page, re.I) else None
        years = list(range(y0, y0 + len(caps))) if y0 else []
    return dict(zip(years, caps))


def contracts():
    page = fetch(f"{OTC}/contracts")
    out = {}
    for row in re.findall(r'<tr class="sortable"[^>]*>(.*?)</tr>', page, re.S):
        tds = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        m = re.search(r'/player/[^/]+/(\d+)/', row)
        if not m or len(tds) < 6:
            continue
        out.setdefault(m.group(1), {"pos": text(tds[1]), "total": money(tds[3]), "apy": money(tds[4]), "gtd": money(tds[5])})
    return out


def team_sheet(page, years):
    secs = [(int(m.group(1)), m.start()) for m in re.finditer(r'id="y(\d{4})"', page)]
    by_year = {}
    for k, (y, st) in enumerate(secs):
        if y not in years:
            continue
        sec = page[st:secs[k + 1][1] if k + 1 < len(secs) else len(page)]
        def lab(label):
            m = re.search(rf"{label}:\s*(?:<[^>]+>\s*)*(\(?\$[\d,]+\)?)", sec)
            return money(m.group(1)) if m else None
        players = []
        for t in re.findall(r'<table class="salary-cap-table contracted-players">(.*?)</table>', sec, re.S):
            for row in re.findall(r'<tr[^>]*>(<td class="player-information">.*?)</tr>', t, re.S):
                tds = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
                m = re.search(r'/player/[^/]+/(\d+)/', row)
                if len(tds) < 15 or not m:
                    continue
                players.append({"otc": m.group(1), "name": text(tds[0]), "base": money(tds[1]), "pro": (money(tds[2]) or 0) + (money(tds[3]) or 0),
                                "gtd": money(tds[9]), "cap": money(tds[11]), "dead": first_div(tds[13], "cut"), "save": first_div(tds[14], "cut"),
                                "deadJ": first_div(tds[13], "june_1_cut"), "saveJ": first_div(tds[14], "june_1_cut")})
        other = {}
        for label, t in re.findall(r'<h5>(.*?)</h5>\s*<table class="salary-cap-table non-active">(.*?)</table>', sec, re.S):
            rows = []
            for row in re.findall(r"<tr[^>]*>(.*?)</tr>", t, re.S):
                tds = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
                if len(tds) < 2:
                    continue
                if text(tds[0]).upper() == "TOTAL":  # the table's own total (can include charges it doesn't list)
                    other[text(label) + " total"] = money(tds[-1])
                else:
                    rows.append([text(tds[0]), money(tds[-1])])
            other[text(label)] = rows
        by_year[y] = {"liab": lab("Total Cap Liabilities"), "top51": lab("Top 51"), "space": lab("Team Cap Space"), "players": players, "other": other}
    return by_year


def main():
    caps = league()
    season = min(caps) if caps else datetime.now().year
    years = list(range(season, season + NYEARS))
    deals = contracts()
    kinds = {}
    for k, f in KINDS.items():
        try:
            for pid in json.loads((ROOT / f).read_text())["players"]:
                kinds.setdefault(pid, k)
        except Exception:
            pass
    teams = fetch(f"{SITE}/teams?limit=40", as_json=True)["sports"][0]["leagues"][0]["teams"]
    out = {}
    for t in teams:
        t = t["team"]
        abbr = t["abbreviation"]
        try:
            sheet = team_sheet(fetch(f"{OTC}/salary-cap/{slug(t['displayName'])}"), years)
        except Exception as exc:
            print(f"{abbr}: cap page failed ({exc})", file=sys.stderr)
            time.sleep(PAUSE)
            continue
        if season not in sheet:
            print(f"{abbr}: no {season} sheet", file=sys.stderr)
            continue
        try:
            roster = fetch(f"{SITE}/teams/{t['id']}/roster", as_json=True)
            espn = {norm(a.get("fullName") or a.get("displayName")): a["id"] for g in roster.get("athletes", []) for a in g.get("items", [])}
        except Exception:
            espn = {}
        # every player with a cap number in any of the years, this season's details first
        rows, order = {}, []
        for y in years:
            for p in sheet.get(y, {}).get("players", []):
                if p["otc"] not in rows:
                    eid = espn.get(norm(p["name"]))
                    d = deals.get(p["otc"], {})
                    first = y == season
                    rows[p["otc"]] = [p["otc"], eid, kinds.get(eid) if eid else None, p["name"], d.get("pos", ""), [None] * NYEARS,
                                      p["base"] if first else None, p["pro"] if first else None, p["gtd"] if first else None,
                                      p["dead"] if first else None, p["save"] if first else None, d.get("total"), d.get("apy"), d.get("gtd"),
                                      [None] * NYEARS, [None] * NYEARS, [None] * NYEARS, [None] * NYEARS]
                    order.append(p["otc"])
                r, i = rows[p["otc"]], years.index(y)
                r[5][i] = p["cap"]
                r[14][i], r[15][i], r[16][i], r[17][i] = p["dead"], p["save"], p["deadJ"], p["saveJ"]
        dead = {}
        for y in years:
            for name, cap in sheet.get(y, {}).get("other", {}).get("Dead Money", []):
                v = dead.setdefault(name, [None] * NYEARS)  # a player can have two charges (e.g. split by a June 1 release)
                v[years.index(y)] = (v[years.index(y)] or 0) + (cap or 0)
        cur = sheet[season]["other"]
        logo = next((l["href"] for l in t.get("logos", []) if "default" in l.get("rel", [])), (t.get("logos") or [{}])[0].get("href", ""))
        out[abbr] = {"id": t["id"], "name": t.get("displayName"), "short": t.get("shortDisplayName") or t.get("name"), "logo": logo,
                     "liabilities": [sheet.get(y, {}).get("liab") for y in years], "space": [sheet.get(y, {}).get("space") for y in years],
                     "top51": [sheet.get(y, {}).get("top51") for y in years],
                     "deadTotal": [sheet.get(y, {}).get("other", {}).get("Dead Money total") for y in years],
                     "players": [rows[k] for k in order], "dead": [[n, v] for n, v in dead.items()],
                     "ps": cur.get("Practice Squad", []), "ir": cur.get("Injured Reserve", [])}
        print(f"{abbr}: {len(order)} players, liabilities ${(sheet[season]['liab'] or 0) / 1e6:.1f}M, space ${(sheet[season]['space'] or 0) / 1e6:.1f}M", flush=True)
        time.sleep(PAUSE)
    if len(out) < 28:
        print(f"only {len(out)} teams: keeping the old file", file=sys.stderr)
        return
    OUT.write_text(json.dumps({
        "season": season, "years": years, "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "caps": caps,
        "cols": ["otcId", "espnId", "pageKind", "name", "pos", "capNumbers", "base", "proratedBonus", "guaranteedSalary", "deadIfCut", "savingsIfCut", "contractTotal", "apy", "contractGuaranteed",
                 "deadIfCutByYear", "savingsIfCutByYear", "deadIfCutAfterJune1ByYear", "savingsIfCutAfterJune1ByYear"],
        "teams": out,
    }, separators=(",", ":"), ensure_ascii=False))
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
