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


def log(msg):
    os.makedirs(WORK, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")


def stream_key():
    for line in open(os.path.expanduser("~/secrets.env"), encoding="utf-8"):
        if line.startswith("YOUTUBE_STREAM_KEY="):
            return line.split("=", 1)[1].strip()
    sys.exit("YOUTUBE_STREAM_KEY missing from secrets.env")


def latest_asset():
    """(updated_at, download url) of loop.mp4 in the loop-latest release."""
    req = urllib.request.Request(RELEASE_API, headers={"User-Agent": "deal-stream-laptop"})
    rel = json.load(urllib.request.urlopen(req, timeout=30))
    a = next(x for x in rel["assets"] if x["name"] == "loop.mp4")
    return a["updated_at"], a["browser_download_url"]


def download(url, dest):
    tmp = dest + ".part"
    req = urllib.request.Request(url, headers={"User-Agent": "deal-stream-laptop"})
    with urllib.request.urlopen(req, timeout=300) as r, open(tmp, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    os.replace(tmp, dest)


def start_ffmpeg(path, key):
    # -c copy: the loop is already encoded stream-ready, so this uses almost no CPU.
    return subprocess.Popen(
        [shutil.which("ffmpeg") or "ffmpeg", "-hide_banner", "-loglevel", "error", "-re", "-stream_loop", "-1", "-i", path,
         "-c", "copy", "-f", "flv", f"rtmp://a.rtmp.youtube.com/live2/{key}"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def main():
    os.makedirs(WORK, exist_ok=True)
    key = stream_key()
    current = os.path.join(WORK, "loop.mp4")
    have, proc, last_check = None, None, 0
    log("started")
    while not os.path.exists(os.path.join(HERE, "STOP")):
        if time.time() - last_check > CHECK_EVERY or not os.path.exists(current):
            last_check = time.time()
            try:
                stamp, url = latest_asset()
                if stamp != have or not os.path.exists(current):
                    nxt = os.path.join(WORK, "next.mp4")
                    download(url, nxt)
                    if proc:
                        proc.terminate(); proc.wait(15); proc = None
                    os.replace(nxt, current)
                    have = stamp
                    log(f"new loop {stamp}")
            except Exception as e:  # offline / asleep: keep streaming what we have
                log(f"check failed: {type(e).__name__}")
        if os.path.exists(current) and (proc is None or proc.poll() is not None):
            if proc is not None:
                log(f"ffmpeg exited {proc.returncode}, restarting")
                time.sleep(15)
            proc = start_ffmpeg(current, key)
            log("streaming")
        time.sleep(10)
    if proc:
        proc.terminate()
    log("stopped (STOP file)")


if __name__ == "__main__":
    main()
