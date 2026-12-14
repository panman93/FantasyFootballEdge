"""Add college stats to the 2027 draft prospect list.

Reads data/draft_2027_board.json, pulls season stats from CollegeFootballData.com
(needs a free API key in the CFBD_KEY secret) and writes data/draft_2027.json.
Without a key it does nothing, and the site shows the board without stats.
"""
import json, os, re, sys, time, urllib.parse, urllib.request
from datetime import datetime, timezone

KEY = re.sub(r"(?i)^bearer\s+", "", os.environ.get("CFBD_KEY", "").strip()).strip().strip("'\"").strip()
BASE = "https://api.collegefootballdata.com"
BOARD = "data/draft_2027_board.json"
OUT = "data/draft_2027.json"
YEARS = [2023, 2024, 2025, 2026]          # college careers for the 2027 class
CATS = ["passing", "rushing", "receiving"]
calls = 0


def get(path, **params):
    global calls
    url = BASE + path + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + KEY, "Accept": "application/json"})
    for attempt in range(3):
        try:
            calls += 1
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                sys.exit("CollegeFootballData rejected the key (HTTP %d). The saved key is %d characters long. Re-copy it from the CollegeFootballData email and save it again as CFBD_KEY." % (e.code, len(KEY)))
            if e.code == 429 or e.code >= 500:
                time.sleep(5 * (attempt + 1)); continue
            raise
        except urllib.error.URLError:
            time.sleep(5 * (attempt + 1))
    raise RuntimeError("Could not reach CollegeFootballData for " + path)


def norm(s):
    s = s.lower().replace("’", "'")
    s = re.sub(r"[^a-z0-9 ]", "", s.replace("-", " "))
    return " ".join(w for w in s.split() if w not in ("jr", "sr", "ii", "iii", "iv", "v"))


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def main():
    if not KEY:
        print("No CFBD_KEY secret yet; skipping college stats.")
        return
    board = json.load(open(BOARD, encoding="utf-8"))
    old = {}
    if os.path.exists(OUT):
        for p in json.load(open(OUT, encoding="utf-8")).get("players", []):
            old[p["name"]] = p

    # player season stats: {(year, playerId): {"team":..., "name":..., "passing": {...}, ...}}
    stats, by_team_name = {}, {}
    for y in YEARS:
        for cat in CATS:
            for r in get("/stats/player/season", year=y, category=cat):
                pid = str(r.get("playerId") or "")
                if not pid:
                    continue
                e = stats.setdefault((y, pid), {"team": r.get("team"), "name": r.get("player", "")})
                e.setdefault(cat, {})[r.get("statType")] = num(r.get("stat"))
                if y == YEARS[-1]:
                    by_team_name.setdefault((r.get("team"), norm(r.get("player", ""))), set()).add(pid)
    teams = {}
    for y in YEARS:
        for r in get("/stats/season", year=y):
            teams.setdefault((y, r.get("team")), {})[r.get("statName")] = num(r.get("statValue"))

    def find(p):
        n = norm(p["name"])
        hit = by_team_name.get((p["school"], n))
        if hit:
            return sorted(hit)[0]
        # fallback: same school, same last name and first initial
        last, first = n.split()[-1], n[:1]
        cands = [pid for (t, nn), ids in by_team_name.items() if t == p["school"] and nn.split() and nn.split()[-1] == last and nn[:1] == first for pid in ids]
        return cands[0] if len(set(cands)) == 1 else None

    # roster details (height, weight, class) for schools with players not cached yet
    need = {p["school"] for p in board["players"] if not (old.get(p["name"], {}).get("ht"))}
    roster = {}
    for t in sorted(need):
        try:
            for r in get("/roster", team=t, year=YEARS[-1]):
                roster[(t, norm("%s %s" % (r.get("firstName", ""), r.get("lastName", ""))))] = r
        except RuntimeError:
            pass

    out = []
    for p in board["players"]:
        q = dict(p)
        prev = old.get(p["name"], {})
        for k in ("ht", "wt", "cls"):
            if prev.get(k):
                q[k] = prev[k]
        r = roster.get((p["school"], norm(p["name"])))
        if r:
            q["ht"], q["wt"], q["cls"] = r.get("height"), r.get("weight"), r.get("year")
        pid = find(p)
        q["cfbd_id"] = pid
        seasons = []
        if pid:
            for y in YEARS:
                e = stats.get((y, pid))
                if not e:
                    continue
                tm = teams.get((y, e["team"]), {})
                seasons.append({
                    "y": y, "team": e["team"], "tg": tm.get("games"),
                    "pass": e.get("passing", {}), "rush": e.get("rushing", {}), "rec": e.get("receiving", {}),
                    "team_pass_yds": tm.get("netPassingYards"), "team_pass_td": tm.get("passingTDs"),
                    "team_rush_yds": tm.get("rushingYards"), "team_rush_td": tm.get("rushingTDs"),
                })
        q["seasons"] = seasons
        out.append(q)

    found = sum(1 for q in out if q["cfbd_id"])
    res = {"draft": board["draft"], "sources": board["sources"], "players": out,
           "stats_source": "CollegeFootballData.com", "updated": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
           "matched": found}
    json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    missing = [q["name"] + " (" + q["school"] + ")" for q in out if not q["cfbd_id"]]
    print("Matched %d of %d prospects using %d API calls." % (found, len(out), calls))
    if missing:
        print("No college stats found for: " + ", ".join(missing))


if __name__ == "__main__":
    main()
