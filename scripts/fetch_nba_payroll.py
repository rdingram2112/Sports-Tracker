#!/usr/bin/env python3
"""NBA payrolls: every team's contracts, this season and the next five.

Money comes from Basketball-Reference's team contract pages (one per team: salaries by season, player and team
options, guaranteed money left, waived players' dead money and each contract's notes). ESPN's rosters add the
player ids the site links to, positions and team logos; players are matched by name within a team.

Writes data/nba/payroll.json:
  {season, years: ["2026-27", ...], updated, cap: {cap, tax, apron1, apron2, floor}, teams: {ESPN abbr: {...}}}
Each team: {id, name, short, logo, totals: [per year], players: [[espnId|null, name, pos, age, [salary per year|null],
  [option per year: "P" player, "T" team, other letters as Basketball-Reference marks them, or null],
  guaranteed, dead (1 = waived, dead money), notes]]}

The cap figures are the league's, announced each summer: add the new season to CAP then.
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

SITE = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
BBR = "https://www.basketball-reference.com/contracts/{}.html"
OUT = Path(__file__).resolve().parent.parent / "data" / "nba" / "payroll.json"
UA = "sports-tracker/1.0 (daily payroll table)"
PAUSE = 3.5  # Basketball-Reference asks for no more than 20 requests a minute

# season label -> the league's figures, in dollars
CAP = {
    "2025-26": {"cap": 154_647_000, "tax": 187_895_000, "apron1": 195_945_000, "apron2": 207_824_000, "floor": 139_182_000},
    "2026-27": {"cap": 164_961_000, "tax": 200_428_000, "apron1": 209_015_000, "apron2": 221_686_000, "floor": 148_465_000},
}
# ESPN abbreviation -> Basketball-Reference's
BBR_ABBR = {"BKN": "BRK", "CHA": "CHO", "GS": "GSW", "NO": "NOP", "NY": "NYK", "PHX": "PHO", "SA": "SAS", "UTAH": "UTA", "WSH": "WAS"}


def fetch(url, as_json=False, retries=3):
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = resp.read()
                return json.loads(body) if as_json else body.decode("utf-8", "replace")
        except Exception as exc:
            if attempt == retries - 1:
                raise
            print(f"  retry {url}: {exc}", file=sys.stderr)
            time.sleep(10 * (attempt + 1))


def norm(name):
    n = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    n = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b\.?", "", n)
    return re.sub(r"[^a-z]", "", n)


def text(cell):
    return html.unescape(re.sub(r"<[^>]+>", "", cell)).strip()


def money(s):
    s = re.sub(r"[^\d]", "", s or "")
    return int(s) if s else None


def parse_team(page):
    """Basketball-Reference team contracts page -> (year labels, players, totals, notes by name)."""
    i = page.index("<caption>Payroll Table")
    table = page[i:page.index("</table>", i)]
    labels = re.findall(r'data-stat="y\d"[^>]*>(\d{4}-\d\d)<', table)
    players, totals = [], None
    for tr_attrs, row in re.findall(r"<tr([^>]*)>(.*?)</tr>", table, re.S):
        name_m = re.search(r'data-stat="player"[^>]*>(.*?)</th>', row, re.S)
        if not name_m:
            continue
        name = text(name_m.group(1))
        sal, opt = [], []
        for k in range(1, len(labels) + 1):
            m = re.search(rf'<td class="([^"]*)" data-stat="y{k}"[^>]*>(.*?)</td>', row, re.S)
            sal.append(money(text(m.group(2))) if m else None)
            o = re.search(r"salary-(\w+)", m.group(1)) if m else None
            opt.append({"pl": "P", "tm": "T"}.get(o.group(1), o.group(1).upper()) if o else None)
        if name in ("Player", ""):  # a repeated header row
            continue
        if name == "Team Totals":
            totals = sal
            continue
        g = re.search(r'data-stat="remain_gtd"[^>]*>(.*?)</td>', row, re.S)
        bbr_id = re.search(r'csk="([^"]+)"', name_m.group(0))
        players.append({"name": name, "bbr": bbr_id.group(1) if bbr_id else None, "sal": sal, "opt": opt,
                        "gtd": money(text(g.group(1))) if g else None, "dead": "partial_table" in tr_attrs})
    notes = {}
    j = page.find("<caption>Payroll Notes")
    if j >= 0:
        nt = page[j:page.index("</table>", j)]
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", nt, re.S):
            cells = re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row, re.S)
            if len(cells) >= 2:
                parts = [text(p) for p in re.split(r"<br\s*/?>|</?p>|</?li>", cells[1]) if text(p)]
                notes[text(cells[0])] = parts or [text(cells[1])]
    return labels, players, totals, notes


def main():
    teams = fetch(f"{SITE}/teams?limit=40", as_json=True)["sports"][0]["leagues"][0]["teams"]
    out, labels = {}, None
    for t in teams:
        t = t["team"]
        abbr = t["abbreviation"]
        roster = fetch(f"{SITE}/teams/{t['id']}/roster", as_json=True) or {}
        espn = {norm(a.get("displayName")): a for a in roster.get("athletes", [])}
        try:
            labs, rows, totals, notes = parse_team(fetch(BBR.format(BBR_ABBR.get(abbr, abbr))))
        except Exception as exc:
            print(f"{abbr}: contracts page failed ({exc})", file=sys.stderr)
            time.sleep(PAUSE)
            continue
        labels = labels or labs
        players, seen = [], set()
        for p in rows:
            a = None if p["dead"] else espn.get(norm(p["name"]))
            if a:
                seen.add(a["id"])
            players.append([a["id"] if a else None, p["name"], (a.get("position") or {}).get("abbreviation", "") if a else "",
                            a.get("age") if a else None, p["sal"], p["opt"], p["gtd"], 1 if p["dead"] else 0, notes.get(p["name"], [])])
        # on ESPN's roster but not on the contracts page (signed in the last day or so): listed without money
        for a in roster.get("athletes", []):
            if a["id"] not in seen and not any(norm(x[1]) == norm(a.get("displayName")) for x in players):
                players.append([a["id"], a.get("displayName"), (a.get("position") or {}).get("abbreviation", ""), a.get("age"),
                                [None] * len(labs), [None] * len(labs), None, 0, []])
        logo = next((l["href"] for l in t.get("logos", []) if "default" in l.get("rel", [])), (t.get("logos") or [{}])[0].get("href", ""))
        out[abbr] = {"id": t["id"], "name": t.get("displayName"), "short": t.get("shortDisplayName") or t.get("name"),
                     "logo": logo, "totals": totals, "players": players}
        print(f"{abbr}: {len(players)} rows, ${(totals or [0])[0] / 1e6:.1f}M this season", flush=True)
        time.sleep(PAUSE)
    if len(out) < 25 or not labels:
        print(f"only {len(out)} teams: keeping the old file", file=sys.stderr)
        return
    cap = {lab: CAP[lab] for lab in labels if lab in CAP}
    OUT.write_text(json.dumps({
        "season": labels[0], "years": labels, "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "cap": cap, "cols": ["espnId", "name", "pos", "age", "salaries", "options", "guaranteed", "dead", "notes"], "teams": out,
    }, separators=(",", ":"), ensure_ascii=False))
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
