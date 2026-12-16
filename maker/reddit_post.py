"""Post one deal video or Short to one of our subreddits, channel links in the first comment.

Run often by reddit-post.yml. Each run posts at most one, to the subreddit that has waited longest, and only if
its last video post is at least GAP_MIN old: about one an hour per subreddit, never both at once.
No state file: YouTube says what exists, each subreddit says what's already posted there.
Newest first; videos older than MAX_DAYS are never posted because their prices are stale.
"""
import datetime as dt, os, re, time
import praw
import set_stream_description

SUBS = ("AmazonDealsHome", "AmazonHomeDealz")
CHANNEL = "https://www.youtube.com/channel/UCQ0dYePkCk06lx1P_N2DIew"
GAP_MIN, MAX_DAYS = 50, 7
COMMENT = (f"More deal videos on our YouTube channel: {CHANNEL}\n\n"
           f"Live deal stream: {CHANNEL}/live\n\n"
           "The Amazon link is in the video description. #ad: this is our channel, and "
           "as an Amazon Associate I earn from qualifying purchases. Prices can change.")


def comment_for(title, description):
    """Links in a Short's YouTube description aren't clickable, so its Reddit comment carries the product link."""
    asin = re.search(r"/dp/([A-Z0-9]{10})", description)
    if "(Short)" not in title or not asin:
        return COMMENT
    link = f"Amazon link: https://www.amazon.com/dp/{asin[1]}?tag=nicdav09-20"
    return link + "\n\n" + COMMENT.replace("The Amazon link is in the video description. ", "")


def candidates(yt):
    """Public deal videos and Shorts from the stream, newest first: [(id, title, comment)]."""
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
            out.append((v["id"], title, comment_for(title, s["description"])))
    return out


def main():
    r = praw.Reddit(client_id=os.environ["REDDIT_CLIENT_ID"], client_secret=os.environ["REDDIT_CLIENT_SECRET"],
                    username=os.environ["REDDIT_USERNAME"], password=os.environ["REDDIT_PASSWORD"],
                    user_agent="deal-stream-poster/1.0", check_for_updates=False, ratelimit_seconds=600)
    queue = []
    for name in SUBS:
        sub = r.subreddit(name)
        try:
            ours = [p for p in sub.new(limit=300) if "youtu" in p.url]
        except Exception as e:  # one broken subreddit must not stop the other
            print(f"r/{name}: can't read, {type(e).__name__}")
            continue
        last = max((p.created_utc for p in ours), default=0)
        if time.time() - last < GAP_MIN * 60:
            print(f"r/{name}: last video post was {(time.time() - last) / 60:.0f} min ago; waiting")
        else:
            queue.append((last, name, sub, " ".join(p.url for p in ours)))
    if not queue:
        return
    videos = candidates(set_stream_description.youtube())
    for _, name, sub, seen in sorted(queue, key=lambda q: q[0]):
        todo = [c for c in videos if c[0] not in seen]
        print(f"r/{name}: {len(todo)} waiting")
        try:
            if post_one(sub, todo):
                return
        except Exception as e:
            print(f"r/{name}: post failed, {type(e).__name__} {str(e)[:200]}")


def post_one(sub, todo):
    for vid, title, comment in todo:
        try:
            s = sub.submit(title=title[:300], url=f"https://www.youtube.com/watch?v={vid}", resubmit=False)
        except praw.exceptions.RedditAPIException as e:
            if "ALREADY_SUB" in str(e):  # posted before but since deleted: try the next one
                continue
            raise
        print(f"REDDIT https://www.reddit.com{s.permalink} {title}")
        try:
            s.reply(comment)
        except Exception as e:
            print("comment failed", type(e).__name__, str(e)[:200])
        return True
    return False


if __name__ == "__main__":
    main()
