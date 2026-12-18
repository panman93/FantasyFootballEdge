"""Current injury list for the Players page. Writes data/injury_report.json.

Who counts as injured (QB, RB, WR, TE, K with at least one game this season):
  - on injured reserve or PUP (latest weekly roster), with the week they went on
  - an official game status this week (Out, Doubtful, Questionable)
  - otherwise, missed or limited in practice this week because of an injury (rest days skipped)
Source: nflverse (CC BY 4.0).
"""
import collections, csv, datetime, io, json, urllib.request

BASE = "https://github.com/nflverse/nflverse-data/releases/download/"
GAMES = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
POS = ("QB", "RB", "WR", "TE", "K")
GAME = ("Out", "Doubtful", "Questionable")
PRACTICE = {"Did Not Participate In Practice": "Did not practice",
            "Limited Participation in Practice": "Limited in practice",
            "Full Participation in Practice": "Full practice"}
IR = {"R01": "Injured reserve", "R40": "Injured reserve", "R48": "IR, designated to return", "R04": "PUP list"}


def get(url):
    text = urllib.request.urlopen(url, timeout=120).read().decode("utf-8")
    return list(csv.DictReader(io.StringIO(text)))


def main():
    today = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=8)
    season = today.year - 1 if today.month < 3 else today.year
    cutoff = today.date().isoformat()
    games = [g for g in get(GAMES) if g["season"] == str(season) and g["game_type"] == "REG"]
    upcoming = [g for g in games if not g["result"] and g["gameday"] >= cutoff]
    week = int(min(upcoming, key=lambda g: g["gameday"])["week"]) if upcoming else max(int(g["week"]) for g in games)
    nxt = {}
    for g in sorted(upcoming, key=lambda g: g["gameday"]):
        if int(g["week"]) == week:
            nxt.setdefault(g["home_team"], ("vs " + g["away_team"], g["gameday"]))
            nxt.setdefault(g["away_team"], ("@ " + g["home_team"], g["gameday"]))

    pts, info = collections.defaultdict(list), {}
    for r in get(BASE + f"stats_player/stats_player_week_{season}.csv"):
        if r["season_type"] == "REG" and r["position"] in POS:
            pts[r["player_id"]].append(float(r["fantasy_points_ppr"] or 0))
            info[r["player_id"]] = [r["player_display_name"], r["position"], r["team"]]

    report, last_injury = {}, {}
    for r in sorted(get(BASE + f"injuries/injuries_{season}.csv"), key=lambda r: (int(r["week"]), r.get("date_modified") or "")):
        if r["game_type"] != "REG":
            continue
        why = r.get("report_primary_injury") or r.get("practice_primary_injury") or ""
        if why and "not injury related" not in why.lower():
            last_injury[r["gsis_id"]] = why
        if int(r["week"]) == week:
            report[r["gsis_id"]] = r

    history, team_now = collections.defaultdict(dict), {}
    for r in get(BASE + f"weekly_rosters/roster_weekly_{season}.csv"):
        if r["gsis_id"]:
            history[r["gsis_id"]][int(r["week"])] = r["status_description_abbr"]
            if int(r["week"]) >= team_now.get(r["gsis_id"], (0, ""))[0]:
                team_now[r["gsis_id"]] = (int(r["week"]), r["team"])

    out = []
    for pid, (name, pos, team) in info.items():
        team = team_now.get(pid, (0, team))[1] or team
        weeks = history.get(pid, {})
        code = weeks[max(weeks)] if weeks else ""
        row = report.get(pid)
        why = ""
        practice = PRACTICE.get((row or {}).get("practice_status"), "")
        if code in IR:
            status = IR[code]
            since = max(weeks)
            for w in sorted(weeks, reverse=True):
                if weeks[w] not in IR:
                    break
                since = w
            why = last_injury.get(pid, "")
        else:
            since = None
            if not row:
                continue
            why = row.get("report_primary_injury") or row.get("practice_primary_injury") or ""
            if row["report_status"] in GAME:
                status = row["report_status"]
            elif practice in ("Did not practice", "Limited in practice") and "not injury related" not in why.lower():
                status = practice
            else:
                continue
        g = len(pts[pid])
        opp = nxt.get(team)
        out.append({"id": pid, "n": name, "p": pos, "t": team, "st": status, "inj": why, "pr": practice,
                    "since": since, "g": g, "ppg": round(sum(pts[pid]) / g, 1), "opp": opp[0] if opp else "",
                    "day": opp[1] if opp else ""})
    out.sort(key=lambda r: -r["ppg"])
    with open("data/injury_report.json", "w") as f:
        json.dump({"season": season, "week": week, "updated": today.strftime("%b %-d, %-I:%M %p") + " PT",
                   "players": out}, f, separators=(",", ":"))
    print("injury report: week", week, "players", len(out), collections.Counter(r["st"] for r in out))


if __name__ == "__main__":
    main()
