"""One-time: sign in to YouTube and save a refresh token to ~/secrets.env.

Needs YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET (a "Desktop app" OAuth client) in ~/secrets.env.
Opens your browser; you pick the channel and approve upload access.
"""
import os
from google_auth_oauthlib.flow import InstalledAppFlow
from creators import load_env

SCOPES = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube",  # edit live stream description
          "https://www.googleapis.com/auth/youtube.force-ssl"]  # comment on our Shorts
PATH = os.path.expanduser("~/secrets.env")

load_env()
cfg = {"installed": {"client_id": os.environ["YOUTUBE_CLIENT_ID"],
                     "client_secret": os.environ["YOUTUBE_CLIENT_SECRET"],
                     "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                     "token_uri": "https://oauth2.googleapis.com/token",
                     "redirect_uris": ["http://localhost"]}}
creds = InstalledAppFlow.from_client_config(cfg, SCOPES).run_local_server(port=0, prompt="consent",
                                                                           access_type="offline")
lines = [l for l in open(PATH, encoding="utf-8").read().splitlines() if not l.startswith("YOUTUBE_REFRESH_TOKEN=")]
lines.append("YOUTUBE_REFRESH_TOKEN=" + creds.refresh_token)
open(PATH, "w", encoding="utf-8").write("\n".join(lines) + "\n")

from googleapiclient.discovery import build
ch = build("youtube", "v3", credentials=creds).channels().list(part="snippet", mine=True).execute()
print("Signed in. Channel:", [c["snippet"]["title"] for c in ch.get("items", [])])
print("Refresh token saved to secrets.env as YOUTUBE_REFRESH_TOKEN")
