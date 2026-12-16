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
    tags = [t.strip("#").replace(" ", "") for t in script.get("tags", [])][:5]
    price = f"{deal['price']}" + (f" (list {deal['list_price']}, {deal['pct']}% off)" if deal.get("list_price") else "")
    desc = "\n".join(x for x in [
        f"Deal link: {deal['url']}",
        "",
        script.get("about") or script["line"],
        "",
        "Key details:",
        *[f"- {h}" for h in (script.get("details") or script["highlights"])],
        "",
        f"Price when checked ({stamp}): {price}",
        f"Deal: {deal['badge']}" if deal.get("badge") else None,
        "Prices and availability change. Check Amazon for the current price.",
        "",
        f"Brand: {deal['brand']}" if deal.get("brand") else None,
        f"Full product name: {deal['title']}",
        "",
        render.DISCLOSURE,
        "This video shows listing details only; it is not a hands-on review.",
        "",
        " ".join(["#ad", "#amazondeals", *[f"#{t}" for t in tags]]),
    ] if x is not None)[:4900]
    return {"asin": deal["asin"], "title": title, "description": desc, "url": deal["url"],
            "pct": deal["pct"], "name": script["name"],
            "deal": deal, "script": script, "stamp": stamp}  # the last three let upload.py render the Short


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
        render.segment(slide, w(name + ".mp3"), w(name + ".mp4"), live=True)
        segs.append(w(name + ".mp4"))

    render.title_slide("Today's Amazon Deals", f"Prices checked {stamp}", w("intro.png"))
    add(w("intro.png"), INTRO, "intro")
    render.title_slide("Links in the description", render.DISCLOSURE, w("break.png"))
    render.tts(BREAK, w("break.mp3"))
    render.segment(w("break.png"), w("break.mp3"), w("break.mp4"), live=True)

    for i, d in enumerate(deals):
        s = scripts[d["asin"]]
        n = len(metas) + 1  # deal number shown on the stream slide and in the description
        live = w(d["asin"] + "-live.mp4")
        try:
            render.tts(s["line"], w(d["asin"] + ".mp3"))
            # numbered slide for the stream; plain slide for the standalone video upload
            render.product_slide(d, s, stamp, w(d["asin"] + "-live.png"), number=n)
            render.segment(w(d["asin"] + "-live.png"), w(d["asin"] + ".mp3"), live, live=True)
            render.product_slide(d, s, stamp, w(d["asin"] + ".png"))
            render.segment(w(d["asin"] + ".png"), w(d["asin"] + ".mp3"), os.path.join(out, "clips", d["asin"] + ".mp4"))
        except Exception as e:
            print("skip", d["asin"], e)
            continue
        segs.append(live)
        m = clip_meta(d, s, stamp)
        m["number"] = n
        metas.append(m)
        if n % 8 == 0:
            segs.append(w("break.mp4"))
        print(f"[{n}/{len(deals)}] {s['name']}")

    with open(w("concat.txt"), "w") as f:
        f.writelines(f"file '{os.path.abspath(p).replace(os.sep, '/')}'\n" for p in segs)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", w("concat.txt"),
                    "-c", "copy", "-movflags", "+faststart", os.path.join(out, "loop.mp4")], check=True)

    # Stream description: every deal, numbered in loop order to match "DEAL #N" on screen.
    # YouTube caps descriptions at 5000 chars, so shorten names until the whole list fits.
    head = ["Nonstop Amazon deals, refreshed daily. " + render.DISCLOSURE,
            f"Prices checked {stamp} and can change. Check Amazon for current prices.",
            "See a deal on screen? Scan its QR code, or find its DEAL number below.", ""]
    for name_len in (40, 30, 22, 16, 0):
        rows = [f"#{m['number']} " + (m["name"][:name_len].rstrip() + " " if name_len else "")
                + f"({m['pct']}% off): https://amazon.com/dp/{m['asin']}?tag={TAG}" for m in metas]
        if len("\n".join(head + rows)) <= 4900:
            break
    open(os.path.join(out, "stream_description.txt"), "w", encoding="utf-8").write("\n".join(head + rows))
    metas.sort(key=lambda m: -m["pct"])  # uploads: biggest discounts first
    json.dump(metas, open(os.path.join(out, "uploads.json"), "w"), indent=1)
    print("LOOP", os.path.join(out, "loop.mp4"), f"{render.duration(os.path.join(out, 'loop.mp4')) / 60:.1f} min")


if __name__ == "__main__":
    main()
