"""Tours Explorer streamer for the laptop (later the Oracle server). Separate from the Amazon deal stream.

Plays every clip in the "tours-library" release back to back, forever. Downloads only clips it doesn't have.
Windows task "ToursStream" starts it at sign-in. Stop it: create a file named STOP next to this script.
"""
import datetime as dt, json, os, shutil, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "maker"))
import laptop_stream as ls
import yt

REPO = ls.REPO
ls.WORK = WORK = os.path.join(os.path.expanduser("~"), "ToursStreamLive")
ls.LOG = os.path.join(WORK, "stream.log")
ls.RELEASE_API = f"https://api.github.com/repos/{REPO}/releases/tags/tours-library"
CLIPS = os.path.join(WORK, "clips")
LIST = os.path.join(WORK, "list.txt")
DESC = os.path.join(WORK, "stream_description.txt")
CHECK_EVERY = 20 * 60
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
log = ls.log


def age_hours(stamp):
    return (time.time() - dt.datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()) / 3600


def kick_build(idx):
    """One build a day. The marker stops a failing build from being restarted all day long."""
    marker = os.path.join(WORK, "build_kick.txt")
    built = dt.datetime.fromisoformat(idx["updated"]).astimezone().date()
    if built == dt.date.today() or time.localtime().tm_hour < 1:      # after Gemini's free allowance resets at midnight
        return
    if os.path.exists(marker) and open(marker).read().strip() == time.strftime("%Y-%m-%d"):
        return
    gh = shutil.which("gh")
    if not gh:
        return
    q = subprocess.run([gh, "run", "list", "-R", REPO, "-w", "tours-build.yml", "-L", "5", "--json", "status", "-q",
                        '[.[]|select(.status!="completed")]|length'], capture_output=True, text=True, timeout=60, creationflags=NOWIN)
    if q.returncode or q.stdout.strip() != "0":
        return
    r = subprocess.run([gh, "workflow", "run", "tours-build.yml", "-R", REPO], capture_output=True, text=True, timeout=60, creationflags=NOWIN)
    if r.returncode == 0:
        open(marker, "w").write(time.strftime("%Y-%m-%d"))
    log("started the daily build: " + ("ok" if r.returncode == 0 else r.stderr.strip()[:120]))


def fetch():
    """Download the index and any missing clips. Returns the index."""
    p = os.path.join(WORK, "index.json")
    ls.download(ls.latest_asset("index.json")[1], p)
    idx = json.load(open(p, encoding="utf-8"))
    base = f"https://github.com/{REPO}/releases/download/tours-library/"
    for t in idx["tours"]:
        dest = os.path.join(CLIPS, t["file"])
        if not os.path.exists(dest):
            ls.download(base + t["file"], dest)
            log("got " + t["file"])
    return idx


def write_list(tours):
    rows = sorted(tours, key=lambda t: t["at"], reverse=True)       # newest first
    with open(LIST, "w", encoding="utf-8") as f:
        f.writelines("file '%s'\n" % os.path.join(CLIPS, t["file"]).replace(os.sep, "/") for t in rows)


def command(target):
    return [ls.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-re", "-stream_loop", "-1",
            "-f", "concat", "-safe", "0", "-i", LIST, "-c", "copy", "-f", "flv", target]


def main():
    os.makedirs(CLIPS, exist_ok=True)
    proc, playing, last_check, last_watch, last_create = None, None, 0, 0, 0
    live, stuck, missing = False, 0, 0
    log("started")
    while not os.path.exists(os.path.join(HERE, "STOP")):
        if time.time() - last_check > CHECK_EVERY:
            last_check = time.time()
            try:
                idx = fetch()
                names = sorted(t["file"] for t in idx["tours"])
                # a build adds tours one by one for an hour or more: wait for it to settle so viewers see one switch
                if names and names != playing and (playing is None or age_hours(idx["updated"]) > 0.6):
                    if proc:
                        ls.stop(proc); proc = None
                    write_list(idx["tours"])
                    ls.download(ls.latest_asset("stream_description.txt")[1], DESC)
                    playing = names
                    for f in os.listdir(CLIPS):
                        if f not in names:
                            os.remove(os.path.join(CLIPS, f))
                    log(f"{len(names)} tours on air")
                kick_build(idx)
            except Exception as e:                                   # offline or asleep: keep playing what we have
                log(f"check failed: {type(e).__name__} {str(e)[:100]}")
                if playing is None and os.path.exists(LIST):
                    playing = []
        if playing is not None and (proc is None or proc.poll() is not None):
            if proc is not None:
                log(f"ffmpeg exited {proc.returncode}, restarting"); time.sleep(15)
            key = yt.stream_key()
            if key:
                proc = subprocess.Popen(command(f"rtmp://a.rtmp.youtube.com/live2/{key}"),
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NOWIN)
                live, last_watch = False, time.time()
                log("streaming")
            else:
                log("no stream key yet"); time.sleep(300)
        if proc and proc.poll() is None and time.time() - last_watch > (1800 if live else 90):
            last_watch = time.time()
            try:
                s = yt.state()
                stuck = stuck + 1 if s == "ready" else 0
                missing = missing + 1 if s is None else 0
                text = open(DESC, encoding="utf-8").read()
                if missing >= 2 and time.time() - last_create > 3600:
                    log(f"no broadcast, created https://youtu.be/{yt.create_broadcast(text)}")
                    last_create, missing, stuck = time.time(), 0, 2     # reconnect below so it auto-starts
                elif s == "live":
                    r = yt.update(text)
                    if not live or r != "already current":
                        log("live; description " + r)
                live = s == "live"
                if stuck >= 2:
                    log("reconnecting so YouTube starts the broadcast")
                    ls.stop(proc); proc, stuck = None, 0
                    time.sleep(25)
            except Exception as e:
                log(f"watch failed: {type(e).__name__} {str(e)[:100]}")
        time.sleep(10)
    ls.stop(proc)
    log("stopped (STOP file)")


if __name__ == "__main__":
    main()
