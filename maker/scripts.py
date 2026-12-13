"""Gemini writes short, factual narration for each deal. No first-hand claims."""
import json, os, time, urllib.request, urllib.error

MODELS = ["gemini-flash-latest", "gemini-flash-lite-latest"]
PROMPT = """You write narration for a 24/7 YouTube live stream that shows Amazon deals.
For EACH product below, return an object with:
- "asin": the asin given
- "name": a clean short product name, max 42 characters, no marketing fluff
- "highlights": exactly 3 short factual highlights from the features, each max 38 characters
- "line": 2 or 3 spoken sentences, 25 to 45 words, saying what it is, who it suits, and the discount percent.
- "about": a written paragraph of 90 to 140 words for the video description: what the product is, what it does,
  the main features and specs from the listing, and who it suits. Third person, factual, no price.
- "details": 4 to 6 bullet strings, each max 90 characters, covering specific specs from the features
  (sizes, materials, capacity, compatibility, what is included).
- "tags": 3 to 5 lowercase search hashtags without the # sign, e.g. "phonestand", single words only.

Strict rules:
- Use ONLY facts in the title and features. Never invent specs.
- Never claim to have used, tested, tried or reviewed it. No "I love", "in my experience", "we tested".
- No superlatives like "best" or "perfect". No health or safety claims.
- Do not say the dollar price (prices change). You may say the percent off, e.g. "about 38 percent off".
- Plain conversational English, no emojis, no hashtags.
Return a JSON array only.

Products:
"""


def _gemini(prompt):
    key = os.environ["GEMINI_API_KEY"]
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.6}}
    last = None
    for model in MODELS:
        for attempt in range(3):
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
            req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json"})
            try:
                d = json.load(urllib.request.urlopen(req, timeout=120))
                return json.loads(d["candidates"][0]["content"]["parts"][0]["text"])
            except urllib.error.HTTPError as e:
                last = f"{model} {e.code}"
                if e.code in (429, 500, 503):
                    time.sleep(20 * (attempt + 1))
                    continue
                break
            except (KeyError, json.JSONDecodeError) as e:
                last = f"{model} bad output {e}"
            except (TimeoutError, urllib.error.URLError, OSError) as e:  # slow/dropped connection: retry
                last = f"{model} {type(e).__name__}"
                time.sleep(10 * (attempt + 1))
    raise RuntimeError(f"Gemini failed: {last}")


BANNED = ("i tried", "i tested", "i love", "we tested", "my experience", "i've used", "i use", "best ")


def write(deals, chunk=15):
    out = {}
    for i in range(0, len(deals), chunk):
        part = [{"asin": d["asin"], "title": d["title"], "brand": d["brand"],
                 "features": [f[:400] for f in d["features"]], "percent_off": d["pct"]}
                for d in deals[i:i + chunk]]
        try:
            rows = _gemini(PROMPT + json.dumps(part, ensure_ascii=False))
        except RuntimeError as e:  # one bad chunk shouldn't sink the whole build
            print("narration chunk skipped:", e)
            continue
        for row in rows:
            text = " ".join([row.get("line", ""), row.get("about", ""), *row.get("details", [])]).lower()
            if any(b in text for b in BANNED):
                continue  # drop anything that slipped a first-hand claim
            out[row["asin"]] = row
        time.sleep(4)
    return out
