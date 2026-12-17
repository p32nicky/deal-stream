"""Choose tours worth five minutes: well reviewed, several described stops, enough photos. One per city, cities in rotation."""
import json, os
from tour import viator

IDS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cities.json")

CITIES = ["Rome", "Paris", "London", "New York City", "Barcelona", "Las Vegas", "Amsterdam", "Florence", "Dublin", "Athens",
          "Lisbon", "San Francisco", "Venice", "Edinburgh", "Tokyo", "Prague", "Cancun", "New Orleans", "Istanbul", "Vienna",
          "Kyoto", "Cairo", "Madrid", "Reykjavik", "Washington DC", "Bangkok", "Budapest", "Naples", "Seville", "Marrakech",
          "Cusco", "Milan", "Berlin", "Oahu", "Dubai", "Chicago", "Singapore", "Krakow", "Boston", "Sydney", "Porto",
          "Copenhagen", "Miami", "Santorini", "Hanoi", "Cape Town", "Munich", "Quebec City", "Queenstown", "Savannah"]
SKIP = ("transfer", "ticket only", "self-guided", "self guided", "audio guide", "rental", "photo shoot", "pass:", "shuttle")


def city_ids():
    """City name -> Viator destination id. Saved in cities.json; the full list is big and tightly rate limited."""
    if os.path.exists(IDS):
        return json.load(open(IDS))
    ids = {}
    for d in viator("/destinations")["destinations"]:
        if d["name"] in CITIES and d["type"] == "CITY" and d["destinationId"] < ids.get(d["name"], 10**9):  # lowest id = the famous one
            ids[d["name"]] = d["destinationId"]
    json.dump(ids, open(IDS, "w"), indent=1)
    return ids


def good(code):
    p = viator(f"/products/{code}")
    stops = p.get("itinerary", {}).get("itineraryItems") or []
    stop_words = sum(len((s.get("description") or "").split()) for s in stops)
    words = stop_words + len((p.get("description") or "").split()) + sum(
        len((x.get("otherDescription") or x.get("description") or "").split()) for k in ("inclusions", "exclusions", "additionalInfo") for x in p.get(k, []))
    return (p.get("status") == "ACTIVE" and p.get("itinerary", {}).get("itineraryType") == "STANDARD"
            and 3 <= len(stops) <= 8 and stop_words >= 300 and words >= 750 and len(p.get("images", [])) >= 10)


def pick(n, used_codes, recent_cities):
    """Up to n (city, code). Cities not featured lately come first."""
    ids = city_ids()
    order = sorted((c for c in CITIES if c in ids), key=lambda c: (recent_cities.index(c) + 1 if c in recent_cities else 0))
    out = []
    for city in order:
        if len(out) >= n:
            break
        rows = viator("/products/search", {"filtering": {"destination": str(ids[city]), "rating": {"from": 4.5}},
                                            "sorting": {"sort": "DEFAULT"}, "currency": "USD",
                                            "pagination": {"start": 1, "count": 40}}).get("products", [])
        tries = 0
        for x in rows:
            if (x["productCode"] in used_codes or x.get("reviews", {}).get("totalReviews", 0) < 300
                    or any(w in x["title"].lower() for w in SKIP)):
                continue
            tries += 1
            if tries > 12:
                break
            if good(x["productCode"]):
                out.append((city, x["productCode"]))
                print("picked", city, x["productCode"], x["title"][:70])
                break
        else:
            print("nothing suitable in", city)
    return out


if __name__ == "__main__":
    from creators import load_env
    load_env()
    ids = city_ids(); print("cities without an id:", [c for c in CITIES if c not in ids])
    pick(12, set(), [])
