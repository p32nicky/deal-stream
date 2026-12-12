"""Amazon Creators API client (OAuth client credentials). Reads creds from env or secrets.env."""
import json, os, time, urllib.request, urllib.error

TOKEN_URL = "https://api.amazon.com/auth/o2/token"  # credential version 3.1 = NA
API = "https://creatorsapi.amazon/catalog/v1"
MARKET = "www.amazon.com"


def load_env(path=os.path.expanduser("~/secrets.env")):
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _post(url, body, headers=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


class Creators:
    def __init__(self):
        load_env()
        self.tag = os.environ.get("AMAZON_ASSOCIATE_TAG") or "nicdav09-20"
        self._tok, self._exp = None, 0

    def token(self):
        if time.time() > self._exp - 60:
            d = _post(TOKEN_URL, {"grant_type": "client_credentials",
                                  "client_id": os.environ["AMAZON_CREATORS_CLIENT_ID"],
                                  "client_secret": os.environ["AMAZON_CREATORS_CLIENT_SECRET"],
                                  "scope": "creatorsapi::default"})
            self._tok, self._exp = d["access_token"], time.time() + d.get("expires_in", 3600)
        return self._tok

    def call(self, op, body):
        body = {"partnerTag": self.tag, "marketplace": MARKET, **body}
        for attempt in range(4):
            try:
                time.sleep(1.1)  # stay under 1 request/second
                return _post(f"{API}/{op}", body, {"Authorization": "Bearer " + self.token(),
                                                   "x-marketplace": MARKET})
            except urllib.error.HTTPError as e:
                if e.code == 429 and attempt < 3:
                    time.sleep(5 * (attempt + 1))
                    continue
                raise RuntimeError(f"{op} {e.code}: {e.read().decode()[:400]}") from None

    def search(self, **kw):
        return self.call("searchItems", kw).get("searchResult", {}).get("items", [])


if __name__ == "__main__":
    c = Creators()
    items = c.search(keywords="kitchen", searchIndex="HomeAndKitchen", itemCount=2, minSavingPercent=20,
                     resources=["itemInfo.title", "itemInfo.features", "itemInfo.byLineInfo",
                                "images.primary.large", "offersV2.listings.price",
                                "offersV2.listings.availability", "offersV2.listings.dealDetails",
                                "customerReviews.starRating", "customerReviews.count"])
    print(json.dumps(items[:1], indent=1)[:3500])
