"""Weekly injury video for the top fantasy scorers (silent, captioned slides).

Writes data/injury_video.mp4, a poster image and a small info file.
"""
import collections, csv, datetime, io, json, subprocess, tempfile, urllib.request

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont

NFLVERSE = "https://github.com/nflverse/nflverse-data/releases/download/"
GAMES = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
W, H, PER_SLIDE, SECONDS, TOP = 720, 900, 4, 6, 75
GREEN, INK, MUTED, WHITE = "#0f3d29", "#14211a", "#5d6a62", "#ffffff"
COLORS = {"Out": "#b3382c", "Doubtful": "#c2571a", "Questionable": "#8a5a00", "Injured reserve": "#7c1f18"}
ORDER = ["Out", "Doubtful", "Questionable", "Injured reserve"]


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
    top = sorted(ppg, key=ppg.get, reverse=True)[:TOP]

    status = {}
    for r in get(NFLVERSE + f"injuries/injuries_{season}.csv"):
        if r["week"] == week and r["game_type"] == "REG" and r["report_status"] in ORDER:
            status[r["gsis_id"]] = (r["report_status"], r["report_primary_injury"])
    latest = {}
    for r in get(NFLVERSE + f"weekly_rosters/roster_weekly_{season}.csv"):
        if r["gsis_id"] and int(r["week"]) >= int(latest.get(r["gsis_id"], {"week": 0})["week"]):
            latest[r["gsis_id"]] = r
    for pid, r in latest.items():
        if r["status_description_abbr"] in ("R01", "R40", "R48"):
            status[pid] = ("Injured reserve", status.get(pid, ("", ""))[1])

    listed = sorted((p for p in top if p in status),
                    key=lambda p: (status[p][0] == "Injured reserve", -ppg[p]))
    date = f"{today:%B} {today.day}, {today.year}"
    slides = []

    image, draw = slide(f"Week {week} injury update", date)
    draw.text((36, 250), "Top fantasy scorers", font=font(44, True), fill=INK)
    counts = collections.Counter(status[p][0] for p in listed)
    for i, name in enumerate(ORDER):
        draw.text((36, 350 + i * 70), f"{name}: {counts[name]}", font=font(36, True), fill=COLORS[name])
    draw.text((36, 700), f"Among the top {len(top)} by PPR points per game", font=font(24), fill=MUTED)
    draw.text((36, 740), "Data: nflverse (CC BY 4.0)", font=font(24), fill=MUTED)
    slides.append(image)

    for start in range(0, len(listed), PER_SLIDE):
        image, draw = slide(f"Week {week} injury update", date)
        for i, pid in enumerate(listed[start:start + PER_SLIDE]):
            y = 180 + i * 175
            name, pos, team = info[pid]
            state, part = status[pid]
            draw.rounded_rectangle([24, y, W - 24, y + 158], radius=16, fill=WHITE)
            draw.rectangle([24, y + 16, 34, y + 142], fill=COLORS[state])
            draw.text((56, y + 14), name, font=fit(draw, name, 38, W - 110, True), fill=INK)
            draw.text((56, y + 66), f"{pos} · {team} · {ppg[pid]:.1f} PPG", font=font(25), fill=MUTED)
            line = state + (f" · {part}" if part else "")
            draw.text((56, y + 106), line, font=fit(draw, line, 28, W - 110, True), fill=COLORS[state])
        slides.append(image)

    image, draw = slide("Before kickoff", "Statuses can change after this video")
    for i, line in enumerate(["Inactive lists come out", "about 90 minutes before", "each game.",
                              "", "Check your league app", "before lineups lock."]):
        draw.text((36, 270 + i * 70), line, font=font(40, True), fill=INK)
    slides.append(image)

    with tempfile.TemporaryDirectory() as folder:
        for i, image in enumerate(slides):
            image.save(f"{folder}/s{i:03d}.png")
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error",
                        "-framerate", f"1/{SECONDS}", "-i", f"{folder}/s%03d.png",
                        "-c:v", "libx264", "-r", "10", "-pix_fmt", "yuv420p",
                        "-movflags", "+faststart", "data/injury_video.mp4"], check=True)
    slides[0].save("data/injury_video.jpg", quality=85)
    with open("data/injury_video.json", "w") as f:
        json.dump({"week": int(week), "date": date}, f)
    print("video: week", week, "players", len(listed), "slides", len(slides))


if __name__ == "__main__":
    main()
