#!/usr/bin/env python3
"""MLB payrolls from FanGraphs' RosterResource payroll pages (one per team), with positions from MLB's 40-man rosters.

Each team page carries its data in the page (Next.js __NEXT_DATA__): every contract with its year-by-year salary and
status (guaranteed, club/player/mutual option, opt-out, arbitration with FanGraphs' projection, pre-arbitration,
free agent), the competitive balance tax (CBT) hit, no-trade notes, plus team totals by season (estimated payroll
and CBT payroll, both including FanGraphs' estimates for pre-arb players, benefits and the like) and other payments
(cash owed to or from other teams, buyouts).

Writes data/mlb/payroll.json:
  {season, years, updated, cbt: {season, tiers: [base, +20M, +40M, +60M]}, types: {code: label}, teams: {abbr: {...}}}
Each team: {payroll: [est. payroll per year], cbt: [CBT payroll per year], guaranteed: [...], arb: [...], preArb: [...],
  other: [[description, season, amount]], players: [[mlbamId, name, pos, age, [salary per year|null],
  [status code per year|null], cbtHit, contract description, notes, service time, contract type,
  [[season, salary] for the deal's seasons before this one]]]}
Salaries for arbitration years are FanGraphs' projections (status "A~"); pre-arb years have no salary (status "R").

CBT thresholds are set by the CBA: update CBT when a new agreement sets them.
"""
import json
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data" / "mlb" / "payroll.json"
UA = "sports-tracker/1.0 (daily payroll table)"
FG = "https://www.fangraphs.com/roster-resource/payroll/{}"
ROSTER = "https://statsapi.mlb.com/api/v1/teams/{}/roster?rosterType=40Man"
PAUSE = 2.0
NYEARS = 6

# the last CBA's thresholds (2026); the 2027 numbers wait on a new agreement
CBT = {"season": 2026, "tiers": [244_000_000, 264_000_000, 284_000_000, 304_000_000]}
# site abbreviation -> (FanGraphs slug, MLB team id)
TEAMS = {
    "BAL": ("orioles", 110), "BOS": ("red-sox", 111), "NYY": ("yankees", 147), "TB": ("rays", 139), "TOR": ("blue-jays", 141),
    "CHW": ("white-sox", 145), "CLE": ("guardians", 114), "DET": ("tigers", 116), "KC": ("royals", 118), "MIN": ("twins", 142),
    "ATH": ("athletics", 133), "HOU": ("astros", 117), "LAA": ("angels", 108), "SEA": ("mariners", 136), "TEX": ("rangers", 140),
    "ATL": ("braves", 144), "MIA": ("marlins", 146), "NYM": ("mets", 121), "PHI": ("phillies", 143), "WSH": ("nationals", 120),
    "CHC": ("cubs", 112), "CIN": ("reds", 113), "MIL": ("brewers", 158), "PIT": ("pirates", 134), "STL": ("cardinals", 138),
    "ARI": ("diamondbacks", 109), "COL": ("rockies", 115), "LAD": ("dodgers", 119), "SD": ("padres", 135), "SF": ("giants", 137),
}
# FanGraphs' year status -> short code
TYPES = {"G": "Guaranteed", "C": "Club option", "P": "Player option", "M": "Mutual option", "V": "Vesting option",
         "O": "Player can opt out", "A": "Arbitration", "A~": "Arbitration (projected)", "R": "Pre-arbitration"}


def code(t):
    t = (t or "").upper()
    if t.startswith("FREE AGENT") or t.startswith("NOT 40"):
        return None
    if t.startswith("GUARANTEED") or t.startswith("POST OPT OUT"):
        return "G"
    if t.startswith("CLUB OPTION") or t == "VESTING/CLUB":
        return "C"
    if t.startswith("PLAYER OPTION"):
        return "P"
    if t.startswith("MUTUAL"):
        return "M"
    if t.startswith("VESTING"):
        return "V"
    if t.startswith("OPT OUT"):
        return "O"
    if t.startswith("ARB"):
        return "A"
    if t.startswith("PRE-ARB"):
        return "R"
    return None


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


def team_data(slug):
    page = fetch(FG.format(slug))
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
    q = json.loads(m.group(1))["props"]["pageProps"]["dehydratedState"]["queries"]
    q = next(x for x in q if "payroll" in json.dumps(x.get("queryKey")))
    return q["queryKey"][1]["season"], q["state"]["data"]


def rnd(v):
    return None if v is None else int(round(v))


def main():
    out, season = {}, None
    for abbr, (slug, mlb_id) in TEAMS.items():
        try:
            yr, data = team_data(slug)
        except Exception as exc:
            print(f"{abbr}: payroll page failed ({exc})", file=sys.stderr)
            time.sleep(PAUSE)
            continue
        season = season or yr
        years = list(range(season, season + NYEARS))
        try:
            roster = fetch(ROSTER.format(mlb_id), as_json=True).get("roster", [])
            pos = {str(r["person"]["id"]): r.get("position", {}).get("abbreviation", "") for r in roster}
        except Exception:
            pos = {}
        players = []
        for c in data.get("dataContract", []):
            cs = c["contractSummary"]
            by = {}
            for y in c.get("contractYears", []):  # a season can be listed twice (an option year, and free agency if declined)
                if y["Season"] not in by or code(by[y["Season"]].get("Type")) is None:
                    by[y["Season"]] = y
            sal, typ = [], []
            for y in years:
                e = by.get(y)
                k = code(e and e.get("Type"))
                s = e.get("Salary") if e else None
                if k == "A" and s is None and e.get("ArbSalaryProjection"):
                    s, k = e["ArbSalaryProjection"], "A~"
                if k is None:
                    s = None
                sal.append(rnd(s))
                typ.append(k)
            if not any(typ):
                continue
            cur = by.get(season) or {}
            notes = [n for n in (cs.get("NoTradeNotes"), cs.get("LongContractSummaryPayrollNote") or cs.get("ContractSummaryPayrollNote"),
                                 *(y.get("OptionNotes") for y in c.get("contractYears", []))) if n]
            buyouts = [f"{y['Season']} buyout ${y['OptionBuyout'] / 1e6:g}M" for y in c.get("contractYears", []) if y.get("OptionBuyout") and y["Season"] >= season]
            mid = str(cs.get("MLBAMID") or "") or None
            players.append([mid, cs.get("playerName"), pos.get(mid or "", ""), rnd(cs.get("age")) if cs.get("age") else None, sal, typ,
                            rnd(cur.get("TotalCBTHit") or cur.get("AAV")), c.get("description") or "", notes + buyouts,
                            cs.get("servicetime"), cs.get("ContractType"),
                            [[y, rnd(by[y].get("Salary"))] for y in sorted(by) if y < season and by[y].get("Salary")]])
        players.sort(key=lambda p: -(p[4][0] or 0))
        overall = {o["Season"]: o for o in data.get("dataOverall", [])}
        col = lambda k: [rnd(overall.get(y, {}).get(k)) for y in years]
        other = [[p.get("PaymentDescription"), p.get("Season"), rnd(p.get("PaymentAmount"))] for p in data.get("dataOtherPayments", []) if p.get("Season") in years]
        out[abbr] = {"payroll": col("estPayroll"), "cbt": col("estLuxuryTaxPayroll"), "guaranteed": col("TotalGuaranteed"),
                     "arb": col("TotalArbitration"), "preArb": col("TotalPreArb"), "other": other, "players": players}
        print(f"{abbr}: {len(players)} players, est. ${out[abbr]['payroll'][0] / 1e6:.1f}M, CBT ${out[abbr]['cbt'][0] / 1e6:.1f}M", flush=True)
        time.sleep(PAUSE)
    if len(out) < 25:
        print(f"only {len(out)} teams: keeping the old file", file=sys.stderr)
        return
    OUT.write_text(json.dumps({
        "season": season, "years": list(range(season, season + NYEARS)), "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "cbt": CBT, "types": TYPES,
        "cols": ["mlbamId", "name", "pos", "age", "salaries", "status", "cbtHit", "contract", "notes", "serviceTime", "contractType", "earlierYears"],
        "teams": out,
    }, separators=(",", ":"), ensure_ascii=False))
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
