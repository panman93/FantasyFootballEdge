"""Hourly injury status from Tank01 (RapidAPI). Writes data/live.csv.

Does nothing without a key. On any failure it removes data/live.csv, so the site
falls back to nflverse instead of showing old news.
"""
import csv, io, json, os, sys, urllib.request

HOST = "tank01-nfl-live-in-game-real-time-statistics-nfl.p.rapidapi.com"
OUT = "data/live.csv"
ROSTERS = "https://github.com/nflverse/nflverse-data/releases/download/weekly_rosters/roster_weekly_{}.csv"
TAGS = {"questionable": "Questionable", "doubtful": "Doubtful", "out": "Out",
        "injured reserve": "IR", "ir": "IR", "physically unable to perform": "PUP",
        "pup": "PUP", "suspended": "SUS", "suspension": "SUS"}


def fetch(url, headers=None):
    req = urllib.request.Request(url, headers=headers or {})
    return urllib.request.urlopen(req, timeout=120).read().decode("utf-8")


def rows_from(payload, ids):
    players = payload.get("body")
    if not isinstance(players, list) or len(players) < 500:
        raise ValueError("unexpected response: no full player list")
    if not any(isinstance(p.get("injury"), dict) for p in players):
        raise ValueError("unexpected response: no injury fields; keys=%s" % sorted(players[0]))
    rows, unknown = [], set()
    for p in players:
        text = str((p.get("injury") or {}).get("designation") or "").strip()
        if not text:
            continue
        tag = TAGS.get(text.lower())
        pid = ids.get(str(p.get("espnID") or ""))
        if not tag:
            unknown.add(text)
        elif pid:
            rows.append((pid, tag))
    if unknown:
        print("Unrecognized designations:", sorted(unknown))
    return sorted(set(rows))


def main(season):
    key = os.environ.get("TANK01_KEY", "").strip()
    if not key:
        print("No TANK01_KEY secret yet, skipping.")
        return
    try:
        ids = {r["espn_id"]: r["gsis_id"]
               for r in csv.DictReader(io.StringIO(fetch(ROSTERS.format(season))))
               if r["espn_id"] and r["gsis_id"]}
        payload = json.loads(fetch("https://%s/getNFLPlayerList" % HOST,
                                   {"x-rapidapi-key": key, "x-rapidapi-host": HOST}))
        rows = rows_from(payload, ids)
        with open(OUT, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["player_id", "status"])
            w.writerows(rows)
        print("live.csv", len(rows))
    except Exception as error:
        if os.path.exists(OUT):
            os.remove(OUT)
        print("::error::Live injury feed failed:", error)
        sys.exit(1)


if __name__ == "__main__":
    import datetime
    now = datetime.datetime.now(datetime.timezone.utc)
    main(now.year - 1 if now.month < 3 else now.year)
