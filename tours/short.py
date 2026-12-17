"""A vertical Short from a finished tour: opening line, three stops, sign-off. Every sentence was already fact-checked."""
import os, re, subprocess
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter
import render
from render import ACCENT, MUTED, WHITE, font, wrap
from tour import FPS, cover, sentences

W, H = 1080, 1920
BW, BH, BX, BY = 1000, 760, 40, 420
END = "The full tour, stop by stop, is on our channel. I earn a commission if you book through my link."


DULL = ("security", "checkpoint", "ticket", "booking", "option", "entry slot", "minutes", "your guide will", "pick up", "depart")
LEAN = ("it ", "it's ", "this ", "that ", "these ", "they ", "from there", "here", "there ", "he ", "she ", "once inside", "while you", "afterwards")


def liveliest(line):
    """The sentence with the most to picture: numbers and names, a good length, and able to stand alone."""
    def score(x):
        w, low = len(x.split()), x.lower()
        return (2 * min(3, len(re.findall(r"\d[\d,]*", x))) + min(5, len(re.findall(r"(?<!^)\b[A-Z][a-z]+", x)))
                + 2 * any(k in low for k in ("look ", "see ", "built", "where ", "view"))
                - 4 * any(k in low for k in DULL) - 3 * low.startswith(LEAN) - 5 * (w < 10) - 5 * (w > 36))
    return max(sentences(line), key=score)


def beats(script, pics):
    """(label, heading, spoken text, photo numbers) for each part."""
    by = lambda k: [x for x in script["segments"] if x["kind"] == k]
    stops = sorted(by("stop"), key=lambda x: -len(x["line"]))[:3]            # the stops with most to say...
    stops = [x for x in by("stop") if x in stops]                            # ...in route order
    ok = lambda x: [i for i in x.get("photos") or [] if isinstance(i, int) and 0 <= i < len(pics)]
    out, seen = [], set()

    def photo(xs):
        i = next((i for i in xs if i not in seen), xs[0] if xs else 0)
        seen.add(i)
        return i
    gen = ok({"photos": script.get("general")})
    intro = by("intro")[0]
    out.append((script["city"].upper(), script["name"], sentences(intro["line"])[0], photo(ok(intro) + gen)))
    for x in stops:
        text = liveliest(x["line"])
        out.append((f"STOP {x.get('stop')}", x["heading"], text, photo(ok(x) + gen)))
    out.append(("FULL TOUR", "Watch it on our channel", END, photo(gen + ok(intro))))
    return out


def make(script, listing, price, stamp, pics, work, out):
    parts, total, rows = [], 0.0, []
    for n, (label, heading, text, i) in enumerate(beats(script, pics)):
        mp3, wav = (os.path.join(work, f"s{n}.{x}") for x in ("mp3", "wav"))
        render.tts(text, mp3)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", mp3, "-af", "apad=pad_dur=0.25", "-ar", "44100", "-ac", "2", wav], check=True)
        secs = render.duration(wav)
        bg = ImageEnhance.Brightness(cover(pics[i], W // 6, H // 6).filter(ImageFilter.GaussianBlur(6)).resize((W, H), Image.BICUBIC)).enhance(0.3)
        d = ImageDraw.Draw(bg)
        lf, hf, cf = font("bold", 40), font("bold", 66), font("reg", 44)
        d.rounded_rectangle([40, 150, 40 + d.textlength(label, font=lf) + 48, 216], 14, fill=ACCENT)
        d.text((64, 160), label, font=lf, fill=(20, 20, 20))
        y = 236
        for line in wrap(d, heading, hf, W - 80)[:2]:
            d.text((40, y), line, font=hf, fill=WHITE); y += 78
        y = BY + BH + 40
        for line in wrap(d, text, cf, W - 150)[:8]:                         # right margin clear of YouTube's buttons
            d.text((40, y), line, font=cf, fill=WHITE); y += 56
        info = f"{listing['rating']} / 5 from {listing['review_count']:,} reviews" + (f"   |   from ${price:,.0f} on {stamp}" if price else "")
        d.text((40, 1690), info, font=font("bold", 32), fill=ACCENT)
        d.text((40, 1738), "#ad  |  Commission earned on bookings  |  Link in comments", font=font("reg", 26), fill=MUTED)
        parts.append((total, total + secs, bg, cover(pics[i], 1200, 912)))
        rows.append(f"file '{os.path.abspath(wav).replace(os.sep, '/')}'\n")
        total += secs
    lst = os.path.join(work, "s.txt")
    open(lst, "w").writelines(rows)
    mask = Image.new("L", (BW, BH), 0); ImageDraw.Draw(mask).rounded_rectangle([0, 0, BW - 1, BH - 1], 28, fill=255)
    ff = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                           "-f", "concat", "-safe", "0", "-i", lst, "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "veryfast",
                           "-crf", "21", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", "-shortest", out],
                          stdin=subprocess.PIPE)
    k = 0
    for n in range(int(total * FPS)):
        t = n / FPS
        while k + 1 < len(parts) and t >= parts[k][1]:
            k += 1
        a, b, bg, im = parts[k]
        z = 1 + 0.10 * (t - a) / (b - a)
        w, h = 1200 / z, 912 / z
        f = bg.copy()
        f.paste(im.resize((BW, BH), Image.BICUBIC, box=((1200 - w) / 2, (912 - h) / 2, (1200 + w) / 2, (912 + h) / 2)), (BX, BY), mask)
        ff.stdin.write(f.tobytes())
    ff.stdin.close()
    if ff.wait():
        raise RuntimeError("ffmpeg failed on the Short")
    print(f"SHORT {total:.0f}s {os.path.getsize(out) / 1e6:.0f} MB")
