"""Transfers in and out of English clubs, window by window, for the soccer Transfers tab.

Reads Wikipedia's "List of English football transfers summer 2026" (and winter 2025–26, and so on): every permanent move
and loan with at least one Premier League or EFL club, with the fee where it was made public (text under CC BY-SA; the
page credits it). Writes data/soccer/transfers.json:
  {updated, clubs: {ESPN id: short name}, windows: [{key, name, page, moves: [[date, player, ESPN player id or null, from, to, kind, fee £ or null], ...]}]}
from / to: an ESPN club id (digits) when the club is one the site knows, otherwise the club's name ("" for none, such as
a free agent). kind: F fee, U undisclosed, 0 free, L loan. Newest window first.

A window's list keeps being edited for a few weeks after it shuts, so a window is read again until 45 days after its
deadline; older ones are kept as they are. The winter list appears on Wikipedia once that window opens.

Run: python3 scripts/fetch_soccer_transfers.py
"""
import re
import sys
from datetime import date, datetime, timedelta, timezone

from fetch_soccer import ROOT, read, write
from fetch_soccer_honours import articles, simple

OUT = ROOT / "soccer" / "transfers.json"
FIRST = 2024  # summer 2024 on
MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august", "september",
                                       "october", "november", "december"], 1)}
NOBODY = re.compile(r"^(unattached|free agent|without a club|released|retired|none|n/a|—|-)$", re.I)


def windows(today):
    """(key, name, Wikipedia title, deadline) for every window from summer FIRST that has opened, newest first."""
    out = []
    for y in range(FIRST, today.year + 1):
        out.append((f"s{y}", f"Summer {y}", f"List of English football transfers summer {y}", date(y, 9, 1)))
        out.append((f"w{y}", f"Winter {y}–{(y + 1) % 100:02d}", f"List of English football transfers winter {y}–{(y + 1) % 100:02d}", date(y + 1, 2, 2)))
    opened = lambda k: date(int(k[1:]), 6, 1) if k[0] == "s" else date(int(k[1:]) + 1, 1, 1)
    return [w for w in reversed(out) if opened(w[0]) <= today + timedelta(days=7)]


# ---------- reading the tables ----------
def strip_refs(s):
    s = re.sub(r"<!--.*?-->", "", s, flags=re.S)
    s = re.sub(r"<ref[^>/]*/>", "", s)
    return re.sub(r"<ref[^>]*>.*?</ref>", "", s, flags=re.S)


def split_top(s, sep):
    """Split on `sep` outside [[ ]] and {{ }}."""
    out, depth, cur, i = [], 0, "", 0
    while i < len(s):
        two = s[i:i + 2]
        if two in ("[[", "{{"):
            depth += 1; cur += two; i += 2; continue
        if two in ("]]", "}}"):
            depth = max(0, depth - 1); cur += two; i += 2; continue
        if depth == 0 and s.startswith(sep, i):
            out.append(cur); cur = ""; i += len(sep); continue
        cur += s[i]; i += 1
    return out + [cur]


def cell(raw):
    """(rowspan, content) of one table cell, without its attributes."""
    parts = split_top(raw, "|")
    if len(parts) > 1 and "=" in parts[0] and "[[" not in parts[0] and "{{" not in parts[0]:
        m = re.search(r'rowspan\s*=\s*"?(\d+)', parts[0])
        return (int(m[1]) if m else 1), "|".join(parts[1:]).strip()
    return 1, raw.strip()


def tables(text):
    """Every wikitable as (headers, rows of cell contents), with rowspans filled in."""
    for t in re.findall(r"^\{\|.*?^\|\}", text, re.M | re.S):
        heads, rows, carry = [], [], {}  # carry: column -> [rows left, content]
        for chunk in re.split(r"^\|-.*$", t, flags=re.M):
            raw = []
            for line in chunk.split("\n"):
                if line.startswith("!"):
                    heads += [cell(h)[1].strip().lower() for h in split_top(line[1:], "!!")]
                elif line.startswith("|") and not line.startswith(("|}", "|+", "{|")):
                    raw += split_top(line[1:], "||")
                elif raw and line.strip() and not line.startswith(("{|", "|}")):
                    raw[-1] += "\n" + line  # a cell carried on to the next line
            if not raw:
                continue
            row, it, col = [], iter(raw), 0
            while True:
                if col in carry:
                    row.append(carry[col][1]); carry[col][0] -= 1
                    if not carry[col][0]:
                        del carry[col]
                else:
                    nxt = next(it, None)
                    if nxt is None:
                        break
                    span, content = cell(nxt)
                    if span > 1:
                        carry[col] = [span - 1, content]
                    row.append(content)
                col += 1
            rows.append(row)
        yield heads, rows


def when(s):
    s = re.sub(r"'''?", "", s)
    m = re.search(r"\{\{\s*dts\s*\|(?:[^|}]*=[^|}]*\|)*\s*(\d{4})\s*\|\s*(\d{1,2})\s*\|\s*(\d{1,2})", s, re.I)
    if m:
        return f"{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}"
    m = re.search(r"(\d{4})-(\d\d)-(\d\d)", s)
    if m:
        return m[0]
    m = re.search(r"(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})", s)
    if m and m[2].lower() in MONTHS:
        return f"{m[3]}-{MONTHS[m[2].lower()]:02d}-{int(m[1]):02d}"
    return None


def player(s):
    m = re.search(r"\{\{\s*sortname\s*\|([^{}]*)\}\}", s, re.I)
    if m:
        parts = [p.strip() for p in m[1].split("|") if "=" not in p]
        return " ".join(p for p in parts[:2] if p)
    m = re.findall(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", s)
    if m:
        return (m[-1][1] or re.sub(r"\s*\(.*\)$", "", m[-1][0])).strip()
    return re.sub(r"\{\{[^{}]*\}\}|'''?", "", s).strip()


def club(s, ids):
    """ESPN id, or the club's name, or "" for none."""
    links = re.findall(r"\[\[([^\]|#]+)(?:\|([^\]]+))?\]\]", s)
    if not links:
        name = re.sub(r"\{\{[^{}]*\}\}|'''?|''", "", s).strip()
        return "" if NOBODY.match(name) else name
    target, shown = links[-1]
    return ids.get(simple(target)) or (shown or target).replace("''", "").strip()


def fee(s):
    """(kind, £ or None)"""
    m = re.search(r"\{\{\s*ntsh\s*\|\s*([\d.]+)\s*\}\}", s, re.I)
    text = re.sub(r"\{\{[^{}]*\}\}|'''?", "", s).strip().lower()
    if "loan" in text:
        return "L", None
    if m:
        n = float(m[1])
        return ("F", int(n)) if n > 1 else ("U" if n == 1 else "0", None)
    if text.startswith("free") or text in ("nil", "£0"):
        return "0", None
    m = re.search(r"£\s*([\d.,]+)\s*(m|million|k)?", text)
    if m:
        n = float(m[1].replace(",", "")) * {"m": 1e6, "million": 1e6, "k": 1e3}.get(m[2], 1)
        return "F", int(n)
    return "U", None


def moves(text, ids, people):
    out = []
    for heads, rows in tables(strip_refs(text)):
        col = lambda *names: next((i for i, h in enumerate(heads) if any(n in h for n in names)), None)
        d, p, fr, to, fe = col("date"), col("player", "name"), col("from"), col("to"), col("fee")
        if None in (d, p, fr, to):
            continue
        for r in rows:
            if len(r) <= max(d, p, fr, to):
                continue
            name = player(r[p])
            kind, amount = fee(r[fe]) if fe is not None and fe < len(r) else ("L", None)
            if not name or not when(r[d]):
                continue
            pid = people.get(simple(name))
            a, b = club(r[fr], ids), club(r[to], ids)
            if not (a.isdigit() or b.isdigit()):
                continue  # League One and Two among themselves: no club the site covers
            out.append([when(r[d]), name, pid, a, b, kind, amount])
    return sorted(out, key=lambda m: m[0])


def main():
    honours = read(ROOT / "soccer" / "honours.json").get("clubs", {})
    ids = {simple(c["wiki"]): i for i, c in honours.items() if c.get("wiki")}
    seen = {}
    for i, (_, name) in read(ROOT / "soccer" / "people.json").items():
        seen.setdefault(simple(name), set()).add(i)
    people = {k: next(iter(v)) for k, v in seen.items() if len(v) == 1}  # only names that point at one player

    old = {w["key"]: w for w in read(OUT).get("windows", [])}
    today = datetime.now(timezone.utc).date()
    todo = [w for w in windows(today) if w[0] not in old or today <= w[3] + timedelta(days=45)]
    texts = articles([w[2] for w in todo]) if todo else {}
    out = []
    for key, name, title, _ in windows(today):
        if key in old and title not in texts:
            out.append(old[key]); continue
        got = moves(texts.get(title, ""), ids, people)
        if not got:
            if key in old:
                print(f"{name}: nothing read, keeping the old list", file=sys.stderr); out.append(old[key])
            continue
        if key in old and len(got) < 0.8 * len(old[key]["moves"]):
            print(f"{name}: {len(got)} moves, down from {len(old[key]['moves'])}: keeping the old list", file=sys.stderr)
            out.append(old[key]); continue
        print(f"{name}: {len(got)} moves, {sum(m[5] == 'F' for m in got)} with a fee")
        out.append({"key": key, "name": name, "page": title, "moves": got})
    names = read(ROOT / "soccer" / "clubs.json")
    used = sorted({c for w in out for m in w["moves"] for c in m[3:5] if c.isdigit()}, key=int)
    write(OUT, {"updated": today.isoformat(), "clubs": {c: names.get(c, [honours.get(c, {}).get("wiki", c)])[0] for c in used}, "windows": out})


if __name__ == "__main__":
    main()
