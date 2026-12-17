"""Daily build: make new tours, add them to the library release, retire the oldest, upload a few as videos.

The library is the GitHub release "tours-library": one mp4 per tour, index.json (what is on air, in order, plus
history) and stream_description.txt. index.json is the only state, and it is saved after every tour.
usage: python build.py --new 8 --uploads 5
"""
import argparse, datetime as dt, json, os, shutil, subprocess, sys, traceback

from zoneinfo import ZoneInfo

import pick, tour
from creators import load_env

REPO, TAG = "p32nicky/deal-stream", "tours-library"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
KEEP = 24                     # about two hours; with 8 new a day every price on air is at most ~3 days old


def today():
    return dt.datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()


def gh(*a, check=True):
    r = subprocess.run(["gh", *a, "-R", REPO], capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError(f"gh {a[1]}: {r.stderr.strip()[:300]}")
    return r


def load():
    """Start empty only when the release is really missing; any other failure must not wipe the library."""
    r = gh("release", "view", TAG, "--json", "assets", check=False)
    if r.returncode:
        if "not found" not in r.stderr.lower():
            raise RuntimeError(r.stderr.strip()[:300])
        gh("release", "create", TAG, "--title", "Tours library", "--notes", "Clips for the tours stream", "--latest=false")
        return {"tours": [], "history": {}}
    if "index.json" not in [a["name"] for a in json.loads(r.stdout)["assets"]]:
        return {"tours": [], "history": {}}
    gh("release", "download", TAG, "-p", "index.json", "-D", OUT, "--clobber")
    return json.load(open(os.path.join(OUT, "index.json"), encoding="utf-8"))


def description(tours):
    head = ["Real tours around the world, one at a time, stop by stop. #ad", tour.DISCLOSURE,
            "Scan the code on screen, or find the TOUR number below. Prices change; check Viator for today's.",
            "Made from Viator listings with an AI voice.", ""]
    for n in (44, 34, 26, 18, 0):
        rows = [f"#{t['number']} {t['name'][:n].rstrip()}{': ' if n else ''}{t['url']}" for t in sorted(tours, key=lambda t: t["number"])]
        if len("\n".join(head + rows)) <= 4900:
            return "\n".join(head + rows)
    while len("\n".join(head + rows)) > 4900:
        rows.pop()
    return "\n".join(head + rows)


def save(idx):
    idx["updated"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    a, b = os.path.join(OUT, "index.json"), os.path.join(OUT, "stream_description.txt")
    json.dump(idx, open(a, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    open(b, "w", encoding="utf-8").write(description(idx["tours"]))
    gh("release", "upload", TAG, a, b, "--clobber")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--new", type=int, default=8, help="daily cap on new tours")
    ap.add_argument("--uploads", type=int, default=5, help="daily cap on videos posted")
    a = ap.parse_args()
    load_env()
    os.makedirs(OUT, exist_ok=True)
    idx = load()
    tours, hist = idx["tours"], idx["history"]
    cutoff = (dt.date.today() - dt.timedelta(days=60)).isoformat()
    used = {c for c, h in hist.items() if h["added"] >= cutoff} | {t["code"] for t in tours}
    recent = list(dict.fromkeys(h["pick_city"] for h in sorted(hist.values(), key=lambda h: h["at"])))  # oldest first
    a.new = max(0, a.new - sum(h["added"] == today() for h in hist.values()))   # --new is a daily cap
    made = 0
    for city, code in (pick.pick(a.new + 2, used, recent) if a.new else []):   # two spares in case a script fails
        if made >= a.new:
            break
        taken = {t["number"] for t in tours}
        free = [n for n in range(1, KEEP + 1) if n not in taken]
        old = None if free else min(tours, key=lambda t: t["at"])
        number = free[0] if free else old["number"]
        work = os.path.join(OUT, code)
        try:
            t = tour.make(code, work, number)
            t["file"] = f"{number:02}-{code}-{dt.datetime.now(dt.timezone.utc):%Y%m%d%H%M}.mp4"
            t["at"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
            path = os.path.join(OUT, t["file"])
            os.replace(os.path.join(work, f"{code}.mp4"), path)
            gh("release", "upload", TAG, path)
            s = os.path.join(work, f"{code}-short.mp4")
            if os.path.exists(s):
                t["short"] = t["file"].replace(".mp4", "-short.mp4")
                os.replace(s, os.path.join(OUT, t["short"]))
                gh("release", "upload", TAG, os.path.join(OUT, t["short"]))
        except Exception as e:                     # one bad tour must not stop the rest
            print("SKIPPED", code, type(e).__name__, str(e)[:300]); traceback.print_exc(limit=2)
            if len(tour.SPENT) == len(tour.MODELS):
                print("today's free Gemini allowance is used up"); break
            continue
        finally:
            shutil.rmtree(work, ignore_errors=True)
        if old:
            tours.remove(old)
        tours.append(t)
        hist[code] = {"added": today(), "at": t["at"], "pick_city": city}
        save(idx)
        if old:
            for f in (old["file"], old.get("short")):
                if f:
                    gh("release", "delete-asset", TAG, f, "-y", check=False)
        made += 1
        print(f"ADDED #{number} {t['name']} ({made}/{a.new})")
    print(f"{made} new, {len(tours)} in the library")

    if a.uploads and os.environ.get("TOURS_YOUTUBE_REFRESH_TOKEN"):
        import yt
        left = a.uploads - sum(1 for h in hist.values() if h.get("uploaded") == today())
        for t in sorted(tours, key=lambda t: t["at"], reverse=True):
            if left <= 0:
                break
            if hist[t["code"]].get("uploaded"):
                continue
            path = os.path.join(OUT, t["file"])
            try:
                if not os.path.exists(path):
                    gh("release", "download", TAG, "-p", t["file"], "-D", OUT)
                vid = yt.upload(t, path)
            except Exception as e:
                print("upload failed", t["code"], type(e).__name__, str(e)[:300]); break
            hist[t["code"]].update(uploaded=today(), video=vid)
            save(idx)
            left -= 1
            print(f"UPLOADED https://youtu.be/{vid} {t['name']}")
            if t.get("short"):
                try:
                    sp = os.path.join(OUT, t["short"])
                    if not os.path.exists(sp):
                        gh("release", "download", TAG, "-p", t["short"], "-D", OUT)
                    sid = yt.upload_short(t, sp, vid)
                    hist[t["code"]]["short"] = sid
                    save(idx)
                    print(f"SHORT https://youtube.com/shorts/{sid}")
                except Exception as e:
                    print("short upload failed", type(e).__name__, str(e)[:300])
    elif a.uploads:
        print("no channel sign-in yet: videos not posted")
    if a.new and not made:
        sys.exit("no tours made")


if __name__ == "__main__":
    main()
