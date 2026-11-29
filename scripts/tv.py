"""Where a game is on TV, from ESPN's scoreboard: the national network(s) when there is one, otherwise each
team's local channel ("OKC: KSBI · BKN: YES"). Team apps are left out."""


def tv_of(comp):
    abbr = {c.get("homeAway"): (c.get("team") or {}).get("abbreviation", "") for c in comp.get("competitors", [])}
    nat, local = [], {"away": [], "home": []}
    for g in comp.get("geoBroadcasts") or []:
        name = (g.get("media") or {}).get("shortName", "")
        if not name or "app" in name.lower():
            continue
        market = ((g.get("market") or {}).get("type") or "").lower()
        kind = ((g.get("type") or {}).get("shortName") or "").lower()
        if market == "national":
            nat.append(name)
        elif market in local:
            local[market].append((kind != "tv", name))  # TV first, then streaming
    if not (nat or local["away"] or local["home"]):  # older format
        for b in comp.get("broadcasts") or []:
            names = [n for n in b.get("names", []) if "app" not in n.lower()]
            if b.get("market") == "national":
                nat += names
            elif b.get("market") in local:
                local[b["market"]] += [(False, n) for n in names]
    if nat:
        return ", ".join(dict.fromkeys(nat))
    parts = [f"{abbr.get(side, side)}: {sorted(local[side])[0][1]}" for side in ("away", "home") if local[side]]
    return " · ".join(parts)
