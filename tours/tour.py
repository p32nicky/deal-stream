"""One long-form tour video: Viator listing -> ~5 minute script -> moving photos + voice -> mp4.
usage: python tour.py 62416P17
"""
import base64, datetime as dt, io, json, os, re, subprocess, sys, time, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "maker"))
from zoneinfo import ZoneInfo
import qrcode
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter
import render
from creators import load_env
from render import ACCENT, MUTED, WHITE, font, wrap

render.FONT_DIRS = ["C:/Windows/Fonts", "/usr/share/fonts/truetype/liberation", "/usr/share/fonts/truetype/dejavu"]

# Free tier is about 20 requests a day per model. These are not the models the Amazon stream uses.
# No lite model on purpose: it writes badly and misses wrong facts. Out of allowance = fewer tours that day.
MODELS = ["gemini-3.6-flash", "gemini-3-flash-preview"]
SPENT = set()                              # models whose free allowance is used up today
W, H, FPS = 1280, 720, 30
PID = "P00195940"
DISCLOSURE = "I earn a commission if you book through my link."
SIGNOFF = ("To see today's price and dates, scan the code on screen or use the link in the description. "
           "I earn a commission if you book through it.")
PW, PH, PX, PY = 780, 520, 36, 96          # photo box (sources are 720x480, so barely enlarged)
TX, TW = 848, 396                          # text column
PHOTO_SECS, FADE = 11.0, 0.7
BANNED = ("i tried", "i went", "i took", "we took", "we went", "my experience", "i love", "i visited", "i recommend",
          "we look forward", "we recommend", "we offer", "we provide", "our tour", "our guide", "our coach", "join us", "welcome to our")

PROMPT = """You write the narration for a travel video about ONE tour sold on Viator. The attached images are the
listing's photos, numbered from 0 in the order attached. Return one JSON object:
{"name": clean tour name, max 48 characters,
 "city": city name,
 "general": 8 photo numbers of clear, attractive general shots,
 "segments": [ {"kind": "intro"|"stop"|"included"|"know"|"booking",
   "stop": the stop number from the listing (kind "stop" only),
   "heading": max 34 characters,
   "facts": 2 or 3 short on-screen facts, each max 44 characters,
   "line": the spoken words,
   "photos": photo numbers that truly show what is being talked about, best first, 3 to 6 of them} ]}

Order: intro, one segment per itinerary stop in listing order, included, know, booking.
TOTAL spoken length must be about {total} words. If you run out of facts in the listing, stop early: never pad: about {main} words for each main stop, 70 for each pass-by stop,
90 for the intro, and 90 each for included, know and booking.

Rules:
- Use ONLY facts in the listing. Never add facts from memory. Never invent.
- You are not the tour operator: never "we", "our guide" or "join us".
- Never claim to have taken the tour. Talk to the viewer: "you", "your guide".
- Every sentence must carry a concrete detail from the listing: what is there, its history, its size, how long you get, what
  the guide explains. No filler such as "marvel at the beauty" or "soak up the atmosphere", no repeating yourself.
- Use your own sentences, but keep plain words and real names. Call things what they are: Colosseum, Stadium of Domitian,
  Temple of Saturn. Never swap in odd synonyms ("elongated track", "reimbursement", "lampstand").
- Sound like a well-read friend talking: short sentences mixed with longer ones, contractions, one idea at a time, a
  concrete detail the viewer can picture. Example of the voice: "Look down when you get inside. Under the arena floor
  there are two levels of tunnels, and that's where the animals waited."
- Conversational and vivid through concrete detail. No hype: avoid best, perfect, unforgettable, must-see, hidden gem.
- "included": what the price covers AND what it does not, including options that change it.
- "know": ID rules, meeting point, bag limits, walking, anything that could catch someone out.
- "booking": the refund rules exactly, then say to check the live price on Viator using the link or the code on screen.
- Never say any money amount out loud.
- "skip_the_line" false means you must not say or hint that the viewer skips lines.
- Name a monument in a photo choice only if you are sure that photo shows it; otherwise choose another photo.
- Skip photos that are logos, text graphics, blurry, or near-duplicates. Avoid reusing a photo across segments.
- In "facts" use digits (21 metres, AD 315, 50% refund). No emojis.

Listing:
"""

CHECK = """You are a strict fact checker for a travel narration. Below are a tour listing and the narration, split into
numbered sentences. Return a JSON array with one object for EVERY numbered sentence, in order:
{"id": the sentence number, "evidence": the words copied character for character from the listing (5 to 25 words, one
continuous run) that support it, or "" if nothing does, "ok": true or false, "fixed": "" if ok, otherwise a corrected sentence}

Mark ok false when ANY part of the sentence goes beyond the listing:
- an added detail, actor, material, feeling, cause or judgement ("brick", "soldiers", "late brother", "crowded")
- an option or inclusion stated wrongly. First work out what EACH ticket option includes and leaves out, then check.
- anything hinting at skipping lines when skip_the_line is false, or any money amount
- empty hype such as legendary, vibrant, iconic, breathtaking, hidden gem
- wording lifted from the listing for more than ten words in a row
Paraphrase and a lively tone are fine: leave an accurate sentence alone, word for word. Fix the wrong part only and keep
every correct detail around it; a fix must not be blander or shorter than it has to be. Never repeat what a neighbouring
sentence already says; return "" in "fixed" when the sentence should simply go.
"fixed" keeps the plain, friendly voice, about the same length, uses contractions and real names, and says only what the
listing supports. Sentences that only guide the listener ("Keep a few details in mind.") are ok with evidence "".

Listing:
{listing}

Sentences:
{script}
"""


def viator(path, body=None):
    req = urllib.request.Request("https://api.viator.com/partner" + path,
                                 data=json.dumps(body).encode() if body else None,
                                 headers={"exp-api-key": os.environ["VIATOR_API_KEY"], "Accept-Language": "en-US",
                                          "Accept": "application/json;version=2.0", "Content-Type": "application/json"})
    for attempt in range(5):
        try:
            time.sleep(0.5)
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503) or attempt == 4:
                raise
            wait = e.headers.get("Retry-After") or ""
            time.sleep(min(90, int(wait)) if wait.isdigit() else 12 * (attempt + 1))


def fetch(code):
    p = viator(f"/products/{code}")
    items = p.get("itinerary", {}).get("itineraryItems") or []
    refs = [i["pointOfInterestLocation"]["location"]["ref"] for i in items if i.get("pointOfInterestLocation")]
    names = {}
    if refs:
        for loc in viator("/locations/bulk", {"locations": refs}).get("locations", []):
            names[loc["reference"]] = loc.get("name")
    stops = []
    for n, i in enumerate(items, 1):
        ref = i.get("pointOfInterestLocation", {}).get("location", {}).get("ref")
        stops.append({"stop": n, "place": names.get(ref), "minutes": i.get("duration", {}).get("fixedDurationInMinutes"),
                      "pass_by_only": i.get("passByWithoutStopping"), "admission": i.get("admissionIncluded"),
                      "text": i.get("description")})
    pick = lambda xs: [x.get("otherDescription") or x.get("description") or x.get("typeDescription") for x in xs]
    r = p.get("reviews", {})
    listing = {"title": p["title"], "description": p["description"], "stops": stops,
               "duration": p.get("itinerary", {}).get("duration"),
               "skip_the_line": bool(p.get("itinerary", {}).get("skipTheLine")),
               "max_group": p.get("itinerary", {}).get("maxTravelersInSharedTour"),
               "included": pick(p.get("inclusions", [])), "not_included": pick(p.get("exclusions", [])),
               "good_to_know": pick(p.get("additionalInfo", [])),
               "meeting_point": [s.get("description") for s in p.get("logistics", {}).get("start", [])],
               "guide_languages": sorted({g["language"] for g in p.get("languageGuides", []) if g["type"] == "GUIDE"}),
               "cancellation": p.get("cancellationPolicy", {}).get("description"),
               "operator": p.get("supplier", {}).get("name"),
               "rating": round(r.get("combinedAverageRating", 0), 1), "review_count": r.get("totalReviews"),
               "stars_spread": {int(x["rating"]): x["count"] for x in r.get("reviewCountTotals", [])}}
    price = None
    for x in viator("/search/freetext", {"searchTerm": p["title"], "currency": "USD",
                                          "searchTypes": [{"searchType": "PRODUCTS",
                                                           "pagination": {"start": 1, "count": 20}}]})["products"]["results"]:
        if x["productCode"] == code:
            price = x["pricing"]["summary"]["fromPrice"]
    return p, listing, price


def photos(p, limit=40):
    out = []
    for im in p["images"][:limit]:
        v = max(im["variants"], key=lambda v: v["width"] * v["height"])
        try:
            raw = urllib.request.urlopen(urllib.request.Request(v["url"], headers={"User-Agent": "Mozilla/5.0"}), timeout=30).read()
            out.append(Image.open(io.BytesIO(raw)).convert("RGB"))
        except Exception as e:
            print("photo skipped", e)
    return out


def gemini(parts, models=None):
    body = {"contents": [{"parts": parts}], "generationConfig": {"responseMimeType": "application/json", "temperature": 0.6}}
    last = None
    for model in [m for m in models or MODELS for _ in range(6)]:
        if model in SPENT:
            continue
        req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                                     data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "x-goog-api-key": os.environ["GEMINI_API_KEY"]})
        try:
            d = json.load(urllib.request.urlopen(req, timeout=240))
            print("written by", model)
            return json.loads(d["candidates"][0]["content"]["parts"][-1]["text"])
        except urllib.error.HTTPError as e:
            last = f"{model} {e.code}"; print(last)
            if e.code == 429 and b"PerDay" in e.read():
                SPENT.add(model); continue
            time.sleep(30)
        except (KeyError, json.JSONDecodeError, OSError) as e:
            last = f"{model} {type(e).__name__}"; print(last); time.sleep(8)
    raise RuntimeError(f"Gemini failed: {last}")


def hard(text, listing):
    low = text.lower()
    if any(b in low for b in BANNED):
        return "claims first-hand experience"
    if re.search(r"[$\u20ac\u00a3]|\b(euros?|dollars?)\b", low):
        return "says a money amount"
    if not listing["skip_the_line"] and re.search(r"skip.{0,12}line|past the (line|queue)|no (line|queue|wait)", low):
        return "hints at skipping the line, which the listing does not promise"


def reviews_segment(listing):
    """Built from the numbers alone: the API gives star counts, not reasons."""
    c, n = listing["stars_spread"], listing["review_count"]
    five, low = c.get(5, 0), c.get(1, 0) + c.get(2, 0)
    line = (f"Now the reviews. Across Viator and Tripadvisor, {n:,} travelers have rated this one, and the average comes out at "
            f"{listing['rating']} out of 5. {five:,} of them gave it the full five stars. It wasn't a hit with everybody: "
            f"{low:,} people gave it one or two stars. Those are just the totals, so before you book, open the listing and read "
            f"a few of the newest reviews, good and bad. They'll tell you more than an average can.")
    return {"kind": "reviews", "heading": "What travelers rated it", "photos": [], "line": line,
            "facts": [f"{listing['rating']} / 5 average", f"{five:,} five-star ratings", f"{low:,} one or two-star ratings"]}


ABBREV = re.compile(r"(?:\b(?:St|Ste|Mt|Mr|Mrs|Ms|Dr|Jr|Sr|Ft|No|vs|approx|Ave|Blvd)|\b[A-Z])\.$")


def sentences(text):
    out = []
    for x in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'])", text.strip()):
        if out and ABBREV.search(out[-1]):          # "St. Peter's", "U.S. Army", "J. Paul Getty" are not sentence ends
            out[-1] += " " + x
        elif x:
            out.append(x)
    return out


COMMON = {"I", "You", "Your", "AM", "PM", "AI"}


def grounded(text, src):
    """Every number and proper name in the sentence appears somewhere in the listing."""
    flat = lambda t: re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()
    words = set(src.split())
    nums = re.findall(r"\d+", text.replace(",", ""))
    names = [w for w in re.findall(r"(?<=[\w,;] )[A-Z][\w'\u00c0-\u017f]+", text) if w not in COMMON]
    return all(n in words or n in src.replace(" ", "") for n in nums) and all(
        all(p in src for p in flat(re.sub(r"'s$", "", w)).split()) for w in names)


def correct(script, listing):
    """Two independent passes by two models. Every sentence needs a quote from the listing, and code checks the quote is real."""
    flat = lambda t: re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()
    src = flat(" ".join(str(v) for v in strings(listing)))
    segs = [sentences(x["line"]) for x in script["segments"]]
    for rnd, models in enumerate((MODELS, MODELS[1:] + MODELS[:1])):
        ids = [(a, b) for a, g in enumerate(segs) for b in range(len(g))]
        rows = gemini([{"text": CHECK.replace("{listing}", json.dumps(listing, ensure_ascii=False))
                        .replace("{script}", "\n".join(f"{n}. {segs[a][b]}" for n, (a, b) in enumerate(ids)))}], models)
        rows = {x.get("id"): x for x in rows if isinstance(x, dict)} if isinstance(rows, list) else {}
        if len(rows) < len(ids) * 0.9:
            raise RuntimeError(f"fact check answered {len(rows)} of {len(ids)} sentences")
        fixed = dropped = 0
        for n, (a, b) in enumerate(ids):
            row, old = rows.get(n, {}), segs[a][b]
            quote = flat(str(row.get("evidence") or ""))
            real = len(quote.split()) >= 3 and quote in src
            new = old
            if not row.get("ok"):
                new = str(row.get("fixed") or "").strip()
            elif not real and not grounded(old, src):      # no real quote, and it names something the listing doesn't
                new = str(row.get("fixed") or "").strip()
            if new and hard(new, listing):
                new = ""
            if new != old:
                fixed += bool(new); dropped += not new
                print(f"  {'fix ' if new else 'drop'} {old[:100]!r} -> {new[:100]!r}")
                segs[a][b] = new
        segs = [[x for x in g if x] for g in segs]
        print(f"fact check {rnd + 1}: {len(ids)} sentences, {fixed} corrected, {dropped} dropped")
    for x, g in zip(script["segments"], segs):
        x["line"] = " ".join(g)
    if any(not g for g in segs):
        raise RuntimeError("a whole segment failed the fact check")
    return script


def strings(x):
    if isinstance(x, dict):
        return [s for k, v in x.items() for s in [str(k), *strings(v)]]
    if isinstance(x, (list, tuple)):
        return [s for v in x for s in strings(v)]
    return [str(x)]


def richness(listing):
    """Words of real material in a listing."""
    return len(" ".join([listing["description"] or "", *[s["text"] or "" for s in listing["stops"]],
                         *[x or "" for k in ("included", "not_included", "good_to_know", "meeting_point") for x in listing[k]]]).split())


def write(listing, pics):
    main = sum(not s["pass_by_only"] for s in listing["stops"]) or 1
    passby = len(listing["stops"]) - main
    # Ask only for what the listing can support; a higher target makes the model pad from memory, and that all gets cut.
    total = int(max(680, min(1010, 0.85 * richness(listing))))
    prompt = PROMPT.replace("{total}", str(total)).replace("{main}", str(min(230, max(70, (total - 360 - 70 * passby) // main))))
    parts = [{"text": prompt + json.dumps(listing, ensure_ascii=False)}]
    for n, im in enumerate(pics):
        t = im.copy(); t.thumbnail((384, 384)); b = io.BytesIO(); t.save(b, "JPEG", quality=80)
        parts += [{"text": f"Photo {n}"}, {"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(b.getvalue()).decode()}}]
    def shaped(x):
        x = x[0] if isinstance(x, list) and x else x
        return x if isinstance(x, dict) and x.get("segments") and all(
            isinstance(g, dict) and g.get("line") and g.get("kind") and g.get("heading") and g.get("facts") for g in x["segments"]) else None

    script = next((x for x in (shaped(gemini(parts)) for _ in range(3)) if x), None)
    if not script:
        raise RuntimeError("no usable draft")
    script = correct(script, listing)
    words = sum(len(x["line"].split()) for x in script["segments"])
    if words < 480:
        raise RuntimeError(f"only {words} words survived the fact check")
    at = next((i for i, x in enumerate(script["segments"]) if x["kind"] == "booking"), len(script["segments"]))
    if listing["review_count"]:
        script["segments"].insert(at, reviews_segment(listing))
    return script


def cover(im, w, h):
    s = max(w / im.width, h / im.height)
    im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    x, y = (im.width - w) // 2, (im.height - h) // 2
    return im.crop((x, y, x + w, y + h))


def base_frame(pic, seg, script, listing, price, stamp, url, nstops, number):
    """Everything on screen except the moving photo."""
    img = ImageEnhance.Brightness(cover(pic, W // 4, H // 4).filter(ImageFilter.GaussianBlur(8)).resize((W, H), Image.BICUBIC)).enhance(0.28)
    d = ImageDraw.Draw(img)
    d.text((PX, 22), script["name"], font=font("bold", 34), fill=WHITE)
    star = f"{listing['rating']} / 5 from {listing['review_count']:,} reviews"
    d.text((PX, 62), f"{script['city']}   |   {star}", font=font("reg", 20), fill=MUTED)
    if number:                              # matches the list in the live stream's description
        tag, tf = f"TOUR #{number}", font("bold", 28)
        tw = d.textlength(tag, font=tf)
        d.rounded_rectangle([W - 36 - tw - 28, 26, W - 36, 72], 10, fill=WHITE)
        d.text((W - 36 - tw - 14, 33), tag, font=tf, fill=(20, 20, 20))
    y = PY
    kind = seg["kind"]
    label = {"intro": "THE TOUR", "included": "WHAT'S INCLUDED", "know": "BEFORE YOU GO", "reviews": "REVIEWS",
             "booking": "BOOKING"}.get(kind) or f"STOP {seg.get('stop')} OF {nstops}"
    lf = font("bold", 22)
    d.rounded_rectangle([TX, y, TX + d.textlength(label, font=lf) + 28, y + 38], 10, fill=ACCENT)
    d.text((TX + 14, y + 6), label, font=lf, fill=(20, 20, 20))
    y += 56
    for line in wrap(d, seg["heading"], font("bold", 34), TW)[:3]:
        d.text((TX, y), line, font=font("bold", 34), fill=WHITE); y += 42
    y += 14
    for f in seg["facts"][:3]:
        if y > PY + PH - 250:               # never run into the QR code
            break
        d.ellipse([TX, y + 10, TX + 9, y + 19], fill=ACCENT)
        for line in wrap(d, f, font("reg", 24), TW - 24)[:2]:
            d.text((TX + 24, y), line, font=font("reg", 24), fill=WHITE); y += 31
        y += 11
    q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_L, border=3)   # long link: whole pixels per square
    q.add_data(url); q.make(fit=True)
    q.box_size = max(3, 200 // (q.modules_count + 6))
    code = q.make_image().convert("RGB")
    qs = code.width
    qy = PY + PH - qs
    img.paste(code, (TX, qy))
    if price:
        d.text((TX + qs + 16, qy + 2), f"from ${price:,.0f}", font=font("bold", 38), fill=WHITE)
    for i, t in enumerate(["Scan to book on Viator", f"Price checked {stamp}", "Prices change"]):
        d.text((TX + qs + 16, qy + 56 + i * 27), t, font=font("reg", 18), fill=WHITE if i == 0 else MUTED)
    d.rectangle([0, H - 44, W, H], fill=(8, 10, 18))
    d.text((24, H - 33), f"#ad  |  {DISCLOSURE}  |  Details from the Viator listing", font=font("reg", 19), fill=MUTED)
    return img


def make(code, out, number=None):
    """Builds out/<code>.mp4 and returns everything the stream and the uploader need to know about it."""
    load_env()
    os.makedirs(os.path.join(out, "work"), exist_ok=True)
    p, listing, price = fetch(code)
    url = p["productUrl"]
    if f"pid={PID}" not in url:
        raise RuntimeError("link has no partner ID")
    print(p["title"], "| price", price, "| stops", [s["place"] for s in listing["stops"]])
    pics = photos(p)
    sp = os.path.join(out, "script.json")
    script = json.load(open(sp, encoding="utf8")) if os.path.exists(sp) else write(listing, pics)
    json.dump(script, open(sp, "w", encoding="utf8"), indent=1, ensure_ascii=False)
    json.dump(listing, open(os.path.join(out, "listing.json"), "w", encoding="utf8"), indent=1, ensure_ascii=False)
    end = script["segments"][-1]          # fixed sign-off, so the link and disclosure are always spoken
    if SIGNOFF not in end["line"]:
        end["line"] += " " + SIGNOFF
    stamp = dt.datetime.now(ZoneInfo("America/Los_Angeles")).strftime("%b %d").replace(" 0", " ")

    # voice first: it sets every length
    plan, list_txt, total, used = [], [], 0.0, {}
    for n, seg in enumerate(script["segments"]):
        mp3, wav = (os.path.join(out, "work", f"{n:02}.{x}") for x in ("mp3", "wav"))
        render.tts(seg["line"], mp3)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", mp3, "-af", "apad=pad_dur=0.8", "-ar", "44100", "-ac", "2", wav], check=True)
        secs = render.duration(wav)
        ok = lambda xs: [i for i in xs or [] if isinstance(i, int) and 0 <= i < len(pics)]
        want = max(1, round(secs / PHOTO_SECS))
        # matching photos first, then general shots; least-used first so nothing repeats until it has to
        own, gen = ok(seg.get("photos")), ok(script.get("general"))
        pool = list(dict.fromkeys(own)) + [i for i in dict.fromkeys(gen) if i not in own] or [0]
        ids = []
        for _ in range(want):
            i = min(pool, key=lambda i: (used.get(i, 0) + (i in ids) * 5, pool.index(i)))
            ids.append(i); used[i] = used.get(i, 0) + 1
        for k, i in enumerate(ids):
            plan.append((total + secs * k / len(ids), total + secs * (k + 1) / len(ids), i, seg))
        list_txt.append(f"file '{os.path.abspath(wav).replace(os.sep, '/')}'\n")
        total += secs
    open(os.path.join(out, "work", "a.txt"), "w").writelines(list_txt)
    print(f"{total / 60:.1f} min, {len(plan)} photo shots, {len({x[2] for x in plan})} different photos")

    mask = Image.new("L", (PW, PH), 0); ImageDraw.Draw(mask).rounded_rectangle([0, 0, PW - 1, PH - 1], 18, fill=255)
    nstops = len(listing["stops"])
    sharp = {i: cover(pics[i], 960, 640) for i in {x[2] for x in plan}}
    bases = [base_frame(pics[i], seg, script, listing, price, stamp, url, nstops, number) for _, _, i, seg in plan]

    def shot(k, t):
        a, b, i, _ = plan[k]
        q = min(1.0, max(0.0, (t - a) / (b - a + FADE)))
        z = 1 + 0.09 * (q if k % 2 == 0 else 1 - q)          # alternate slow push in / pull out
        w, h = 960 / z, 640 / z
        dx = (960 - w) * (0.5 + 0.35 * (q - 0.5) * (1 if k % 4 < 2 else -1)); dy = (640 - h) * 0.5
        f = bases[k].copy()
        f.paste(sharp[i].resize((PW, PH), Image.BICUBIC, box=(dx, dy, dx + w, dy + h)), (PX, PY), mask)
        return f

    mp4 = os.path.join(out, f"{code}.mp4")
    enc = render.LIVE_ENC
    ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                           "-f", "concat", "-safe", "0", "-i", os.path.join(out, "work", "a.txt"),
                           "-map", "0:v", "-map", "1:a", *enc, "-movflags", "+faststart", "-shortest", mp4], stdin=subprocess.PIPE)
    k = 0
    for n in range(int(total * FPS)):
        t = n / FPS
        while k + 1 < len(plan) and t >= plan[k][1]:
            k += 1
        f = shot(k, t)
        if k and t - plan[k][0] < FADE:
            f = Image.blend(shot(k - 1, t), f, (t - plan[k][0]) / FADE)
        ImageDraw.Draw(f).rectangle([0, H - 50, W * t / total, H - 45], fill=ACCENT)
        ff.stdin.write(f.tobytes())
    ff.stdin.close()
    if ff.wait():
        raise RuntimeError("ffmpeg failed")
    try:                                    # a failed Short must not lose the tour
        import short
        short.make(script, listing, price, stamp, pics, os.path.join(out, "work"), os.path.join(out, f"{code}-short.mp4"))
    except Exception as e:
        print("short failed:", type(e).__name__, str(e)[:300])
    result = {"code": code, "number": number, "name": script["name"], "city": script["city"], "url": url, "price": price,
              "checked": stamp, "rating": listing["rating"], "reviews": listing["review_count"],
              "operator": listing["operator"], "secs": round(total),
              "segments": [{k: x.get(k) for k in ("kind", "stop", "heading", "line", "facts")} for x in script["segments"]]}
    print("DONE", mp4, f"{render.duration(mp4):.0f}s", f"{os.path.getsize(mp4) / 1e6:.0f} MB")
    return result


if __name__ == "__main__":
    make(sys.argv[1], os.path.join(HERE, "out", sys.argv[1]))
