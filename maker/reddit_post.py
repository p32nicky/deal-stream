"""Post one deal video or Short to r/AmazonDealsHome (our own subreddit), channel links in the first comment.

Run often by reddit-post.yml. Each run posts at most one, and only if the last one is at least GAP_MIN old,
so posts stay about an hour apart. No state file: YouTube says what exists, the subreddit says what's posted.
Newest first; videos older than MAX_DAYS are never posted because their prices are stale.
"""
import datetime as dt, os, time
import praw
import set_stream_description

SUB = "AmazonDealsHome"
CHANNEL = "https://www.youtube.com/channel/UCQ0dYePkCk06lx1P_N2DIew"
GAP_MIN, MAX_DAYS = 50, 7
COMMENT = (f"More deal videos on our YouTube channel: {CHANNEL}\n\n"
           f"Live deal stream: {CHANNEL}/live\n\n"
           "The Amazon link is in the video description. #ad: this is our channel, and "
           "as an Amazon Associate I earn from qualifying purchases. Prices can change.")


def candidates(yt):
    """Public deal videos and Shorts from the stream, newest first: [(id, title)]."""
    ch = yt.channels().list(part="contentDetails", mine=True).execute()["items"][0]
    items = yt.playlistItems().list(part="contentDetails", maxResults=50,
                                    playlistId=ch["contentDetails"]["relatedPlaylists"]["uploads"]).execute()["items"]
    ids = ",".join(i["contentDetails"]["videoId"] for i in items)
    vids = yt.videos().list(part="snippet,status,liveStreamingDetails", id=ids).execute()["items"]
    cutoff = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=MAX_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = []
    for v in sorted(vids, key=lambda v: v["snippet"]["publishedAt"], reverse=True):
        s = v["snippet"]
        title = s["title"].replace("% off #shorts", "% off deal (Short)")
        if (v["status"]["privacyStatus"] == "public" and "liveStreamingDetails" not in v
                and s["publishedAt"] >= cutoff and "% off deal" in title and "tag=nicdav09-20" in s["description"]):
            out.append((v["id"], title))
    return out


def main():
    r = praw.Reddit(client_id=os.environ["REDDIT_CLIENT_ID"], client_secret=os.environ["REDDIT_CLIENT_SECRET"],
                    username=os.environ["REDDIT_USERNAME"], password=os.environ["REDDIT_PASSWORD"],
                    user_agent="deal-stream-poster/1.0", check_for_updates=False, ratelimit_seconds=600)
    sub = r.subreddit(SUB)
    ours = [p for p in sub.new(limit=300) if "youtu" in p.url]
    age = (time.time() - max((p.created_utc for p in ours), default=0)) / 60
    if age < GAP_MIN:
        print(f"last video post was {age:.0f} min ago; waiting")
        return
    seen = " ".join(p.url for p in ours)
    todo = [c for c in candidates(set_stream_description.youtube()) if c[0] not in seen]
    print(f"{len(todo)} waiting")
    for vid, title in todo:
        try:
            s = sub.submit(title=title[:300], url=f"https://www.youtube.com/watch?v={vid}", resubmit=False)
        except praw.exceptions.RedditAPIException as e:
            if "ALREADY_SUB" in str(e):  # posted before but since deleted: try the next one
                continue
            raise
        print(f"REDDIT https://www.reddit.com{s.permalink} {title}")
        s.reply(COMMENT)
        return


if __name__ == "__main__":
    main()
