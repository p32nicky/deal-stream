"""YouTube access for the Tours Explorer channel only. Every call path checks the channel first, so a wrong
sign-in can never post tours to the Amazon deals channel.

One-time sign-in:  python yt.py signin     (saves TOURS_YOUTUBE_REFRESH_TOKEN to ~/secrets.env)
"""
import datetime as dt, os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "maker"))
from creators import load_env

CHANNEL = "UCuv8OabRsCcl-FelTNGirnQ"
SECRETS = os.path.expanduser("~/secrets.env")
TITLE = "World Tours LIVE - one tour at a time, stop by stop"
SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube",
          "https://www.googleapis.com/auth/youtube.force-ssl"]
_api = None


def _channel(api):
    items = api.channels().list(part="snippet", mine=True).execute().get("items", [])
    return (items[0]["id"], items[0]["snippet"]["title"]) if items else (None, "no channel")


def api():
    global _api
    if _api is None:
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
        load_env()
        c = Credentials(None, refresh_token=os.environ["TOURS_YOUTUBE_REFRESH_TOKEN"],
                        client_id=os.environ["YOUTUBE_CLIENT_ID"], client_secret=os.environ["YOUTUBE_CLIENT_SECRET"],
                        token_uri="https://oauth2.googleapis.com/token")
        a = build("youtube", "v3", credentials=c, cache_discovery=False)
        if _channel(a)[0] != CHANNEL:
            raise RuntimeError("signed in to the wrong channel; run: python yt.py signin")
        _api = a
    return _api


def _stream():
    """The channel's reusable ingest stream (id, key)."""
    items = api().liveStreams().list(part="id,cdn", mine=True).execute().get("items", [])
    if not items:
        items = [api().liveStreams().insert(part="snippet,cdn,contentDetails", body={
            "snippet": {"title": "Tours stream"}, "contentDetails": {"isReusable": True},
            "cdn": {"ingestionType": "rtmp", "resolution": "variable", "frameRate": "variable"}}).execute()]
    return items[0]["id"], items[0]["cdn"]["ingestionInfo"]["streamName"]


def stream_key():
    """Straight from YouTube when signed in, so a reset key is picked up by itself; else the saved one."""
    try:
        return _stream()[1]
    except Exception:
        load_env()
        return os.environ.get("TOURS_STREAM_KEY")


def broadcasts():
    out = []
    for st in ("active", "upcoming"):
        out += api().liveBroadcasts().list(part="id,status", broadcastStatus=st, broadcastType="all").execute().get("items", [])
    return out


def state():
    s = [b["status"]["lifeCycleStatus"] for b in broadcasts()]
    return "live" if "live" in s else ("ready" if "ready" in s else None)


def update(text):
    done = []
    for b in broadcasts():
        sn = api().videos().list(part="snippet", id=b["id"]).execute()["items"][0]["snippet"]
        if sn.get("description") != text or sn["title"] != TITLE:
            api().videos().update(part="snippet", body={"id": b["id"], "snippet": {
                "title": TITLE, "categoryId": "19", "description": text, "defaultLanguage": "en"}}).execute()
            done.append(b["id"])
    return f"updated {done}" if done else "already current"


def create_broadcast(text):
    sid, _ = _stream()
    start = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
    b = api().liveBroadcasts().insert(part="snippet,status,contentDetails", body={
        "snippet": {"title": TITLE, "description": text, "scheduledStartTime": start},
        "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False},
        "contentDetails": {"enableAutoStart": True, "enableAutoStop": False, "enableDvr": True,
                           "latencyPreference": "low", "monitorStream": {"enableMonitorStream": False}}}).execute()
    api().liveBroadcasts().bind(part="id", id=b["id"], streamId=sid).execute()
    try:
        api().videos().update(part="snippet,paidProductPlacementDetails", body={
            "id": b["id"], "snippet": {"title": TITLE, "description": text, "categoryId": "19"},
            "paidProductPlacementDetails": {"hasPaidProductPlacement": True}}).execute()
    except Exception:
        pass
    return b["id"]


def video_text(t):
    stops = [x["heading"] for x in t["segments"] if x["kind"] == "stop"]
    get = lambda k: next((x["line"] for x in t["segments"] if x["kind"] == k), "")
    title = f"{t['name']}: What You See, Stop by Stop"
    title = title if len(title) <= 95 else t["name"][:95]
    lines = [f"Check dates and today's price: {t['url']}", "I earn a commission if you book through this link. #ad", "",
             get("intro"), "", "Stops:", *[f"{n}. {s}" for n, s in enumerate(stops, 1)], "",
             "What's included:", get("included"), "", "Before you go:", get("know"), "",
             f"Rated {t['rating']} / 5 from {t['reviews']:,} reviews when checked on {t['checked']}."
             + (f" From ${t['price']:,.0f} that day; prices change." if t.get("price") else ""),
             f"Tour operator: {t['operator']}" if t.get("operator") else "", "",
             "Made from the Viator listing with an AI voice. I have not taken this tour myself.", "",
             "#travel #tours #" + "".join(ch for ch in t["city"].lower() if ch.isalnum())]
    return title.replace("<", "").replace(">", ""), "\n".join(lines).replace("<", "").replace(">", "")[:4900]


def upload(t, path, privacy="public"):
    from googleapiclient.http import MediaFileUpload
    title, desc = video_text(t)
    r = api().videos().insert(part="snippet,status,paidProductPlacementDetails", body={
        "snippet": {"title": title, "description": desc, "categoryId": "19", "tags": ["travel", "tours", t["city"], "things to do"]},
        "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False},
        "paidProductPlacementDetails": {"hasPaidProductPlacement": True}},
        media_body=MediaFileUpload(path, mimetype="video/mp4", resumable=True)).execute()
    return r["id"]


def upload_short(t, path, full_id, privacy="public"):
    from googleapiclient.http import MediaFileUpload
    title = f"{t['name']} in {t['city']}" if t["city"].lower() not in t["name"].lower() else t["name"]
    stops = [x["heading"] for x in t["segments"] if x["kind"] == "stop"]
    desc = "\n".join([f"Full tour, stop by stop: https://youtu.be/{full_id}", f"Dates and today's price: {t['url']}",
                      "I earn a commission if you book through this link. #ad", "", "Stops: " + ", ".join(stops), "",
                      "Made from the Viator listing with an AI voice. I have not taken this tour myself.", "", "#shorts #travel #tours"])
    clean = lambda x: x.replace("<", "").replace(">", "")
    r = api().videos().insert(part="snippet,status,paidProductPlacementDetails", body={
        "snippet": {"title": clean(title)[:88] + " #shorts", "description": clean(desc)[:4900], "categoryId": "19",
                    "tags": ["travel", "tours", t["city"]]},
        "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False},
        "paidProductPlacementDetails": {"hasPaidProductPlacement": True}},
        media_body=MediaFileUpload(path, mimetype="video/mp4", resumable=True)).execute()
    if privacy != "private":
        try:
            api().commentThreads().insert(part="snippet", body={"snippet": {"videoId": r["id"], "topLevelComment": {"snippet": {
                "textOriginal": f"{t['name']}, dates and today's price: {t['url']}\n#ad I earn a commission if you book through this link."}}}}).execute()
        except Exception as e:
            print("comment failed", type(e).__name__, str(e)[:200])
    return r["id"]


def signin():
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build
    load_env()
    cfg = {"installed": {"client_id": os.environ["YOUTUBE_CLIENT_ID"], "client_secret": os.environ["YOUTUBE_CLIENT_SECRET"],
                         "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                         "token_uri": "https://oauth2.googleapis.com/token", "redirect_uris": ["http://localhost"]}}
    creds = InstalledAppFlow.from_client_config(cfg, SCOPES).run_local_server(port=0, prompt="select_account consent", access_type="offline")
    cid, name = _channel(build("youtube", "v3", credentials=creds))
    if cid != CHANNEL:
        sys.exit(f"That was the channel '{name}', not Tours Explorer. Nothing saved. Run it again and pick Tours Explorer.")
    lines = [l for l in open(SECRETS, encoding="utf-8").read().splitlines() if not l.startswith("TOURS_YOUTUBE_REFRESH_TOKEN=")]
    open(SECRETS, "w", encoding="utf-8").write("\n".join(lines + ["TOURS_YOUTUBE_REFRESH_TOKEN=" + creds.refresh_token]) + "\n")
    print(f"Signed in as {name}. Saved.")


if __name__ == "__main__" and sys.argv[1:] == ["signin"]:
    signin()
