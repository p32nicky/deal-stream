"""Pull today's discounted, in-stock products from the Creators API."""
import datetime as dt
from creators import Creators

# (keywords, searchIndex). Broad gift/home/tech mix; 10 per build, rotated every 3 hours (each topic ~once a day).
QUERIES = [
    ("kitchen gadgets", "All"),
    ("air fryer", "All"),
    ("headphones", "All"),
    ("smart home", "All"),
    ("robot vacuum", "All"),
    ("power tools", "All"),
    ("home office", "All"),
    ("fitness equipment", "All"),
    ("camping gear", "All"),
    ("gaming accessories", "All"),
    ("coffee maker", "All"),
    ("bluetooth speaker", "All"),
    ("phone accessories", "All"),
    ("bedding", "All"),
    ("skin care tools", "All"),
    ("lego", "All"),
    ("board games", "All"),
    ("car accessories", "All"),
    ("pet supplies", "All"),
    ("cookware set", "All"),
    ("smart watch", "All"),
    ("led lights", "All"),
    ("electric toothbrush", "All"),
    ("luggage", "All"),
    ("wireless earbuds", "All"),
    ("portable charger", "All"),
    ("gaming mouse", "All"),
    ("mechanical keyboard", "All"),
    ("computer monitor", "All"),
    ("webcam", "All"),
    ("usb hub", "All"),
    ("ssd drive", "All"),
    ("tablet", "All"),
    ("e-reader", "All"),
    ("security camera", "All"),
    ("video doorbell", "All"),
    ("smart plug", "All"),
    ("wifi router", "All"),
    ("streaming device", "All"),
    ("soundbar", "All"),
    ("blender", "All"),
    ("stand mixer", "All"),
    ("knife set", "All"),
    ("food storage containers", "All"),
    ("water bottle", "All"),
    ("electric kettle", "All"),
    ("rice cooker", "All"),
    ("instant pot", "All"),
    ("vacuum cleaner", "All"),
    ("air purifier", "All"),
    ("humidifier", "All"),
    ("space heater", "All"),
    ("tower fan", "All"),
    ("storage organizer", "All"),
    ("shower head", "All"),
    ("bath towels", "All"),
    ("office chair", "All"),
    ("standing desk", "All"),
    ("desk lamp", "All"),
    ("backpack", "All"),
    ("wallet", "All"),
    ("sunglasses", "All"),
    ("running shoes", "All"),
    ("yoga mat", "All"),
    ("dumbbells", "All"),
    ("resistance bands", "All"),
    ("massage gun", "All"),
    ("hair dryer", "All"),
    ("hair straightener", "All"),
    ("electric shaver", "All"),
    ("beard trimmer", "All"),
    ("makeup brushes", "All"),
    ("cordless drill", "All"),
    ("tool set", "All"),
    ("flashlight", "All"),
    ("garden tools", "All"),
    ("grill accessories", "All"),
    ("outdoor furniture", "All"),
    ("toys for kids", "All"),
    ("baby gear", "All"),
    ("dog toys", "All"),
    ("cat toys", "All"),
    ("aquarium supplies", "All"),
    ("drone", "All"),
    ("camera accessories", "All"),
    ("tripod", "All"),
    ("ring light", "All"),
    ("printer", "All"),
]
RESOURCES = ["itemInfo.title", "itemInfo.features", "itemInfo.byLineInfo", "images.primary.large",
             "offersV2.listings.price", "offersV2.listings.availability", "offersV2.listings.dealDetails"]


def _first(d, *path):
    for p in path:
        if isinstance(d, list):
            d = d[0] if d else None
        elif isinstance(d, dict):
            d = d.get(p)
        if d is None:
            return None
    return d


def parse(item):
    lst = _first(item, "offersV2", "listings", 0)
    if not lst or _first(lst, "availability", "type") != "IN_STOCK":
        return None
    price = _first(lst, "price", "money", "amount")
    pct = _first(lst, "price", "savings", "percentage")
    img = _first(item, "images", "primary", "large", "url")
    if not (price and pct and img):
        return None
    return {
        "asin": item["asin"],
        "url": item["detailPageURL"],
        "title": _first(item, "itemInfo", "title", "displayValue") or "",
        "brand": _first(item, "itemInfo", "byLineInfo", "brand", "displayValue") or "",
        "features": (_first(item, "itemInfo", "features", "displayValues") or [])[:8],
        "price": _first(lst, "price", "money", "displayAmount"),
        "list_price": _first(lst, "price", "savingBasis", "money", "displayAmount"),
        "pct": int(pct),
        "badge": _first(lst, "dealDetails", "badge"),
        "deal_end": _first(lst, "dealDetails", "endTime"),
        "image": img,
    }


def fetch(max_items=60, n_queries=10, min_pct=25):
    c = Creators()
    slot = int(dt.datetime.now(dt.timezone.utc).timestamp() // 10800)  # new set of searches every 3 hours
    qs = [QUERIES[(slot * n_queries + i) % len(QUERIES)] for i in range(n_queries)]
    seen, out = set(), []
    for kw, idx in qs:
        try:
            items = c.search(keywords=kw, searchIndex=idx, itemCount=10, minSavingPercent=min_pct,
                             availability="Available", resources=RESOURCES)
        except RuntimeError as e:
            print("search failed:", kw, e)
            continue
        for it in items:
            p = parse(it)
            if p and p["pct"] >= min_pct and p["asin"] not in seen:
                seen.add(p["asin"])
                p["query"] = kw
                out.append(p)
        print(f"{kw}: {len(items)} items, total {len(out)}")
        if len(out) >= max_items:
            break
    return out[:max_items]
