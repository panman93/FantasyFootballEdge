"""Save a compact Sleeper player list (Sleeper ID -> nflverse ID, name, position, team).

Sleeper asks apps to download its full player file at most once a day, so the site
uses this small copy instead of downloading 5+ MB in every visitor's browser.
"""
import json, urllib.request

URL = "https://api.sleeper.app/v1/players/nfl"
req = urllib.request.Request(URL, headers={"User-Agent": "FantasyFootballEdge (GitHub Actions)"})
with urllib.request.urlopen(req, timeout=120) as r:
    players = json.load(r)
out = {}
for sid, p in players.items():
    pos = p.get("position")
    if pos not in ("QB", "RB", "WR", "TE", "K"):
        continue
    if not (p.get("team") or p.get("gsis_id")):
        continue
    name = p.get("full_name") or " ".join(x for x in (p.get("first_name"), p.get("last_name")) if x)
    out[sid] = [(p.get("gsis_id") or "").strip(), name, pos, p.get("team") or ""]
if len(out) < 500:
    raise SystemExit("Sleeper player list looks too small (%d); not saving." % len(out))
with open("data/sleeper_players.json", "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
print("Saved", len(out), "Sleeper players")
