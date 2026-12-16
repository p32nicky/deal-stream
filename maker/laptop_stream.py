"""Stand-in streamer for the laptop until the Oracle server exists.

Runs at Windows sign-in (scheduled task "DealStream"). Downloads the newest deal loop from the
public GitHub release, streams it to YouTube on repeat, and switches to the new loop when the
daily build publishes one. Restarts ffmpeg after sleep or network drops. Never prints the key.

Stop it: create a file named STOP next to this script, or end the task in Task Manager.
"""
import json, os, shutil, subprocess, sys, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = "p32nicky/deal-stream"
RELEASE_API = f"https://api.github.com/repos/{REPO}/releases/tags/loop-latest"
WORK = os.path.join(os.path.expanduser("~"), "DealStreamLive")
LOG = os.path.join(WORK, "stream.log")
CHECK_EVERY = 20 * 60  # look for a new loop every 20 minutes
STALE_AFTER = 3.5 * 3600  # GitHub's timer runs late; if no new loop for this long, start a build ourselves


def log(msg):
    os.makedirs(WORK, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")


def stream_key():
    for line in open(os.path.expanduser("~/secrets.env"), encoding="utf-8"):
        if line.startswith("YOUTUBE_STREAM_KEY="):
            return line.split("=", 1)[1].strip()
    sys.exit("YOUTUBE_STREAM_KEY missing from secrets.env")


def latest_asset(name="loop.mp4"):
    """(updated_at, download url) of a file in the loop-latest release."""
    req = urllib.request.Request(RELEASE_API, headers={"User-Agent": "deal-stream-laptop"})
    rel = json.load(urllib.request.urlopen(req, timeout=30))
    a = next(x for x in rel["assets"] if x["name"] == name)
    return a["updated_at"], a["browser_download_url"]


def kick_build_if_stale(stamp, last_kick):
    """Start a build when the release is overdue, and once a day after 5:30 AM a build that also
    uploads the day's videos (GitHub's timer often never fires). upload.py caps uploads per day,
    so a late scheduled run can't double up. Returns the new last_kick time."""
    import datetime as dt
    age = time.time() - dt.datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
    marker = os.path.join(WORK, "upload_kick.txt")
    today = time.strftime("%Y-%m-%d")
    done_today = os.path.exists(marker) and open(marker).read().strip() == today
    want_uploads = time.localtime().tm_hour * 60 + time.localtime().tm_min >= 330 and not done_today
    if not want_uploads and (age < STALE_AFTER or time.time() - last_kick < 3600):
        return last_kick
    gh = shutil.which("gh")
    if not gh:
        log("loop is stale but gh CLI not found")
        return time.time()
    # GitHub keeps only the newest waiting run, so a second dispatch would cancel a queued upload run.
    q = subprocess.run([gh, "run", "list", "-R", REPO, "-w", "daily-loop.yml", "-L", "10", "--json", "status",
                        "-q", '[.[]|select(.status!="completed")]|length'],
                       capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if q.returncode != 0 or q.stdout.strip() != "0":
        log("build wanted, but one is already running or GitHub is unreachable; will recheck")
        return last_kick
    r = subprocess.run([gh, "workflow", "run", "daily-loop.yml", "-R", REPO, "-f", "max=60",
                        "-f", f"uploads={5 if want_uploads else 0}"],
                       capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode == 0 and want_uploads:
        open(marker, "w").write(today)
    log(f"loop {age / 3600:.1f}h old, started a build{' with uploads' if want_uploads else ''}: "
        f"{'ok' if r.returncode == 0 else r.stderr.strip()[:120]}")
    return time.time()


def kick_reddit():
    """GitHub's timer for reddit-post.yml often never fires, so start it from here too. The job itself
    posts only if a subreddit's last video post is 50+ minutes old, so extra runs do nothing."""
    gh = shutil.which("gh")
    if not gh:
        return
    r = subprocess.run([gh, "workflow", "run", "reddit-post.yml", "-R", REPO], capture_output=True, text=True,
                       timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode:
        log("reddit kick failed: " + r.stderr.strip()[:120])


def sync_description():
    """Keep the live broadcast's description on today's numbered list (no-op if already current)."""
    sys.path.insert(0, HERE)
    from creators import load_env
    import set_stream_description
    load_env()
    desc = os.path.join(WORK, "stream_description.txt")
    download(latest_asset("stream_description.txt")[1], desc)
    log("description: " + set_stream_description.update(open(desc, encoding="utf-8").read()))


def download(url, dest):
    tmp = dest + ".part"
    req = urllib.request.Request(url, headers={"User-Agent": "deal-stream-laptop"})
    with urllib.request.urlopen(req, timeout=300) as r, open(tmp, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    os.replace(tmp, dest)


def ffmpeg_exe():
    # Call the real exe, not scoop's shim: killing the shim leaves ffmpeg running, still streaming
    # and holding loop.mp4 open (PermissionError when swapping in the new loop).
    real = os.path.expanduser(r"~\scoop\apps\ffmpeg\current\bin\ffmpeg.exe")
    return real if os.path.exists(real) else (shutil.which("ffmpeg") or "ffmpeg")


def stop(proc):
    if proc and proc.poll() is None:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            proc.wait(15)
        except subprocess.TimeoutExpired:
            pass


def start_ffmpeg(path, key):
    # -c copy: the loop is already encoded stream-ready, so this uses almost no CPU.
    return subprocess.Popen(
        [ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-re", "-stream_loop", "-1", "-i", path,
         "-c", "copy", "-f", "flv", f"rtmp://a.rtmp.youtube.com/live2/{key}"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def broadcast_state():
    """'live', 'ready' (receiving video but stuck on "Preparing stream"), or None."""
    sys.path.insert(0, HERE)
    from creators import load_env
    import set_stream_description
    load_env()
    yt = set_stream_description.youtube()
    states = [b["status"]["lifeCycleStatus"] for st in ("active", "upcoming")
              for b in yt.liveBroadcasts().list(part="status", broadcastStatus=st,
                                                broadcastType="all").execute().get("items", [])]
    return "live" if "live" in states else ("ready" if "ready" in states else None)


def main():
    os.makedirs(WORK, exist_ok=True)
    key = stream_key()
    current = os.path.join(WORK, "loop.mp4")
    have, proc, last_check = None, None, 0
    last_watch, stuck, last_kick, seen_live = 0, 0, 0, False
    missing, last_create = 0, 0
    log("started")
    while not os.path.exists(os.path.join(HERE, "STOP")):
        if time.time() - last_check > CHECK_EVERY or not os.path.exists(current):
            last_check = time.time()
            try:
                stamp, url = latest_asset()
                last_kick = kick_build_if_stale(stamp, last_kick)
                if stamp != have or not os.path.exists(current):
                    nxt = os.path.join(WORK, "next.mp4")
                    download(url, nxt)
                    # strip any x264 filler data: YouTube sits on "Preparing" forever when it is present
                    fixed = nxt + ".fix.mp4"
                    if subprocess.run([ffmpeg_exe(), "-v", "error", "-y", "-i", nxt, "-c", "copy",
                                       "-bsf:v", "filter_units=remove_types=12", fixed],
                                      creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode == 0:
                        os.replace(fixed, nxt)
                    if proc:
                        stop(proc); proc = None
                    os.replace(nxt, current)
                    have = stamp
                    log(f"new loop {stamp}")
            except Exception as e:  # offline / asleep: keep streaming what we have
                log(f"check failed: {type(e).__name__}")
            try:
                kick_reddit()
            except Exception as e:
                log(f"reddit kick failed: {type(e).__name__}")
            try:
                sync_description()
            except Exception as e:
                log(f"description failed: {type(e).__name__} {str(e)[:120]}")
        if os.path.exists(current) and (proc is None or proc.poll() is not None):
            if proc is not None:
                log(f"ffmpeg exited {proc.returncode}, restarting")
                time.sleep(15)
            proc = start_ffmpeg(current, key)
            seen_live, last_watch = False, time.time()
            log("streaming")
        # YouTube sometimes sits on "Preparing stream" after a new broadcast starts; a reconnect fixes it.
        # API quota is shared with the daily uploads: poll every 90s only until live, then every 30 min.
        if proc and proc.poll() is None and time.time() - last_watch > (1800 if seen_live else 90):
            last_watch = time.time()
            try:
                state = broadcast_state()
                stuck = stuck + 1 if state == "ready" else 0
                missing = missing + 1 if state is None else 0
                if missing >= 2 and time.time() - last_create > 3600:
                    # YouTube didn't open a broadcast for our key (happens after the laptop sleeps): make one
                    import set_stream_description
                    vid = set_stream_description.create_broadcast(
                        open(os.path.join(WORK, "stream_description.txt"), encoding="utf-8").read())
                    log(f"no broadcast, created https://youtu.be/{vid}; reconnecting")
                    last_create, missing = time.time(), 0
                    stop(proc); proc = None
                    time.sleep(25)  # YouTube only auto-starts a broadcast if it sees the video stop first
                    continue
                if state == "live" and not seen_live:  # new broadcast (after sleep/power-off): set description now
                    sync_description()
                seen_live = state == "live"
                if stuck >= 2:
                    log("broadcast stuck on Preparing, reconnecting")
                    stop(proc); proc = None
                    time.sleep(25)  # YouTube only auto-starts a broadcast if it sees the video stop first
                    stuck = 0
                    continue
            except Exception as e:
                log(f"watch failed: {type(e).__name__}")
        time.sleep(10)
    stop(proc)
    log("stopped (STOP file)")


if __name__ == "__main__":
    main()
