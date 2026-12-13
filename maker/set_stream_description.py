"""Put today's numbered deal list into the description of the live (or about-to-start) broadcast.

Used by laptop_stream.py (and later the Oracle server) whenever a new loop is downloaded.
Needs the "youtube" OAuth scope (maker/yt_auth.py asks for it). Costs ~100 quota units per run.
"""
import os, sys
from creators import load_env

TAG = "tag=nicdav09-20"


def youtube():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    c = Credentials(None, refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"],
                    client_id=os.environ["YOUTUBE_CLIENT_ID"], client_secret=os.environ["YOUTUBE_CLIENT_SECRET"],
                    token_uri="https://oauth2.googleapis.com/token")
    return build("youtube", "v3", credentials=c, cache_discovery=False)


def update(text):
    if TAG not in text:
        raise ValueError("description has no affiliate links")
    yt = youtube()
    ids = []
    for status in ("active", "upcoming"):
        r = yt.liveBroadcasts().list(part="id", broadcastStatus=status, broadcastType="all", maxResults=5).execute()
        ids += [b["id"] for b in r.get("items", [])]
    if not ids:
        return "no live or upcoming broadcast"
    done = []
    for vid in ids:
        v = yt.videos().list(part="snippet", id=vid).execute()["items"][0]
        sn = v["snippet"]
        if sn.get("description") == text:
            continue
        body = {"id": vid, "snippet": {"title": sn["title"], "categoryId": sn["categoryId"], "description": text,
                                       "tags": sn.get("tags", []), "defaultLanguage": sn.get("defaultLanguage", "en")}}
        yt.videos().update(part="snippet", body=body).execute()
        done.append(vid)
    return f"updated {done}" if done else "already current"


TITLE = "Amazon Deals LIVE - fresh discounts every 3 hours"


def create_broadcast(text):
    """No broadcast exists (e.g. the last one auto-stopped while the laptop slept): make a public one,
    bind it to the default stream key and let auto-start take it live. ~150 quota units."""
    import datetime as dt
    yt = youtube()
    stream_id = yt.liveStreams().list(part="id", mine=True).execute()["items"][0]["id"]
    start = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    b = yt.liveBroadcasts().insert(part="snippet,status,contentDetails", body={
        "snippet": {"title": TITLE, "description": text, "scheduledStartTime": start},
        "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False},
        "contentDetails": {"enableAutoStart": True, "enableAutoStop": False, "enableDvr": True,
                           "latencyPreference": "low", "monitorStream": {"enableMonitorStream": False}},
    }).execute()
    yt.liveBroadcasts().bind(part="id", id=b["id"], streamId=stream_id).execute()
    try:  # category Education, and declare the paid promotion (affiliate links)
        yt.videos().update(part="snippet,paidProductPlacementDetails", body={
            "id": b["id"], "snippet": {"title": TITLE, "description": text, "categoryId": "27"},
            "paidProductPlacementDetails": {"hasPaidProductPlacement": True}}).execute()
    except Exception:
        pass
    return b["id"]


if __name__ == "__main__":
    load_env()
    print(update(open(sys.argv[1], encoding="utf-8").read()))
