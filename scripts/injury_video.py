"""Weekly injury video for the top fantasy scorers: captioned slides with a
computer-generated voice (Kokoro). Falls back to a silent video if the voice fails.

Writes data/injury_video.mp4, a poster image and a small info file.
"""
import collections, csv, datetime, hashlib, io, json, subprocess, tempfile, urllib.request

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont

NFLVERSE = "https://github.com/nflverse/nflverse-data/releases/download/"
GAMES = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
W, H, PER_SLIDE, SECONDS, TOP = 720, 900, 4, 6, 75
IR_TOP = 150  # new injured reserve moves are reported further down the list
GREEN, INK, MUTED, WHITE = "#0f3d29", "#14211a", "#5d6a62", "#ffffff"
COLORS = {"Out": "#b3382c", "Doubtful": "#c2571a", "Questionable": "#8a5a00", "Did not practice": "#6b4a9a",
          "Limited in practice": "#3d6a9e", "Injured reserve": "#7c1f18"}
ORDER = ["Out", "Doubtful", "Questionable", "Did not practice", "Limited in practice", "Injured reserve"]
GAME = ("Out", "Doubtful", "Questionable")
PRACTICE = {"Did Not Participate In Practice": "Did not practice", "Limited Participation in Practice": "Limited in practice"}


MODEL_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
MODEL_FILES = {
    "kokoro-v1.0.int8.onnx": "6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb",
    "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
}
VOICE = "af_heart"  # warm female American English voice
TEAMS = dict(ARI="Arizona", ATL="Atlanta", BAL="Baltimore", BUF="Buffalo", CAR="Carolina",
             CHI="Chicago", CIN="Cincinnati", CLE="Cleveland", DAL="Dallas", DEN="Denver",
             DET="Detroit", GB="Green Bay", HOU="Houston", IND="Indianapolis", JAX="Jacksonville",
             KC="Kansas City", LA="Los Angeles Rams", LAC="Los Angeles Chargers", LV="Las Vegas",
             MIA="Miami", MIN="Minnesota", NE="New England", NO="New Orleans", NYG="New York Giants",
             NYJ="New York Jets", PHI="Philadelphia", PIT="Pittsburgh", SEA="Seattle",
             SF="San Francisco", TB="Tampa Bay", TEN="Tennessee", WAS="Washington")
POSITIONS = dict(QB="quarterback", RB="running back", WR="wide receiver", TE="tight end")


def load_voice(folder):
    from kokoro_onnx import Kokoro
    paths = []
    for name, digest in MODEL_FILES.items():
        data = urllib.request.urlopen(MODEL_URL + name, timeout=600).read()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("voice file changed: " + name)
        paths.append(f"{folder}/{name}")
        with open(paths[-1], "wb") as f:
            f.write(data)
    return Kokoro(*paths)


def narrate(slides, scripts, folder):
    """One clip per slide, each as long as its narration, then joined."""
    import soundfile
    voice = load_voice(folder)
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    with open(f"{folder}/list.txt", "w") as playlist:
        for i, text in enumerate(scripts):
            audio, rate = voice.create(text, voice=VOICE, speed=0.98, lang="en-us")
            soundfile.write(f"{folder}/a{i}.wav", audio, rate)
            length = round(len(audio) / rate + 1.0, 1)
            subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-loop", "1", "-framerate", "10",
                            "-i", f"{folder}/s{i:03d}.png", "-i", f"{folder}/a{i}.wav",
                            "-af", "apad", "-t", str(length), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                            "-c:a", "aac", "-b:a", "96k", "-ar", "44100", f"{folder}/c{i}.mp4"], check=True)
            playlist.write(f"file 'c{i}.mp4'\n")
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-i", f"{folder}/list.txt",
                    "-c", "copy", "-movflags", "+faststart", "data/injury_video.mp4"], check=True)


def get(url):
    text = urllib.request.urlopen(url, timeout=120).read().decode("utf-8")
    return list(csv.DictReader(io.StringIO(text)))


def font(size, bold=False):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    try:
        return ImageFont.truetype(name, size)
    except OSError:
        return ImageFont.load_default(size)


def fit(draw, text, size, width, bold=False):
    while size > 16 and draw.textlength(text, font=font(size, bold)) > width:
        size -= 2
    return font(size, bold)


def slide(title, subtitle):
    image = Image.new("RGB", (W, H), "#f3f5f2")
    draw = ImageDraw.Draw(image)
    draw.rectangle([0, 0, W, 150], fill=GREEN)
    draw.text((36, 34), title, font=fit(draw, title, 40, W - 72, True), fill=WHITE)
    draw.text((36, 96), subtitle, font=fit(draw, subtitle, 24, W - 72), fill="#cfe3d6")
    return image, draw


def main():
    today = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=8)
    season = today.year - 1 if today.month < 3 else today.year
    cutoff = today.date().isoformat()
    upcoming = [g for g in get(GAMES)
                if g["season"] == str(season) and not g["result"] and g["gameday"] >= cutoff]
    if not upcoming:
        print("No upcoming games, so no video.")
        return
    week = min(upcoming, key=lambda g: g["gameday"])["week"]

    points = collections.defaultdict(list)
    info = {}
    for r in get(NFLVERSE + f"stats_player/stats_player_week_{season}.csv"):
        if r["season_type"] == "REG" and r["position"] in ("QB", "RB", "WR", "TE"):
            points[r["player_id"]].append(float(r["fantasy_points_ppr"] or 0))
            info[r["player_id"]] = (r["player_display_name"], r["position"], r["team"])
    ppg = {p: sum(v) / len(v) for p, v in points.items() if len(v) >= 4}
    ranked = sorted(ppg, key=ppg.get, reverse=True)
    top = ranked[:TOP]

    status = {}
    last_injury = {}  # most recent injury named for each player this season (for the IR section)
    for r in get(NFLVERSE + f"injuries/injuries_{season}.csv"):
        why = r.get("report_primary_injury") or r.get("practice_primary_injury") or ""
        if why and "not injury related" not in why.lower():
            last_injury[r["gsis_id"]] = why
        if r["week"] != week or r["game_type"] != "REG":
            continue
        if r["report_status"] in GAME:
            status[r["gsis_id"]] = (r["report_status"], r["report_primary_injury"])
        elif r.get("practice_status") in PRACTICE:
            # No game status yet (usually Wednesday-Friday): report practice participation instead.
            why = r.get("practice_primary_injury") or r.get("report_primary_injury") or ""
            if "not injury related" in why.lower():
                continue  # rest days aren't injuries
            status[r["gsis_id"]] = (PRACTICE[r["practice_status"]], why)
    # Injured reserve: announce only players who moved there in the past week.
    codes = ("R01", "R40", "R48")
    history = collections.defaultdict(dict)
    for r in get(NFLVERSE + f"weekly_rosters/roster_weekly_{season}.csv"):
        if r["gsis_id"]:
            history[r["gsis_id"]][int(r["week"])] = r["status_description_abbr"] in codes
    # The newest roster week available, up to the upcoming game week.
    current = min(int(week), max(w for weeks in history.values() for w in weeks))
    held = {}  # players who were already on injured reserve: their own section, with the week they went on
    for pid, weeks in history.items():
        if not any(weeks.values()):
            continue
        before = [w for w in weeks if w < current]
        if weeks.get(current) and before and not weeks[max(before)]:
            status[pid] = ("Injured reserve", status.get(pid, ("", ""))[1] or last_injury.get(pid, ""))
        elif weeks[max(weeks)]:
            status.pop(pid, None)
            since = max(weeks)
            for w in sorted(weeks, reverse=True):  # walk back through the current stint (weeks can be missing)
                if not weeks[w]:
                    break
                since = w
            held[pid] = (since, last_injury.get(pid, ""))

    listed = sorted((p for i, p in enumerate(ranked[:IR_TOP])
                     if p in status and (i < TOP or status[p][0] == "Injured reserve")),
                    key=lambda p: (ORDER.index(status[p][0]), -ppg[p]))
    still = sorted((p for p in ranked[:IR_TOP] if p in held), key=lambda p: -ppg[p])
    date = f"{today:%B} {today.day}, {today.year}"
    # Skip a new video when nothing changed since the last one (keeps the repository small).
    sig = hashlib.sha256(json.dumps([week, [(p, status[p][0], status[p][1]) for p in listed],
                                     [(p, held[p][0]) for p in still]]).encode()).hexdigest()[:16]
    try:
        prev = json.load(open("data/injury_video.json"))
    except (OSError, ValueError):
        prev = {}
    if prev.get("sig") == sig and prev.get("week") == int(week):
        prev["checked"] = date
        with open("data/injury_video.json", "w") as f:
            json.dump(prev, f)
        print("No injury changes since", prev.get("date"), "- keeping that video.")
        return
    slides, scripts = [], []

    image, draw = slide(f"Week {week} injury update", date)
    draw.text((36, 200), "Top fantasy scorers", font=font(44, True), fill=INK)
    counts = collections.Counter(status[p][0] for p in listed)
    for i, name in enumerate(ORDER):
        draw.text((36, 290 + i * 56), ("New to injured reserve" if name == "Injured reserve" else name) + f": {counts[name]}", font=font(32, True), fill=COLORS[name])
    draw.text((36, 290 + len(ORDER) * 56), f"Still on injured reserve: {len(still)}", font=font(32, True), fill=MUTED)
    draw.text((36, 700), f"Top {len(top)} in PPR points per game; IR moves, top {IR_TOP}", font=font(24), fill=MUTED)
    draw.text((36, 740), "Data: nflverse (CC BY 4.0)", font=font(24), fill=MUTED)
    slides.append(image)
    scripts.append(f"Here is your week {week} injury update for the top fantasy scorers. "
                   f"{len(listed)} players to know about"
                   + (f", plus {len(still)} still on injured reserve." if still else "."))

    for start in range(0, len(listed), PER_SLIDE):
        image, draw = slide(f"Week {week} injury update", date)
        lines = []
        for i, pid in enumerate(listed[start:start + PER_SLIDE]):
            y = 180 + i * 175
            name, pos, team = info[pid]
            state, part = status[pid]
            draw.rounded_rectangle([24, y, W - 24, y + 158], radius=16, fill=WHITE)
            draw.rectangle([24, y + 16, 34, y + 142], fill=COLORS[state])
            draw.text((56, y + 14), name, font=fit(draw, name, 38, W - 110, True), fill=INK)
            draw.text((56, y + 66), f"{pos} · {team} · {ppg[pid]:.1f} PPG", font=font(25), fill=MUTED)
            line = state + (f" · {part}" if part else "")
            said = {"Out": "is out", "Doubtful": "is doubtful", "Questionable": "is questionable",
                    "Did not practice": "did not practice", "Limited in practice": "was limited in practice",
                    "Injured reserve": "is on injured reserve"}[state]
            lines.append(f"{name}, {TEAMS.get(team, team)} {POSITIONS[pos]}, {said}.")
            draw.text((56, y + 106), line, font=fit(draw, line, 28, W - 110, True), fill=COLORS[state])
        slides.append(image)
        scripts.append(" ".join(lines))

    # Separate section: players who were already on injured reserve before this week.
    IR_PER = 7
    for start in range(0, len(still), IR_PER):
        image, draw = slide("Still on injured reserve", f"Week {week} · {date}")
        names = []
        for i, pid in enumerate(still[start:start + IR_PER]):
            y = 180 + i * 100
            name, pos, team = info[pid]
            since, part = held[pid]
            draw.rounded_rectangle([24, y, W - 24, y + 88], radius=14, fill=WHITE)
            draw.rectangle([24, y + 12, 32, y + 76], fill=COLORS["Injured reserve"])
            draw.text((50, y + 8), name, font=fit(draw, name, 32, W - 100, True), fill=INK)
            detail = f"{pos} · {team} · {ppg[pid]:.1f} PPG · since Wk {since}" + (f" · {part}" if part else "")
            draw.text((50, y + 50), detail, font=fit(draw, detail, 23, W - 100), fill=MUTED)
            names.append(f"{name}, {TEAMS.get(team, team)} {POSITIONS[pos]}")
        slides.append(image)
        lead = "Still on injured reserve: " if start == 0 else "Also on injured reserve: "
        scripts.append(lead + "; ".join(names) + ".")

    image, draw = slide("Before kickoff", "Statuses can change after this video")
    for i, line in enumerate(["Inactive lists come out", "about 90 minutes before", "each game.",
                              "", "Check your league app", "before lineups lock."]):
        draw.text((36, 270 + i * 70), line, font=font(40, True), fill=INK)
    slides.append(image)
    scripts.append("Inactive lists come out about ninety minutes before each game. "
                   "Check your league app before lineups lock. Good luck!")

    with tempfile.TemporaryDirectory() as folder:
        for i, image in enumerate(slides):
            image.save(f"{folder}/s{i:03d}.png")
        try:
            narrate(slides, scripts, folder)
            voiced = True
        except Exception as error:
            print("::warning::Voice failed, making a silent video:", error)
            voiced = False
            subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
                            "-framerate", f"1/{SECONDS}", "-i", f"{folder}/s%03d.png",
                            "-c:v", "libx264", "-r", "10", "-pix_fmt", "yuv420p",
                            "-movflags", "+faststart", "data/injury_video.mp4"], check=True)
    slides[0].save("data/injury_video.jpg", quality=85)
    with open("data/injury_video.json", "w") as f:
        json.dump({"week": int(week), "date": date, "voice": voiced, "sig": sig, "checked": date,
                   "made": today.strftime("%Y%m%d%H%M%S")}, f)
    print("video: week", week, "players", len(listed), "slides", len(slides), "voice", voiced)


if __name__ == "__main__":
    main()
