"""Upload today's top product clips as standalone YouTube videos.

Reads out/<date>/uploads.json + clips/, skips ASINs listed in uploaded.json (uploaded in the last 30 days),
uploads up to --n (default 6: YouTube's free API quota allows about 6 uploads a day).
Env: YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN. YT_PRIVACY (default public).
"""
import argparse, datetime as dt, json, os, sys
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload
from creators import load_env

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "uploaded.json")
TAG = os.environ.get("AMAZON_ASSOCIATE_TAG", "nicdav09-20")


def yt():
    load_env()
    c = Credentials(None, refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"],
                    client_id=os.environ["YOUTUBE_CLIENT_ID"], client_secret=os.environ["YOUTUBE_CLIENT_SECRET"],
                    token_uri="https://oauth2.googleapis.com/token")
    return build("youtube", "v3", credentials=c, cache_discovery=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True, help="out/<date> folder with uploads.json and clips/")
    ap.add_argument("--n", type=int, default=5)
    a = ap.parse_args()

    state = json.load(open(STATE)) if os.path.exists(STATE) else {}
    cutoff = (dt.date.today() - dt.timedelta(days=30)).isoformat()
    state = {k: v for k, v in state.items() if v >= cutoff}
    metas = json.load(open(os.path.join(a.dir, "uploads.json")))
    # --n is a daily cap, whoever triggers the run (late GitHub timer, laptop, server): never exceed it
    left = max(0, a.n - sum(1 for v in state.values() if v == dt.date.today().isoformat()))
    if not left:
        print(f"already uploaded {a.n} today")
        return
    todo = [m for m in metas if m["asin"] not in state and f"tag={TAG}" in m["description"]][:left]
    if not todo:
        print("nothing new to upload")
        return

    api = yt()
    privacy = os.environ.get("YT_PRIVACY", "public")
    done = 0
    for m in todo:
        body = {
            "snippet": {"title": m["title"], "description": m["description"], "categoryId": "26",
                        "tags": ["amazon deals", "deals", "sale", "discount"]},
            "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False},
            "paidProductPlacementDetails": {"hasPaidProductPlacement": True},
        }
        media = MediaFileUpload(os.path.join(a.dir, "clips", m["asin"] + ".mp4"), mimetype="video/mp4",
                                resumable=True)
        try:
            r = api.videos().insert(part="snippet,status,paidProductPlacementDetails", body=body,
                                    media_body=media).execute()
        except HttpError as e:
            if e.resp.status == 403 and "quota" in str(e).lower():
                print("daily quota used up; stopping")
                break
            print("upload failed", m["asin"], e)
            continue
        state[m["asin"]] = dt.date.today().isoformat()
        done += 1
        print(f"UPLOADED https://youtu.be/{r['id']} [{r['status']['privacyStatus']}] {m['title']}")
    json.dump(state, open(STATE, "w"), indent=1, sort_keys=True)
    print(f"{done} uploaded")
    if done == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
