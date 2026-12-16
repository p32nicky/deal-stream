"""Post each uploaded deal video and Short to r/AmazonDealsHome (our own subreddit), channel links in the first comment.

Called by upload.py after the day's uploads. By hand: python reddit_post.py VIDEO_ID "Title"
Env: REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET, REDDIT_USERNAME, REDDIT_PASSWORD. Without them it does nothing.
"""
import os, sys, time

SUB = "AmazonDealsHome"
CHANNEL = "https://www.youtube.com/channel/UCQ0dYePkCk06lx1P_N2DIew"
GAP = 60  # seconds between posts, to stay clear of Reddit's rate limit
COMMENT = (f"More deal videos on our YouTube channel: {CHANNEL}\n\n"
           f"Live deal stream: {CHANNEL}/live\n\n"
           "The Amazon link is in the video description. #ad: this is our channel, and "
           "as an Amazon Associate I earn from qualifying purchases. Prices can change.")
KEYS = ("REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET", "REDDIT_USERNAME", "REDDIT_PASSWORD")


def post(videos):
    """videos: [(video_id, title)]. Returns how many were posted; never raises, so uploads are unaffected."""
    if not videos:
        return 0
    if not all(os.environ.get(k) for k in KEYS):
        print("reddit: no credentials, skipping")
        return 0
    done = 0
    try:
        import praw
        r = praw.Reddit(client_id=os.environ[KEYS[0]], client_secret=os.environ[KEYS[1]],
                        username=os.environ[KEYS[2]], password=os.environ[KEYS[3]],
                        user_agent="deal-stream-poster/1.0", check_for_updates=False,
                        ratelimit_seconds=600)  # if Reddit says slow down, wait and retry
        sub = r.subreddit(SUB)
    except Exception as e:
        print("reddit login failed", type(e).__name__)
        return 0
    for i, (vid, title) in enumerate(videos):
        if i:
            time.sleep(GAP)
        try:
            # resubmit=False: Reddit itself refuses a video that was already posted here
            s = sub.submit(title=title[:300], url=f"https://www.youtube.com/watch?v={vid}", resubmit=False)
            done += 1
            print(f"REDDIT https://www.reddit.com{s.permalink}")
            s.reply(COMMENT)
        except Exception as e:
            print("reddit failed", vid, type(e).__name__, str(e)[:200])
    print(f"{done} of {len(videos)} posted to r/{SUB}")
    return done


if __name__ == "__main__":
    sys.exit(0 if post([(sys.argv[1], sys.argv[2])]) else 1)
