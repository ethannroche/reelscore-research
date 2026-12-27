"""Read YouTube video metadata with the Data API v3.

Use duration up to 180 seconds as a proxy for short videos. This may include
regular uploads. The filter does not verify platform classification.
"""
from __future__ import annotations

import re
from typing import Callable

from . import http_get, now_iso

API = "https://www.googleapis.com/youtube/v3"
SHORT_MAX_S = 180
_DUR = re.compile(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?")

Get = Callable[[str, dict], dict]


def iso_duration(s: str) -> float:
    m = _DUR.fullmatch(s or "")
    if not m:
        return 0.0
    d, h, mi, se = (int(x or 0) for x in m.groups())
    return float(d * 86400 + h * 3600 + mi * 60 + se)


def channel(handle_or_id: str, key: str, get: Get = http_get) -> dict:
    params = {"part": "contentDetails,statistics,snippet", "key": key}
    if handle_or_id.startswith("UC"):
        params["id"] = handle_or_id
    else:
        params["forHandle"] = handle_or_id if handle_or_id.startswith("@") else "@" + handle_or_id
    items = get(f"{API}/channels", params).get("items") or []
    if not items:
        raise LookupError(f"no YouTube channel for {handle_or_id}")
    return items[0]


def collect(handle_or_id: str, niche: str, key: str, max_videos: int = 200, get: Get = http_get) -> list[dict]:
    ch = channel(handle_or_id, key, get)
    uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    followers = ch.get("statistics", {}).get("subscriberCount", "")
    account = ch.get("snippet", {}).get("customUrl") or handle_or_id
    ids: list[str] = []
    token = None
    while len(ids) < max_videos:
        p = {"part": "contentDetails", "playlistId": uploads, "maxResults": 50, "key": key}
        if token:
            p["pageToken"] = token
        page = get(f"{API}/playlistItems", p)
        ids += [it["contentDetails"]["videoId"] for it in page.get("items", [])]
        token = page.get("nextPageToken")
        if not token:
            break
    ids = ids[:max_videos]
    stamp, rows = now_iso(), []
    for i in range(0, len(ids), 50):
        batch = get(f"{API}/videos", {"part": "snippet,contentDetails,statistics",
                                      "id": ",".join(ids[i:i + 50]), "key": key})
        for v in batch.get("items", []):
            dur = iso_duration(v["contentDetails"].get("duration", ""))
            if not 0 < dur <= SHORT_MAX_S:
                continue
            st, sn = v.get("statistics", {}), v.get("snippet", {})
            rows.append({
                "posted_at": sn.get("publishedAt", ""), "platform": "youtube_shorts", "niche": niche,
                "account": account, "post_id": v["id"], "url": f"https://www.youtube.com/shorts/{v['id']}",
                "duration_s": dur, "caption": (sn.get("title", "") + "\n" + sn.get("description", "")).strip(),
                "followers": followers, "views": st.get("viewCount", ""), "likes": st.get("likeCount", ""),
                "comments": st.get("commentCount", ""), "collected_at": stamp, "source": "youtube_data_api_v3",
            })
    return rows


def discover(query: str, key: str, max_channels: int = 50, get: Get = http_get) -> list[dict]:
    """Rank channels by the number of matching search results."""
    seen: dict[str, dict] = {}
    token = None
    for _ in range(4):
        p = {"part": "snippet", "q": query, "type": "video", "videoDuration": "short",
             "maxResults": 50, "key": key}
        if token:
            p["pageToken"] = token
        page = get(f"{API}/search", p)
        for it in page.get("items", []):
            sn = it.get("snippet", {})
            cid = sn.get("channelId")
            if cid:
                hit = seen.setdefault(cid, {"channel_id": cid, "title": sn.get("channelTitle", ""), "hits": 0})
                hit["hits"] += 1
        token = page.get("nextPageToken")
        if not token or len(seen) >= max_channels:
            break
    return sorted(seen.values(), key=lambda c: -c["hits"])[:max_channels]
