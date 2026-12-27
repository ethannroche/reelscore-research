"""Read videos from a connected account through the TikTok Display API."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable

from . import http_post, now_iso

API = "https://open.tiktokapis.com/v2"
VIDEO_FIELDS = "id,create_time,title,video_description,duration,view_count,like_count,comment_count,share_count,share_url"
Post = Callable[[str, dict, dict, str], dict]


def collect(token: str, niche: str, account: str, followers="", max_videos: int = 200,
            post: Post = http_post) -> list[dict]:
    stamp, rows, cursor = now_iso(), [], None
    while len(rows) < max_videos:
        body = {"max_count": 20, **({"cursor": cursor} if cursor else {})}
        data = post(f"{API}/video/list/", {"fields": VIDEO_FIELDS}, body, token).get("data", {})
        for v in data.get("videos", []):
            rows.append({
                "posted_at": datetime.fromtimestamp(int(v["create_time"]), timezone.utc).isoformat(),
                "platform": "tiktok", "niche": niche, "account": account, "post_id": v["id"],
                "url": v.get("share_url", ""), "duration_s": v.get("duration", ""),
                "caption": (v.get("title") or v.get("video_description") or ""), "followers": followers,
                "views": v.get("view_count", ""), "likes": v.get("like_count", ""),
                "comments": v.get("comment_count", ""), "shares": v.get("share_count", ""),
                "collected_at": stamp, "source": "tiktok_display_api_v2",
            })
        cursor = data.get("cursor")
        if not data.get("has_more") or not data.get("videos"):
            break
    return rows[:max_videos]
