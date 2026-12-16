"""Vertical 1080x1920 Short for one deal: the stream's narration, with details appearing one by one.

Links in Shorts descriptions are not clickable, so each Short points to the matching full video on the
channel, which carries the affiliate link. Text stays out of the areas the Shorts player covers
(bottom ~380px and the right-hand buttons).
"""
import io, os, subprocess, urllib.request
from PIL import Image, ImageDraw
import render
from render import ACCENT, BG1, BG2, MUTED, WHITE, font, wrap

W, H = 1080, 1920
X = 70
TEXT_W = 850  # keeps clear of the like/share buttons on the right
CTA = " The Amazon link is in the full video on our channel. " + render.DISCLOSURE
PAD = 0.8


def _background():
    g = Image.new("RGB", (1, 2))
    g.putpixel((0, 0), BG1)
    g.putpixel((0, 1), BG2)
    return g.resize((W, H), Image.BILINEAR)


def _fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return Image.open(io.BytesIO(urllib.request.urlopen(req, timeout=30).read())).convert("RGB")


def slide(deal, script, stamp, product, step, path):
    """step 0: product and discount, 1-3: one more highlight each, 4: price and where the link is."""
    img = _background()
    d = ImageDraw.Draw(img)
    badge, bf = f"{deal['pct']}% OFF", font("bold", 76)
    bw = d.textlength(badge, font=bf)
    d.rounded_rectangle([X, 100, X + bw + 56, 205], 22, fill=ACCENT)
    d.text((X + 28, 108), badge, font=bf, fill=(20, 20, 20))

    card = Image.new("RGB", (W - 2 * X, 620), "white")
    p = product.copy()
    scale = min((card.width - 60) / p.width, 560 / p.height)
    p = p.resize((int(p.width * scale), int(p.height * scale)), Image.LANCZOS)
    card.paste(p, ((card.width - p.width) // 2, (620 - p.height) // 2))
    mask = Image.new("L", card.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, card.width, 620], 32, fill=255)
    img.paste(card, (X, 230), mask)

    y, nf = 875, font("bold", 58)
    for line in wrap(d, script["name"], nf, W - 2 * X)[:2]:
        d.text((X, y), line, font=nf, fill=WHITE)
        y += 68
    y += 14
    for h in script["highlights"][:min(step, 3)]:
        hf = font("reg", 40)
        while d.textlength(h, font=hf) > TEXT_W - 36 and hf.size > 26:
            hf = font("reg", hf.size - 2)
        d.ellipse([X, y + 17, X + 14, y + 31], fill=ACCENT)
        d.text((X + 36, y), h, font=hf, fill=WHITE)
        y += 56
    if step >= 4:
        pf = font("bold", 88)
        d.text((X, 1205), deal["price"], font=pf, fill=WHITE)
        if deal.get("list_price"):
            lf, lt = font("reg", 42), f"List {deal['list_price']}"
            lx = X + d.textlength(deal["price"], font=pf) + 30
            d.text((lx, 1245), lt, font=lf, fill=MUTED)
            d.line([lx, 1270, lx + d.textlength(lt, font=lf), 1270], fill=MUTED, width=3)
        d.text((X, 1312), f"Price as of {stamp}. Prices change.", font=font("reg", 28), fill=MUTED)
        cf = font("bold", 36)
        text = "Link in the full video on our channel"
        d.rounded_rectangle([X, 1362, X + d.textlength(text, font=cf) + 48, 1426], 16, fill=WHITE)
        d.text((X + 24, 1372), text, font=cf, fill=(20, 20, 20))
    d.text((X, 1448), f"#ad · {render.DISCLOSURE}", font=font("reg", 28), fill=MUTED)
    img.save(path)


def make(meta, work, out):
    """Render the Short for one uploads.json entry."""
    deal, script, stamp = meta["deal"], meta["script"], meta["stamp"]
    base = os.path.join(work, meta["asin"] + "-short")
    render.tts(script["line"] + CTA, base + ".mp3")
    total = render.duration(base + ".mp3") + PAD
    product = _fetch(deal["image"])
    times = [1.8, 1.8, 1.8, 1.8]
    times.append(total - sum(times))
    with open(base + ".txt", "w") as f:
        for step, t in enumerate(times):
            png = f"{base}-{step}.png"
            slide(deal, script, stamp, product, step, png)
            f.write(f"file '{os.path.abspath(png).replace(os.sep, '/')}'\nduration {t:.2f}\n")
        f.write(f"file '{os.path.abspath(png).replace(os.sep, '/')}'\n")  # concat needs the last frame twice
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", base + ".txt",
                    "-i", base + ".mp3", "-map", "0:v", "-map", "1:a", "-vf", "fps=30,format=yuv420p",
                    "-af", f"apad=pad_dur={PAD}", "-t", f"{total:.2f}", "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", "19", "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-movflags", "+faststart", out],
                   check=True)
    return out


def comment(meta):
    """YouTube shows this link as plain text (links in Shorts comments aren't clickable), so keep it short."""
    return (f"Amazon link: https://www.amazon.com/dp/{meta['asin']}?tag=nicdav09-20\n\n"
            f"#ad {render.DISCLOSURE} Price can change.")


def body(meta, video_id, privacy):
    title = f"{meta['script']['name']} - {meta['pct']}% off #shorts"[:95]
    desc = "\n".join([
        f"Full video with the Amazon link: https://youtu.be/{video_id}", "",
        meta["script"]["line"], "",
        f"Price when checked ({meta['stamp']}): {meta['deal']['price']}. Prices change; check Amazon for today's price.", "",
        f"Amazon link: {meta['url']}", "",
        render.DISCLOSURE,
        "This video shows listing details only; it is not a hands-on review.", "",
        "#ad #amazondeals #shorts"])
    return {"snippet": {"title": title, "description": desc, "categoryId": "26",
                        "tags": ["amazon deals", "deals", "shorts"]},
            "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False},
            "paidProductPlacementDetails": {"hasPaidProductPlacement": True}}
