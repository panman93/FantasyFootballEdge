"""Decide whether to make the injury video now: about one hour before a kickoff,
and once a day at 3 PM Pacific.

Runs every 15 minutes from the workflow. Finds the next kickoff time in the
nflverse schedule (times are US Eastern). If a kickoff is within the next
75 minutes and that kickoff slot hasn't been handled yet, it records the slot
in data/injury_video_slot.txt and tells the workflow to go ahead. Several games
starting at the same time share one slot, so they get one video.
"""
import csv, datetime, io, os, urllib.request
from zoneinfo import ZoneInfo

GAMES = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
SLOT_FILE = "data/injury_video_slot.txt"
LEAD = datetime.timedelta(minutes=75)


def output(run, slot=""):
    print("run:", run, slot)
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a") as f:
            f.write(f"run={'true' if run else 'false'}\n")


def main():
    now = datetime.datetime.now(datetime.timezone.utc)
    with urllib.request.urlopen(GAMES, timeout=60) as r:
        rows = list(csv.DictReader(io.TextIOWrapper(r, encoding="utf-8")))
    east = ZoneInfo("America/New_York")
    kickoffs = set()
    for g in rows:
        if g.get("result") or not g.get("gameday") or not g.get("gametime"):
            continue
        try:
            t = datetime.datetime.strptime(g["gameday"] + " " + g["gametime"], "%Y-%m-%d %H:%M").replace(tzinfo=east)
        except ValueError:
            continue
        if now < t <= now + LEAD:
            kickoffs.add(t)
    slots = []
    if kickoffs:
        slots.append(min(kickoffs).astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"))
    # Daily update at 3 PM Pacific. The window allows for GitHub starting scheduled runs late;
    # the slot file makes sure it runs only once that day.
    la = now.astimezone(ZoneInfo("America/Los_Angeles"))
    if la.hour == 15 and la.minute < 50:
        slots.append("daily-3pm-" + la.date().isoformat())
    try:
        done = open(SLOT_FILE).read().split()
    except FileNotFoundError:
        done = []
    todo = [s for s in slots if s not in done]
    if not todo:
        return output(False, " ".join(slots) + " already done" if slots else "")
    slot = todo[0]
    with open(SLOT_FILE, "w") as f:
        f.write("\n".join((done + todo)[-40:]) + "\n")
    output(True, slot)


if __name__ == "__main__":
    main()
