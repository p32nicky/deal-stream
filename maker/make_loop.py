"""Daily build: deals -> narration -> slides + voice -> per-product clips -> loop.mp4 + descriptions.

Output in out/<date>/:
  loop.mp4             the stream loop (intro, products, disclosure breaks)
  clips/<asin>.mp4     one standalone video per product (for uploads)
  uploads.json         title/description/link per clip, top discounts first
  stream_description.txt   every product link for the live stream description
usage: python make_loop.py [--max N]
"""
import argparse, datetime as dt, json, os, subprocess, sys
from zoneinfo import ZoneInfo

import deals as deals_mod
import render
import scripts as scripts_mod
from creators import load_env

TAG = os.environ.get("AMAZON_ASSOCIATE_TAG", "nicdav09-20")
HERE = os.path.dirname(os.path.abspath(__file__))
INTRO = ("Welcome to the nonstop Amazon deal stream. Every product here is discounted right now, "
         "with the deal link in the description and on screen. " + render.DISCLOSURE +
         " Prices change often, so always check the current price on Amazon.")
BREAK = ("Quick note: " + render.DISCLOSURE + " Links for every deal are in the description. "
         "Prices shown were checked today and can change.")


def clip_meta(deal, script, stamp):
    title = f"{script['name']} - {deal['pct']}% off deal"[:95]
    desc = "\n".join([
        f"Deal link: {deal['url']}",
        "",
        script["line"],
        "",
        *[f"- {h}" for h in script["highlights"]],
        "",
        f"Price when checked ({stamp}): {deal['price']}" + (f", list {deal['list_price']}" if deal.get("list_price") else ""),
        "Prices and availability change. Check Amazon for the current price.",
        "",
        render.DISCLOSURE,
        "#ad #amazondeals",
    ])
    return {"asin": deal["asin"], "title": title, "description": desc, "url": deal["url"], "pct": deal["pct"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max", type=int, default=60)
    ap.add_argument("--out", default=os.path.join(HERE, "out"))
    a = ap.parse_args()
    load_env()

    now = dt.datetime.now(ZoneInfo("America/Los_Angeles"))
    stamp = now.strftime("%b %d, %Y %I:%M %p PT").replace(" 0", " ")
    out = os.path.join(a.out, now.strftime("%Y-%m-%d"))
    os.makedirs(os.path.join(out, "work"), exist_ok=True)
    os.makedirs(os.path.join(out, "clips"), exist_ok=True)

    deals = deals_mod.fetch(max_items=a.max, n_queries=max(2, min(10, a.max // 4 + 1)))
    deals = [d for d in deals if f"tag={TAG}" in d["url"]]  # every link must carry the affiliate tag
    if not deals:
        sys.exit("no deals with affiliate tag")
    scripts = scripts_mod.write(deals)
    deals = [d for d in deals if d["asin"] in scripts]
    print(f"{len(deals)} deals with scripts")

    w = lambda n: os.path.join(out, "work", n)
    segs, metas = [], []

    def add(slide, text, name):
        render.tts(text, w(name + ".mp3"))
        render.segment(slide, w(name + ".mp3"), w(name + ".mp4"))
        segs.append(w(name + ".mp4"))

    render.title_slide("Today's Amazon Deals", f"Prices checked {stamp}", w("intro.png"))
    add(w("intro.png"), INTRO, "intro")
    render.title_slide("Links in the description", render.DISCLOSURE, w("break.png"))
    render.tts(BREAK, w("break.mp3"))
    render.segment(w("break.png"), w("break.mp3"), w("break.mp4"))

    for i, d in enumerate(deals):
        s = scripts[d["asin"]]
        try:
            render.product_slide(d, s, stamp, w(d["asin"] + ".png"))
            render.tts(s["line"], w(d["asin"] + ".mp3"))
            render.segment(w(d["asin"] + ".png"), w(d["asin"] + ".mp3"), os.path.join(out, "clips", d["asin"] + ".mp4"))
        except Exception as e:
            print("skip", d["asin"], e)
            continue
        segs.append(os.path.join(out, "clips", d["asin"] + ".mp4"))
        metas.append(clip_meta(d, s, stamp))
        if (i + 1) % 8 == 0:
            segs.append(w("break.mp4"))
        print(f"[{i + 1}/{len(deals)}] {s['name']}")

    with open(w("concat.txt"), "w") as f:
        f.writelines(f"file '{os.path.abspath(p).replace(os.sep, '/')}'\n" for p in segs)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", w("concat.txt"),
                    "-c", "copy", "-movflags", "+faststart", os.path.join(out, "loop.mp4")], check=True)

    metas.sort(key=lambda m: -m["pct"])
    json.dump(metas, open(os.path.join(out, "uploads.json"), "w"), indent=1)
    lines = ["Nonstop Amazon deals, refreshed daily. " + render.DISCLOSURE,
             f"Prices checked {stamp} and can change. Check Amazon for current prices.", ""]
    lines += [f"{m['title']}: {m['url']}" for m in metas]
    open(os.path.join(out, "stream_description.txt"), "w", encoding="utf-8").write("\n".join(lines))
    print("LOOP", os.path.join(out, "loop.mp4"), f"{render.duration(os.path.join(out, 'loop.mp4')) / 60:.1f} min")


if __name__ == "__main__":
    main()
