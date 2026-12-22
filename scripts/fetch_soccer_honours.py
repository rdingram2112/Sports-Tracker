"""Each soccer club's major trophies, for the trophy case on its page.

Reads the honours section of every club's English Wikipedia article (text under CC BY-SA; the page credits it) and
writes data/soccer/honours.json:
  {updated, clubs: {id: {wiki: article title, won: [[kind, competition, count, [seasons won]], ...]}}}
kind: l1 top flight, l2 second tier, cup, lc league cup, sc domestic super cup, ucl, uel, uecl, cwc Cup Winners' Cup,
fairs, usc UEFA Super Cup, cwcup Intercontinental and Club World Cup.

Articles get rewritten, so a club whose new list looks wrong (a trophy gone, or several more at once) keeps its old one.
Regional, wartime, youth and friendly trophies and those of the third tier down are left out.

Run: python3 scripts/fetch_soccer_honours.py
"""
import gzip
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone

from fetch_soccer import LEAGUES, ROOT, read, write

OUT = ROOT / "soccer" / "honours.json"
COUNTRY = {"epl": "EN", "efl": "EN", "laliga": "ES", "seriea": "IT", "bundes": "DE", "ligue1": "FR"}
SEASON_PAGES = ["Premier League", "EFL Championship", "La Liga", "Serie A", "Bundesliga", "Ligue 1", "UEFA Champions League",
                "UEFA Europa League", "UEFA Champions League league phase", "UEFA Europa League league phase"]
# articles the season pages don't lead to by the club's ESPN name
TITLES = {"96": "Deportivo Alavés", "122": "1. FC Köln", "93": "Athletic Bilbao", "104": "AS Roma", "3236": "Le Havre AC", "437": "FC Porto",
          "4411": "LASK", "510": "Viking FK", "140": "AZ Alkmaar", "13083": "Hapoel Be'er Sheva F.C.", "3362": "NK Celje",
          "1010": "OFI Crete F.C.", "2790": "FC Red Bull Salzburg"}
# seasons an article counts but the competition's own list of winners gives to nobody or to another club
NOT_WON = {("89", "cup"): {"1909"}, ("1538", "cup"): {"1937"}, ("88", "l1"): {"2005–06"}}  # the last is the women's team's
# articles without a list of their own: from the competitions' lists of winners
ADD = {"7868": [["l2", "Ligue 2 / Division 2", 2, ["1968–69", "1975–76"]]]}

EUROPE = [("cwc", r"cup winners.? ?cup"), ("uecl", r"conference league"), ("ucl", r"european cup|champions league|champions' cup"),
          ("uel", r"uefa cup|europa league"), ("usc", r"(uefa|european).*super cup"), ("fairs", r"fairs cup"),
          ("cwcup", r"club world cup|intercontinental cup|club world championship")]
DOMESTIC = {
    "EN": [("l1", r"premier league(?! cup)|^(football league )?first division$|level 1\b|tier 1\b"), ("l2", r"^(football league )?second division$|^((efl|football league) )?championship$|level 2\b|tier 2\b"),
           ("cup", r"^fa cup$"), ("lc", r"^(football |efl )?(league|efl) cup"), ("sc", r"^fa (charity|community) shield")],
    "ES": [("l1", r"^la ?liga|^primera divisi[oó]n"), ("l2", r"^segunda divisi[oó]n$"), ("cup", r"^copa del rey"), ("lc", r"^copa de la liga"), ("sc", r"^supercopa de espa")],
    "IT": [("l1", r"^serie a$|^italian football champ"), ("l2", r"^serie b$"), ("cup", r"^coppa italia$"), ("sc", r"^supercoppa italiana")],
    "DE": [("l1", r"^german (football )?champ|^bundesliga$"), ("l2", r"^2\. bundesliga( north| south)?$"), ("cup", r"^dfb-pokal$|^fdgb-pokal$"), ("lc", r"liga-?pokal"), ("sc", r"super-?cup")],
    "FR": [("l1", r"ligue 1$"), ("l2", r"ligue 2$|division 2$"), ("cup", r"^coupe de france"), ("lc", r"^coupe de la ligue$"), ("sc", r"^troph[ée]e des champions")],
    "": [("l2", r"eerste divisie|austrian second|1\. divisjon|^i liga$|super league greece 2|bajnokság ii$|segunda divisão|belgian second|czech 2\. liga|slovak national football league|^first division$|^football league$|liga leumit"),
         ("l1", r"super league greece|eliteserien|belgian first division$|s[uü]per lig$|eredivisie|premier league$|scottish league champ|czech first league|czechoslovak first league|slovak first|primeira liga|croatian (football )?league|yugoslav first|bajnokság i$|ekstraklasa|^(bulgarian )?first league$|cypriot first|austrian (league|bundesliga|champ)|slovenian (first|republic) league"),
         ("lc", r"league cup|taça da liga|ligakupa"), ("sc", r"super ?cup|johan cruyff|supertaça|szuperkupa|supercup"),
         ("cup", r"^(greek|norwegian|belgian|turkish|knvb|azerbaijan|ukrainian|czech|czechoslovak|slovak|armenian|scottish|croatian|yugoslav|polish|bulgarian|cypriot|austrian|slovenian|slovenian republic|israel state|israeli?|state)( football)? cup$|taça de portugal|magyar kupa|czechoslovak cup")],
}
SKIP = re.compile(r"under|u-?\d\d|youth|women|reserve|amateur|regional|senior|junior|primavera|play-?off|group|\bwar\b|treble|double|league and|title and|participat|cup and|, .* and|promotion|third division south|"
                  r"unrecogni|northern german|premier league cup|friendl|london league|southern league|topscorer|best |record|three times|mitropa|central european|royal cup|brazil cup|united tournament|^supercup$|second league|süper lig and|british|toto|full members", re.I)
NAMES = {  # one name for a competition that went by several
    "EN": {"l1": "Premier League / First Division", "l2": "Championship / Second Division", "cup": "FA Cup", "lc": "League Cup", "sc": "Community Shield"},
    "ES": {"l1": "La Liga", "l2": "Segunda División", "cup": "Copa del Rey", "lc": "Copa de la Liga", "sc": "Supercopa de España"},
    "IT": {"l1": "Serie A / Italian title", "l2": "Serie B", "cup": "Coppa Italia", "sc": "Supercoppa Italiana"},
    "DE": {"l1": "Bundesliga / German title", "l2": "2. Bundesliga", "cup": "DFB-Pokal", "lc": "DFL-Ligapokal", "sc": "DFL-Supercup"},
    "FR": {"l1": "Ligue 1 / Division 1", "l2": "Ligue 2 / Division 2", "cup": "Coupe de France", "lc": "Coupe de la Ligue", "sc": "Trophée des Champions"},
    "": {"ucl": "Champions League / European Cup", "uel": "Europa League / UEFA Cup", "uecl": "Conference League", "cwc": "Cup Winners' Cup", "fairs": "Fairs Cup",
         "usc": "UEFA Super Cup", "cwcup": "Club World Cup / Intercontinental Cup"},
}
ORDER = ["l1", "l2", "cup", "lc", "sc", "ucl", "uel", "uecl", "cwc", "fairs", "usc", "cwcup"]


# ---------- Wikipedia ----------
def api(**args):
    body = urllib.parse.urlencode({"action": "query", "format": "json", "formatversion": 2, "maxlag": 5, **args}).encode()
    for attempt in range(8):
        try:
            req = urllib.request.Request("https://en.wikipedia.org/w/api.php", data=body,
                                         headers={"User-Agent": "sports-tracker/1.0 (static sports stats page)", "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = resp.read()
                got = json.loads(gzip.decompress(raw) if resp.headers.get("Content-Encoding") == "gzip" else raw)
            if "query" in got:
                return got["query"]
            time.sleep(5)
        except urllib.error.HTTPError as exc:   # it says how long to wait
            if exc.code not in (429, 503):
                raise
            time.sleep(min(int(exc.headers.get("Retry-After") or 5), 90) + 1)
    raise RuntimeError("Wikipedia kept asking us to wait")


def articles(titles):
    """{title: wikitext}, through redirects"""
    out = {}
    for i in range(0, len(titles), 20):
        q = api(prop="revisions", rvprop="content", rvslots="main", redirects=1, titles="|".join(titles[i:i + 20]))
        to = {x["from"]: x["to"] for k in ("normalized", "redirects") for x in q.get(k, [])}
        text = {p["title"]: p["revisions"][0]["slots"]["main"]["content"] for p in q["pages"] if p.get("revisions")}
        for t in titles[i:i + 20]:
            end = to.get(t, t)
            out[t] = text.get(to.get(end, end), "")
        time.sleep(5)
    return out


def simple(s):
    s = unicodedata.normalize("NFKD", s.replace("ø", "o").replace("ß", "ss")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def find_titles(clubs, year):
    """Articles for clubs we haven't seen, by the links in this season's league articles."""
    links = {}
    for text in articles([f"{year}–{(year + 1) % 100:02d} {p}" for p in SEASON_PAGES]).values():
        for target, shown in re.findall(r"\[\[([^\]|#]+)(?:\|([^\]]+))?\]\]", text):
            links.setdefault(simple(shown or target), target.strip())
    return {i: links[k] for i, c in clubs.items() for k in [next((simple(n) for n in (c["name"], c["short"]) if simple(n) in links), None)] if k}


# ---------- reading an honours section ----------
def plain(s):
    s = re.sub(r"\[\[(?:File|Image):[^\[\]]*(?:\[\[[^\]]*\]\][^\[\]]*)*\]\]", "", s)
    s = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", s)
    def keep(m):
        parts = [p for p in m[1].split("|") if "=" not in p and (len(p) > 2 or p.isdigit())]
        return parts[0] if parts else ""
    s = re.sub(r"\{\{(?:lang|langx|nowrap|nobold|small|abbr|tooltip)\|([^{}]*)\}\}", keep, s)
    for _ in range(3):
        s = re.sub(r"\{\{[^{}]*\}\}", "", s)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]*>|'''?", " ", s).replace("&nbsp;", " ").replace("&ndash;", "–")).strip()


def years(s):
    return [a + ("–" + b if b else "") for a, b in re.findall(r"(?<!\d)(1[89]\d\d|20[012]\d)(?:\s?[–/−-]\s?(\d{4}|\d\d))?(?!\d)", s)]


def section(text):
    heads = list(re.finditer(r"^(==+)\s*([^=\n]*(?:[Hh]onou?rs|Trophies|Titles|Achievements)[^=\n]*?)\s*\1\s*$", text, re.M))
    if not heads:
        return ""
    h = min(heads, key=lambda m: (not re.match(r"(Major |Club )?[Hh]onou?rs( and achievements)?$", m[2]), len(m[1])))
    end = re.compile(r"^={2,%d}[^=]" % len(h[1]), re.M).search(text, h.end())
    text = text[h.end():end.start() if end else len(text)]
    while h := re.search(r"^(==+)[^=\n]*(?:women|female|ladies|youth|reserve|academy|f[ée]min)[^=\n]*==+\s*$", text, re.M | re.I):   # other teams' trophies
        end = re.compile(r"^={2,%d}[^=]" % len(h[1]), re.M).search(text, h.end())
        text = text[:h.start()] + (text[end.start():] if end else "")
    return re.sub(r"<ref[^>/]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->|\{\{(?:efn|refn|sfn)[^{}]*(?:\{\{[^{}]*\}\}[^{}]*)*\}\}", "", text, flags=re.S)


def cells(row):
    out = []
    for line in row.split("\n"):
        if line[:1] in ("|", "!") and line[:2] not in ("|}", "|+"):
            for c in re.split(r"\|\||!!", line[1:]):
                m = re.match(r"[^|\[\]{}]*=[^|\[\]{}]*\|(?!\|)", c)   # style="..." |
                out.append(plain(c[m.end():] if m else c))
        elif out:
            out[-1] += " " + plain(line)
    return out


def honours(text):
    """[(competition, count or None, seasons)] in the order listed"""
    text, out, comp, level = section(text), [], None, 0
    for table in re.findall(r"\{\|.*?\n\|\}", text, re.S):
        last = None
        for row in re.split(r"\n\|-", table)[1:]:
            c = cells(row)
            if re.search(r"^(winners?|champions?)\b", " | ".join(c[-2:]), re.I | re.M) or any(re.match(r"(winners?|champions?)\b", x, re.I) for x in c):
                w = next(i for i, x in enumerate(c) if re.match(r"(winners?|champions?)\b", x, re.I)) if any(re.match(r"(winners?|champions?)\b", x, re.I) for x in c) else None
                if w:   # competition | Winners: seasons   or   competition | Winners | seasons
                    got = years(" ".join(c[w:w + 2]))
                    if got:
                        out.append((c[w - 1], None, got))
                continue
            for i in range(1, len(c)):
                m = re.match(r"(\d{1,2})\b(?!\s*([–-]|times?\b|participat|appear))", c[i])
                if m and c[i - 1] and not c[i - 1][0].isdigit():
                    out.append((c[i - 1], int(m[1]), years(" ".join(c[i + 1:i + 2]))))
                    break
    for line in re.sub(r"\{\|.*?\n\|\}", "", text, flags=re.S).split("\n"):
        m = re.match(r"([*#:]+)\s*(.*)", line)
        if not m:
            if line.strip():
                p = plain(line)
                comp, level = (p if len(p) < 90 and not line.startswith("=") else None), 0
            continue
        depth, t = len(m[1]), plain(m[2])
        won = re.split(r"(?i)runner|finalist", t)[0]
        if m[1] == ":" and out and out[-1][1] and not out[-1][2]:   # "* Cup: 5" with the seasons on the next line
            out[-1] = (*out[-1][:2], years(won))
            continue
        n = re.match(r"(.*?)\s*:\s*(\d{1,2})$", t)
        if n:
            out.append((n[1], int(n[2]), []))
            comp, level = n[1], depth
            continue
        if not t:
            continue
        if re.match(r"\W*(champions?|winners?|titles|premiers|campeones)\b", t, re.I):
            n = re.match(r"\W*\w+\W*[(\[]?(\d{1,2})(?!\d)", t)
            if out and out[-1][0] == comp and not out[-1][2]:
                out.pop()
            if comp:
                out.append((comp, int(n[1]) if n else None, years(won)))
            continue
        if re.search(r"runner|play-?off|promot|finalist|semi|third place|second place|quarter|relegat|fourth|participation|appearance", t, re.I):
            continue
        k = re.match(r"(.*?)[-–—:,]?\s*(?:champions|winners)?\s*(?:[(\[](\d{1,2})[^)\]]*[)\]])?\s*:\s*(.*)$", t, re.I)
        got = years(re.split(r"(?i)runner|finalist", k[3])[0]) if k else []
        if got:
            out.append((k[1], int(k[2]) if k[2] else None, got))
            comp, level = k[1], depth
        elif depth <= level or not comp or not level:
            comp, level = t, depth
        elif not years(t):
            comp = t
    return out


def kind_of(name, country):
    if SKIP.search(name):
        return None
    for kind, rx in EUROPE:
        if re.search(rx, name, re.I):
            return kind
    bare = re.sub(r"\s*\((?!level|tier).*?\)|\s*:.*$", "", name, flags=re.I).strip()
    parts = [p.strip() for p in re.sub(r"\s*\(.*?\)", "", bare).split("/")]
    for kind, rx in DOMESTIC[country]:
        if re.search(rx, bare, re.I) or (country and re.search(rx, parts[0], re.I) and not re.search(r"level [3-9]", bare, re.I)):
            return kind
    return None


def major(tid, text, country):
    found = {}
    for name, count, seasons in honours(text):
        kind = kind_of(name, country)
        if not kind or not (count or seasons):
            continue
        if kind == "l2" and country == "IT":   # the league called Serie B began in 1929
            seasons = [s for s in seasons if int(s[:4]) >= 1929]
            count = None
        drop = NOT_WON.get((tid, kind), set())
        if drop & set(seasons):
            seasons, count = [s for s in seasons if s not in drop], None
        if not seasons:   # a number alone may be anything
            continue
        label = "FDGB-Pokal (East Germany)" if name.startswith("FDGB") else NAMES[country].get(kind) if country else None
        label = label or NAMES[""].get(kind) or re.sub(r"\s*\(.*?\)|\s*:.*$", "", name).strip()
        # the world titles are several competitions; elsewhere the first list is the club's own and later ones are asides
        if (kind, label) in found:
            if kind == "cwcup":
                old = found[kind, label]
                found[kind, label] = [kind, label, old[2] + (count or len(seasons)), sorted(old[3] + seasons)]
            continue
        found[kind, label] = [kind, label, count or len(seasons), seasons]
    return sorted(found.values(), key=lambda x: ORDER.index(x[0])) + ADD.get(tid, [])


def main():
    clubs, year = {}, 0
    for lg in LEAGUES:   # domestic leagues first: they say which country a club is in
        d = read(ROOT / lg / "season.json")
        year = max(year, d.get("year", 0))
        for tid, t in d.get("teams", {}).items():
            clubs.setdefault(tid, {**t, "cc": COUNTRY.get(lg, "")})
    old = read(OUT).get("clubs", {})
    titles = {i: old[i]["wiki"] if i in old else TITLES.get(i) for i in clubs}
    new = {i: c for i, c in clubs.items() if not titles[i]}
    if new:
        titles.update(find_titles(new, year))
    text = articles(sorted({t for t in titles.values() if t}))
    out, notes = dict(old), []
    for i, c in clubs.items():
        if not titles[i] or not text.get(titles[i]):
            notes.append(f"no article found for {c['name']}")
            continue
        won, was = major(i, text[titles[i]], c["cc"]), old.get(i, {}).get("won")
        if was is not None:
            n, b = {w[1]: w[2] for w in won}, {w[1]: w[2] for w in was}
            if any(n.get(k, 0) < v or n[k] > v + 2 for k, v in b.items()) or any(v > 2 for k, v in n.items() if k not in b):
                notes.append(f"{c['name']}: {b} -> {n} looks wrong; keeping the old list")
                continue
        out[i] = {"wiki": titles[i], "won": won}
    # one winner a season: two clubs claiming the same one means something was misread
    claims = defaultdict(set)
    for i, c in clubs.items():
        for kind, name, count, seasons in out.get(i, {}).get("won", []):
            if count != len(seasons):
                notes.append(f"{c['name']}, {name}: {count} won but {len(seasons)} seasons listed")
            for s in seasons if kind not in ("sc", "cwcup") else []:
                claims[name, s].add(c["name"])
    notes += [f"{name} {s}: claimed by {', '.join(sorted(who))}" for (name, s), who in sorted(claims.items()) if len(who) > 1]
    write(OUT, {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "clubs": out})
    print(f"honours: {len(out)} clubs")
    for n in notes:
        print("  " + n, file=sys.stderr)


if __name__ == "__main__":
    main()
