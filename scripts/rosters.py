"""Build data/rosters.json: every NFL team's roster, grouped by position, with depth chart order.

Sources (nflverse, CC BY 4.0): the season roster file (team, position, jersey, status,
size, experience, college) and the newest daily depth chart snapshot.
Run once a day by the daily data job.
"""
import csv, io, json, sys, urllib.request
from datetime import date, datetime, timezone

BASE = "https://github.com/nflverse/nflverse-data/releases/download/"


def fetch(path):
    with urllib.request.urlopen(BASE + path, timeout=120) as r:
        return list(csv.DictReader(io.TextIOWrapper(r, encoding="utf-8")))


STATUS = {"ACT": "Active", "DEV": "Practice squad", "INA": "Inactive"}
RESERVE = {"R01": "Injured reserve", "R48": "IR (return designation)", "R02": "PUP", "R04": "Non-football injury",
           "R03": "Suspended", "R05": "Exempt", "R06": "Left squad", "R27": "Non-football illness", "R23": "Did not report"}
GROUP = {"QB": "QB", "RB": "RB", "FB": "RB", "WR": "WR", "TE": "TE", "OL": "OL", "T": "OL", "G": "OL", "C": "OL",
         "DL": "DL", "DE": "DL", "DT": "DL", "NT": "DL", "LB": "LB", "OLB": "LB", "ILB": "LB", "MLB": "LB",
         "DB": "DB", "CB": "DB", "S": "DB", "FS": "DB", "SS": "DB", "K": "ST", "P": "ST", "LS": "ST"}


def main():
    season = int(sys.argv[1]) if len(sys.argv) > 1 else (date.today().year if date.today().month >= 3 else date.today().year - 1)
    roster = fetch(f"rosters/roster_{season}.csv")
    depth = fetch(f"depth_charts/depth_charts_{season}.csv")
    latest = max((r["dt"] for r in depth), default="")
    slot_group = {"QB": "QB", "RB": "RB", "FB": "RB", "WR": "WR", "TE": "TE"}
    for a in ("LT", "LG", "C", "RG", "RT", "T", "G", "OL"):
        slot_group[a] = "OL"
    for a in ("LDE", "RDE", "LDT", "RDT", "NT", "DE", "DT", "DL"):
        slot_group[a] = "DL"
    for a in ("LOLB", "ROLB", "LILB", "RILB", "MLB", "WLB", "SLB", "OLB", "ILB", "LB"):
        slot_group[a] = "LB"
    for a in ("LCB", "RCB", "NB", "CB", "SS", "FS", "S", "DB"):
        slot_group[a] = "DB"
    for a in ("PK", "K", "P", "LS", "H", "PR", "KR"):
        slot_group[a] = "ST"
    best = {}
    for r in depth:
        if r["dt"] != latest or not r.get("gsis_id"):
            continue
        try:
            rank = int(r["pos_rank"])
        except ValueError:
            continue
        k = (r["team"], r["gsis_id"], slot_group.get(r["pos_abb"], "ST"))
        if k not in best or rank < best[k][1]:
            best[k] = (r["pos_abb"], rank)
    teams = {}
    for r in roster:
        st = r["status"]
        if st not in ("ACT", "DEV", "RES", "INA"):
            continue  # cut, retired, traded away
        label = STATUS.get(st) or RESERVE.get(r.get("status_description_abbr", ""), "Reserve")
        grp = GROUP.get(r["position"]) or GROUP.get(r.get("depth_chart_position", ""), "")
        if not grp:
            continue
        age = None
        if r.get("birth_date"):
            try:
                b = date.fromisoformat(r["birth_date"][:10])
                t = date.today()
                age = t.year - b.year - ((t.month, t.day) < (b.month, b.day))
            except ValueError:
                pass
        dp = best.get((r["team"], r["gsis_id"], grp))
        teams.setdefault(r["team"], []).append([
            r["full_name"], grp, r.get("depth_chart_position") or r["position"], r.get("jersey_number", ""), label,
            dp[0] if dp else "", dp[1] if dp else None, r.get("height", ""), r.get("weight", ""), age,
            r.get("years_exp", ""), (r.get("college") or "").split(";")[0].strip(), r["gsis_id"]])
    if len(teams) < 30:
        raise SystemExit("Roster file looks incomplete (%d teams); not saving." % len(teams))
    out = {"season": season, "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "depth_as_of": latest,
           "fields": ["name", "group", "pos", "jersey", "status", "depth_pos", "depth_rank", "ht", "wt", "age", "exp", "college", "id"],
           "teams": teams}
    with open("data/rosters.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print("Saved rosters for", len(teams), "teams,", sum(len(v) for v in teams.values()), "players; depth chart as of", latest)


if __name__ == "__main__":
    main()
