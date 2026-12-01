"""Who was on the floor, possession by possession, and defensive impact from it (basketball).

From ESPN's play-by-play (every substitution names who came in and who went out; every play names its team and
players and carries the score) each game becomes "stints": stretches with the same ten players on the floor, with the
possessions and points each team had. Starters of the 1st period come from the box score; later periods' starters are
everyone who did something or was subbed out before being subbed in (ESPN doesn't list them).

From all the season's stints:
  D-RAPM  regularized adjusted plus-minus, defense only: a ridge regression that splits the points allowed per 100
          possessions in every stint among the five defenders, accounting for the other nine players on the floor.
          Positive is good (fewer points allowed than an average defender would).
  DBPM    a box-score estimate of the same thing: steals, blocks and defensive rebounds per 100 possessions on the
          floor, weighted by a fit to this season's D-RAPM, then shifted so each team's players (by minutes) add up to
          how many points per 100 that team's defense saves against league average.
"""
import json
import sys
import time

PRIOR = 2500           # ridge penalty, in possessions: how much evidence a player needs before moving off average
MIN_POSS = 300         # defensive possessions on the floor needed for a D-RAPM / DBPM to be shown


def _ids(p):
    return [str((x.get("athlete") or {}).get("id", "")) for x in p.get("participants") or [] if (x.get("athlete") or {}).get("id")]


def stints(summary):
    """[[offense team, [5 offensive player ids], [5 defensive player ids], possessions, points]] for one game, or None."""
    box = summary.get("boxscore", {}).get("players", [])
    if len(box) != 2:
        return None
    team_of, starters = {}, {}
    for t in box:
        tid = str(t.get("team", {}).get("id", ""))
        for a in (t.get("statistics") or [{}])[0].get("athletes", []):
            pid = str((a.get("athlete") or {}).get("id", ""))
            if pid:
                team_of[pid] = tid
                if a.get("starter"):
                    starters.setdefault(tid, []).append(pid)
    teams = list(starters)
    if len(teams) != 2 or any(len(v) != 5 for v in starters.values()):
        return None
    plays = summary.get("plays") or []
    comp = (summary.get("header", {}).get("competitions") or [{}])[0]
    side = {c.get("homeAway"): str(c.get("team", {}).get("id", c.get("id", ""))) for c in comp.get("competitors", [])}
    by_period = {}
    for p in plays:
        by_period.setdefault((p.get("period") or {}).get("number", 1), []).append(p)

    out, last = [], {t: list(starters[t]) for t in teams}
    for period in sorted(by_period):
        ps = by_period[period]
        # who was on the floor at the start of the period
        if period == 1:
            on = {t: list(starters[t]) for t in teams}
        else:
            first = {}
            for p in ps:
                ids = _ids(p)
                if "Substitution" in (p.get("type") or {}).get("text", ""):
                    if len(ids) >= 2:
                        first.setdefault(ids[0], "in")
                        first.setdefault(ids[1], "out")
                else:
                    for pid in ids:
                        first.setdefault(pid, "out")  # did something before any substitution: was on the floor
            on = {}
            for t in teams:
                cand = [pid for pid, f in first.items() if f == "out" and team_of.get(pid) == t]
                for pid in last[t]:  # short of five: players still on from last period and not subbed in now
                    if len(cand) >= 5:
                        break
                    if pid not in cand and first.get(pid) != "in":
                        cand.append(pid)
                on[t] = cand[:5]
        if any(len(on[t]) != 5 for t in teams):
            return None
        # walk the period; a new stint at each substitution
        cur = {"poss": {t: 0.0 for t in teams}, "pts": {t: 0 for t in teams}}
        prev = None

        def close():
            for i, t in enumerate(teams):
                o = teams[1 - i]
                if cur["poss"][t] > 0 or cur["pts"][t]:
                    out.append([t, sorted(on[t]), sorted(on[o]), round(cur["poss"][t], 2), cur["pts"][t]])

        for p in ps:
            typ = (p.get("type") or {}).get("text", "")
            ids = _ids(p)
            tid = str((p.get("team") or {}).get("id", ""))
            if "Substitution" in typ and len(ids) >= 2 and tid in on:
                close()
                cur = {"poss": {t: 0.0 for t in teams}, "pts": {t: 0 for t in teams}}
                if ids[1] in on[tid] and ids[0] not in on[tid]:
                    on[tid] = [ids[0] if x == ids[1] else x for x in on[tid]]
                continue
            # points: score changes
            a, h = p.get("awayScore"), p.get("homeScore")
            if prev is not None and a is not None and h is not None:
                if a > prev[0] and side.get("away") in cur["pts"]:
                    cur["pts"][side["away"]] += a - prev[0]
                if h > prev[1] and side.get("home") in cur["pts"]:
                    cur["pts"][side["home"]] += h - prev[1]
            if a is not None and h is not None:
                prev = (a, h)
            if tid not in cur["poss"]:
                continue
            # possessions: FGA + 0.44 FTA - OREB + TOV, for the team that had the ball
            if typ.startswith("Free Throw"):
                cur["poss"][tid] += 0.44
            elif p.get("shootingPlay"):
                cur["poss"][tid] += 1
            elif typ == "Offensive Rebound":
                cur["poss"][tid] -= 1
            elif "Turnover" in typ:
                cur["poss"][tid] += 1
        close()
        last = {t: list(on[t]) for t in teams}
    return out


def rapm(rows, players_min_poss=MIN_POSS, prior=PRIOR):
    """{player: (D-RAPM, defensive possessions)} from stint rows, ridge-regressed (needs numpy)."""
    import numpy as np
    idx, dposs = {}, {}
    for _t, off, de, poss, _pts in rows:
        for pid in off + de:
            idx.setdefault(pid, len(idx))
        for pid in de:
            dposs[pid] = dposs.get(pid, 0) + poss
    n = len(idx)
    if not n:
        return {}
    tot_poss = sum(r[3] for r in rows if r[3] > 0)
    avg = sum(r[4] for r in rows) / tot_poss * 100 if tot_poss else 110
    # unknowns: offense (0..n-1) and defense (n..2n-1) per player; model eff - avg = sum(O_off) + sum(D_def)
    M = np.zeros((2 * n, 2 * n))
    b = np.zeros(2 * n)
    for _t, off, de, poss, pts in rows:
        if poss <= 0.5:
            continue
        y = pts / poss * 100 - avg
        cols = [idx[p] for p in off] + [n + idx[p] for p in de]
        for i in cols:
            b[i] += poss * y
            for j in cols:
                M[i, j] += poss
    M[np.diag_indices(2 * n)] += prior
    coef = np.linalg.solve(M, b)
    return {pid: (round(-float(coef[n + i]), 2), round(dposs.get(pid, 0))) for pid, i in idx.items()}


def dbpm(drapm, box, team_of, minutes, team_drtg, lg_drtg, dposs):
    """Box-score defensive estimate fit to D-RAPM. box: {player: {stl, blk, dreb}} season totals; minutes: {player: min}."""
    import numpy as np
    feats = {}
    for pid, b in box.items():
        p = dposs.get(pid, 0)
        if p >= MIN_POSS:
            feats[pid] = [b["stl"] / p * 100, b["blk"] / p * 100, b["dreb"] / p * 100, 1.0]
    fit = [pid for pid in feats if pid in drapm]
    if len(fit) < 20:
        return {}
    X = np.array([feats[p] for p in fit])
    w = np.array([dposs[p] for p in fit], dtype=float)
    y = np.array([drapm[p] for p in fit])
    W = np.sqrt(w)[:, None]
    beta, *_ = np.linalg.lstsq(X * W, y * W[:, 0], rcond=None)
    raw = {pid: float(np.dot(beta, f)) for pid, f in feats.items()}
    # each team's players, weighted by minutes, add up to how many points per 100 its defense saves vs average
    out = {}
    for team in set(team_of.get(p) for p in raw):
        mem = [p for p in raw if team_of.get(p) == team]
        tm = sum(minutes.get(p, 0) for p in mem)
        if not tm or team not in team_drtg:
            continue
        share = {p: minutes.get(p, 0) / (tm / 5) for p in mem}
        target = lg_drtg - team_drtg[team]
        c = (target - sum(share[p] * raw[p] for p in mem)) / (sum(share.values()) or 1)
        for p in mem:
            out[p] = round(raw[p] + c, 2)
    return out, [round(float(x), 3) for x in beta]
