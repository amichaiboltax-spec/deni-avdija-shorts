#!/usr/bin/env python3
"""Upload a finished Short to YouTube with the YouTube Data API v3 (OAuth2).

One-time setup (on your own computer, opens a browser):
    python upload_youtube.py --auth
This reads client_secrets.json and writes token.json (contains a refresh token - keep it secret).

Upload manually:
    python upload_youtube.py --video output/<run>/short.mp4 --meta output/<run>/short.json [--privacy public]

In CI, instead of files, set the secrets YOUTUBE_CLIENT_SECRETS_JSON and YOUTUBE_TOKEN_JSON
(the full text of client_secrets.json and token.json).
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

import config

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
RETRY_STATUS = {500, 502, 503, 504}


def _client_config() -> dict:
    env = os.getenv("YOUTUBE_CLIENT_SECRETS_JSON")
    if env:
        return json.loads(env)
    if not config.CLIENT_SECRETS_FILE.exists():
        sys.exit(f"Missing {config.CLIENT_SECRETS_FILE}. Download it from Google Cloud Console "
                 "(APIs & Services > Credentials > OAuth client ID > Desktop app).")
    return json.loads(config.CLIENT_SECRETS_FILE.read_text())


def get_credentials(interactive: bool = False) -> Credentials:
    creds = None
    env_token = os.getenv("YOUTUBE_TOKEN_JSON")
    if env_token:
        creds = Credentials.from_authorized_user_info(json.loads(env_token), SCOPES)
    elif config.TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(config.TOKEN_FILE), SCOPES)
    if creds and not creds.valid and creds.refresh_token:
        creds.refresh(Request())
        if not env_token:
            config.TOKEN_FILE.write_text(creds.to_json())
    if creds and creds.valid:
        return creds
    if not interactive:
        sys.exit("No valid YouTube token. Run `python upload_youtube.py --auth` once on your computer.")
    flow = InstalledAppFlow.from_client_config(_client_config(), SCOPES)
    creds = flow.run_local_server(port=0, prompt="consent", access_type="offline")
    config.TOKEN_FILE.write_text(creds.to_json())
    print(f"Saved {config.TOKEN_FILE}. For GitHub Actions, paste its content into the secret YOUTUBE_TOKEN_JSON.")
    return creds


def _clean_tags(tags: list[str]) -> list[str]:
    out, total = [], 0
    for t in tags:
        t = t.replace("#", "").replace("<", "").replace(">", "").strip()
        if not t or t in out:
            continue
        cost = len(t) + (2 if " " in t else 0) + 1
        if total + cost > 480:
            break
        out.append(t)
        total += cost
    return out


def upload(video: Path, meta: dict, privacy: str | None = None, thumbnail: Path | None = None) -> str:
    youtube = build("youtube", "v3", credentials=get_credentials(), cache_discovery=False)
    title = meta["title"][:100]
    description = meta.get("description", "")
    tags_line = " ".join(meta.get("hashtags", []))
    if tags_line and tags_line not in description:
        description = f"{description}\n\n{tags_line}"
    body = {
        "snippet": {
            "title": title,
            "description": description[:5000],
            "tags": _clean_tags(meta.get("tags", [])),
            "categoryId": config.YOUTUBE_CATEGORY_ID,
            "defaultLanguage": config.LANGUAGE,
            "defaultAudioLanguage": config.LANGUAGE,
        },
        "status": {
            "privacyStatus": privacy or config.YOUTUBE_PRIVACY,
            "selfDeclaredMadeForKids": False,
            "containsSyntheticMedia": os.getenv("YOUTUBE_SYNTHETIC_MEDIA", "false").lower() == "true",
        },
    }
    media = MediaFileUpload(str(video), mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response, attempt = None, 0
    while response is None:
        try:
            status, response = request.next_chunk(num_retries=5)   # also covers a dropped connection
            if status:
                print(f"  upload {int(status.progress() * 100)}%")
        except HttpError as e:
            if e.resp.status not in RETRY_STATUS or attempt >= 8:
                raise
            attempt += 1
            time.sleep(min(2 ** attempt + random.random(), 60))
    video_id = response["id"]
    print(f"Uploaded: https://youtube.com/shorts/{video_id}")
    if thumbnail and thumbnail.exists():
        try:  # custom thumbnails need a verified channel; ignore if not allowed
            youtube.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(str(thumbnail))).execute()
        except Exception as e:  # the video is already up: nothing here may make the run look failed, or it goes up again
            print(f"  thumbnail skipped: {str(e)[:200]}")
    return video_id


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--auth", action="store_true", help="one-time browser sign-in, writes token.json")
    ap.add_argument("--video", type=Path)
    ap.add_argument("--meta", type=Path, help="short.json with title/description/tags/hashtags")
    ap.add_argument("--privacy", choices=["private", "unlisted", "public"])
    ap.add_argument("--thumbnail", type=Path)
    a = ap.parse_args()
    if a.auth:
        get_credentials(interactive=True)
        return
    if not (a.video and a.meta):
        ap.error("--video and --meta are required (or use --auth)")
    upload(a.video, json.loads(a.meta.read_text(encoding="utf-8")), a.privacy, a.thumbnail)


if __name__ == "__main__":
    main()
