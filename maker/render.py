"""Slides (Pillow), voice (edge-tts), and per-segment MP4s (ffmpeg) with stream-safe settings."""
import asyncio, io, os, subprocess, textwrap, urllib.request
import qrcode
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H = 1280, 720
VOICE = os.environ.get("TTS_VOICE", "en-US-AndrewNeural")
DISCLOSURE = "As an Amazon Associate I earn from qualifying purchases."
FONT_DIRS = ["C:/Windows/Fonts", "/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/truetype/liberation"]
FONT_FILES = {"bold": ["arialbd.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"],
              "reg": ["arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"]}
BG1, BG2 = (14, 18, 30), (32, 22, 52)
ACCENT, WHITE, MUTED = (255, 153, 0), (245, 245, 245), (170, 176, 190)

# Every segment uses identical encoding so the loop can be joined and relayed with -c copy.
ENC = ["-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage", "-pix_fmt", "yuv420p",
       "-r", "30", "-g", "60", "-keyint_min", "60", "-sc_threshold", "0",
       "-b:v", "1500k", "-maxrate", "2500k", "-bufsize", "5000k",
       "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2"]
# Stream segments: ~2500 kbps of real picture data. A light moving film grain keeps still slides from
# compressing to ~700 kbps (YouTube warns below 2500). Never use x264 filler/nal-hrd=cbr: YouTube then
# sits on "Preparing stream" forever.
LIVE_ENC = ["-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            "-r", "30", "-g", "60", "-keyint_min", "60", "-sc_threshold", "0",
            "-b:v", "2500k", "-maxrate", "3000k", "-bufsize", "6000k",
            "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2"]
GRAIN = ",noise=alls=5:allf=t"


def font(kind, size):
    for d in FONT_DIRS:
        for f in FONT_FILES[kind]:
            p = os.path.join(d, f)
            if os.path.exists(p):
                return ImageFont.truetype(p, size)
    return ImageFont.load_default(size)


def background():
    img = Image.new("RGB", (W, H), BG1)
    px = img.load()
    for y in range(H):
        for x in range(0, W, 4):
            t = (x / W * 0.6 + y / H * 0.4)
            c = tuple(int(BG1[i] + (BG2[i] - BG1[i]) * t) for i in range(3))
            for k in range(4):
                if x + k < W:
                    px[x + k, y] = c
    return img


_BG = None


def _bg():
    global _BG
    if _BG is None:
        _BG = background()
    return _BG.copy()


def wrap(draw, text, fnt, width):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=fnt) <= width:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def footer(d, label="#ad"):
    d.rectangle([0, H - 44, W, H], fill=(8, 10, 18))
    d.text((24, H - 33), f"{label}  ·  {DISCLOSURE}  ·  Links in description", font=font("reg", 19), fill=MUTED)


def product_slide(deal, script, stamp, path, number=None):
    img = _bg()
    d = ImageDraw.Draw(img)
    # product image on a white card
    raw = urllib.request.urlopen(urllib.request.Request(deal["image"], headers={"User-Agent": "Mozilla/5.0"}),
                                 timeout=30).read()
    prod = Image.open(io.BytesIO(raw)).convert("RGB")
    prod.thumbnail((400, 400))
    card = Image.new("RGB", (460, 460), "white")
    card.paste(prod, ((460 - prod.width) // 2, (460 - prod.height) // 2))
    shadow = Image.new("RGBA", (480, 480), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle([10, 10, 470, 470], 24, fill=(0, 0, 0, 140))
    img.paste(shadow.filter(ImageFilter.GaussianBlur(12)), (40, 90), shadow.filter(ImageFilter.GaussianBlur(12)))
    mask = Image.new("L", (460, 460), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, 460, 460], 22, fill=255)
    img.paste(card, (50, 100), mask)

    if number:  # matches the numbered list in the live stream description
        tag = f"DEAL #{number}"
        tf = font("bold", 30)
        tw = d.textlength(tag, font=tf)
        d.rounded_rectangle([50, 34, 50 + tw + 32, 82], 12, fill=WHITE)
        d.text((66, 40), tag, font=tf, fill=(20, 20, 20))
        d.text((50 + tw + 48, 46), "Link in description", font=font("reg", 22), fill=MUTED)

    x = 560
    # badge
    badge = f"{deal['pct']}% OFF"
    bf = font("bold", 34)
    bw = d.textlength(badge, font=bf)
    d.rounded_rectangle([x, 70, x + bw + 36, 124], 12, fill=ACCENT)
    d.text((x + 18, 77), badge, font=bf, fill=(20, 20, 20))
    if deal.get("badge"):
        d.text((x + bw + 56, 84), deal["badge"], font=font("reg", 24), fill=ACCENT)
    # name
    nf = font("bold", 44)
    y = 150
    for line in wrap(d, script["name"], nf, W - x - 40)[:2]:
        d.text((x, y), line, font=nf, fill=WHITE)
        y += 54
    # highlights
    hf = font("reg", 27)
    y += 14
    for h in script["highlights"][:3]:
        d.ellipse([x, y + 11, x + 10, y + 21], fill=ACCENT)
        d.text((x + 24, y), h, font=hf, fill=WHITE)
        y += 42
    # price
    y = max(y + 24, 430)
    pf = font("bold", 64)
    d.text((x, y), deal["price"], font=pf, fill=WHITE)
    if deal.get("list_price"):
        lx = x + d.textlength(deal["price"], font=pf) + 24
        lf = font("reg", 30)
        lt = f"List {deal['list_price']}"
        d.text((lx, y + 26), lt, font=lf, fill=MUTED)
        d.line([lx, y + 44, lx + d.textlength(lt, font=lf), y + 44], fill=MUTED, width=2)
    nf2 = font("reg", 18)
    for i, line in enumerate(wrap(d, f"Price as of {stamp}. Prices change - check Amazon for today's price.",
                                  nf2, W - x - 230)):
        d.text((x, y + 82 + i * 24), line, font=nf2, fill=MUTED)
    # QR
    qr = qrcode.make(deal["url"], box_size=4, border=2).convert("RGB").resize((150, 150), Image.NEAREST)
    img.paste(qr, (W - 190, H - 44 - 210))
    d.text((W - 178, H - 44 - 54), "Scan for deal", font=font("reg", 18), fill=MUTED)
    footer(d)
    img.save(path)


def title_slide(heading, sub, path):
    img = _bg()
    d = ImageDraw.Draw(img)
    hf, sf = font("bold", 64), font("reg", 30)
    y = 240
    for line in wrap(d, heading, hf, W - 160):
        d.text(((W - d.textlength(line, font=hf)) / 2, y), line, font=hf, fill=WHITE)
        y += 78
    y += 10
    for line in wrap(d, sub, sf, W - 200):
        d.text(((W - d.textlength(line, font=sf)) / 2, y), line, font=sf, fill=ACCENT)
        y += 42
    footer(d)
    img.save(path)


async def _tts(text, path):
    import edge_tts
    await edge_tts.Communicate(text, VOICE, rate="+4%").save(path)


def tts(text, path):
    for attempt in range(3):
        try:
            asyncio.run(_tts(text, path))
            if os.path.getsize(path) > 1000:
                return
        except Exception as e:  # network hiccups
            print("tts retry", e)
    raise RuntimeError("tts failed")


def duration(path):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                          "-of", "csv=p=0", path]).strip())


def segment(slide, audio, out, pad=0.9, live=False):
    dur = duration(audio) + pad
    # thin progress bar along the bottom of the slide
    vf = (f"[0:v]scale={W}:{H},format=yuv420p[b];color=c=0xFF9900:s={W}x6:r=30[bar];"
          f"[b][bar]overlay=x='-W+W*t/{dur:.2f}':y={H - 50}:eval=frame:shortest=1{GRAIN if live else ''}[v]")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", "30", "-i", slide, "-i", audio,
                    "-filter_complex", vf, "-map", "[v]", "-map", "1:a", "-af", f"apad=pad_dur={pad}",
                    "-t", f"{dur:.2f}", *(LIVE_ENC if live else ENC), out], check=True)
    return dur
