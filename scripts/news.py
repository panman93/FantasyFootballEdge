"""Breaking news for the top 150 fantasy players.

Reads public news feeds (headline, short summary and link back to the source),
keeps items that mention one of the top 150 players by PPR points this season,
and writes news.json (newest first, last 4 days). Run every 15 minutes by
.github/workflows/news.yml, which stores the file on the `news` branch.
"""
import csv, html, json, os, re, sys, time, unicodedata, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

OUT = sys.argv[1] if len(sys.argv) > 1 else "news.json"
PREV = sys.argv[2] if len(sys.argv) > 2 else None
KEEP_DAYS = 4
MAX_ITEMS = 400
UA = {"User-Agent": "FantasyFootballEdge news reader (personal site; links to sources)"}

FEEDS = [  # (source name, url, kind)
    ("ESPN", "https://site.api.espn.com/apis/site/v2/sports/football/nfl/news?limit=100", "espn"),
    ("Yahoo Sports", "https://sports.yahoo.com/nfl/rss", "rss"),
    ("CBS Sports", "https://www.cbssports.com/rss/headlines/nfl/", "rss"),
    ("ProFootballTalk", "https://www.nbcsports.com/profootballtalk.rss", "rss"),
    ("RotoWire", "https://www.rotowire.com/rss/news.php?sport=NFL", "rss"),
]
INJ = re.compile(r"\b(injur\w*|out for|ruled out|questionable|doubtful|IR\b|injured reserve|concussion|hamstring|ankle|knee|"
                 r"groin|calf|shoulder|surgery|sprain|strain|torn|activated|designated to return|limited|did not practice|DNP|returns? to practice|"
                 r"sits? out|sat out|miss(es|ed)? (practice|time|the game|week)|absent|not practicing|day off|rest day|practice report|full participant|"
                 r"game-time decision|sidelined|day-to-day|week-to-week|upgraded|downgraded|inactive|reserve list|placed on|out (vs|against|for)|status for)", re.I)


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"['’`.]", "", s)
    return " " + re.sub(r"[^a-z0-9]+", " ", s).strip() + " "


def core(n):
    return re.sub(r" (jr|sr|ii|iii|iv|v) $", " ", norm(n))


def text(s, limit=None):
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    s = re.sub(r"\s+", " ", s).strip()
    if limit and len(s) > limit:
        s = s[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return s


def when(s):
    if not s:
        return None
    for f in (parsedate_to_datetime, lambda x: datetime.fromisoformat(x.replace("Z", "+00:00"))):
        try:
            d = f(s)
            return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
        except Exception:
            pass
    return None


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def top_players(n=150):
    tot, info = {}, {}
    rows = list(csv.DictReader(open("data/player_stats.csv", encoding="utf-8")))
    season = max(int(r["season"]) for r in rows if r.get("season"))
    for r in rows:
        if int(r["season"]) != season or r.get("season_type", "REG") != "REG" or r.get("position") not in ("QB", "RB", "WR", "TE"):
            continue
        name = r.get("player_display_name") or r.get("player_name")
        tot[name] = tot.get(name, 0) + float(r.get("fantasy_points_ppr") or 0)
        info[name] = (r["position"], r.get("recent_team") or r.get("team") or "")
    top = sorted(tot, key=lambda k: -tot[k])[:n]
    return [{"n": k, "p": info[k][0], "t": info[k][1], "rank": i + 1} for i, k in enumerate(top)]


def read_feed(src, url, kind):
    raw = get(url)
    items = []
    if kind == "espn":
        for a in json.loads(raw).get("articles", []):
            link = ((a.get("links") or {}).get("web") or {}).get("href")
            ath = [c.get("description", "") for c in a.get("categories", []) if c.get("type") == "athlete"]
            items.append({"title": a.get("headline", ""), "summary": a.get("description", ""), "link": link,
                          "time": a.get("published") or a.get("lastModified"), "athletes": ath, "src": src})
        return items
    root = ET.fromstring(raw)
    ns = {"a": "http://www.w3.org/2005/Atom"}
    for it in root.iter("item"):
        items.append({"title": it.findtext("title", ""), "summary": it.findtext("description", ""), "link": it.findtext("link", ""),
                      "time": it.findtext("pubDate") or it.findtext("{http://purl.org/dc/elements/1.1/}date"), "athletes": [], "src": src})
    for it in root.iter("{http://www.w3.org/2005/Atom}entry"):
        ln = it.find("a:link", ns)
        items.append({"title": it.findtext("a:title", "", ns), "summary": it.findtext("a:summary", "", ns) or it.findtext("a:content", "", ns),
                      "link": ln.get("href") if ln is not None else "", "time": it.findtext("a:updated", "", ns) or it.findtext("a:published", "", ns),
                      "athletes": [], "src": src})
    return items


def main():
    players = top_players()
    keys = [(core(p["n"]), p) for p in players]
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=KEEP_DAYS)
    old = []
    if PREV and os.path.exists(PREV):
        try:
            old = json.load(open(PREV, encoding="utf-8")).get("items", [])
        except ValueError:
            old = []
    seen = {i["id"] for i in old}
    seen_t = {norm(i["title"]) for i in old}  # same story from two outlets
    new, status = [], []
    for src, url, kind in FEEDS:
        try:
            items = read_feed(src, url, kind)
            status.append({"src": src, "ok": True, "n": len(items)})
        except Exception as e:  # a feed being down should never stop the others
            status.append({"src": src, "ok": False, "err": str(e)[:120]})
            continue
        for it in items:
            title, summ = text(it["title"]), text(it["summary"], 260)
            if not title or not it.get("link"):
                continue
            hay = norm(title + " " + summ + " " + " ".join(it["athletes"]))
            hit = [p for k, p in keys if k in hay]
            if not hit:
                continue
            t = when(it["time"]) or now
            if t < cutoff:
                continue
            iid = re.sub(r"[?#].*$", "", it["link"].strip())
            if iid in seen or norm(title) in seen_t:
                continue
            seen.add(iid)
            seen_t.add(norm(title))
            new.append({"id": iid, "title": title, "summary": summ, "link": it["link"].strip(), "src": it["src"],
                        "time": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "inj": bool(INJ.search(title + " " + summ)),
                        "players": [{"n": p["n"], "p": p["p"], "t": p["t"], "rank": p["rank"]} for p in hit[:4]]})
    allitems = [i for i in new + old if (when(i["time"]) or now) >= cutoff]
    allitems.sort(key=lambda i: i["time"], reverse=True)
    allitems = allitems[:MAX_ITEMS]
    out = {"updated": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "players": len(players), "sources": status, "items": allitems}
    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print("New items:", len(new), "| total kept:", len(allitems))
    for s in status:
        print(" ", s["src"], "ok" if s["ok"] else "FAILED: " + s.get("err", ""), s.get("n", ""))
    if not any(s["ok"] for s in status):
        sys.exit("Every news feed failed.")


if __name__ == "__main__":
    main()
