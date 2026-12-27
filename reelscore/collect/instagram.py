"""Read Instagram Reel metadata and optional owner insights through the Graph API."""
from __future__ import annotations

from typing import Callable

from . import http_get, now_iso

GRAPH = "https://graph.facebook.com/v25.0"
OWNER_METRICS = "reach,saved,shares,views,ig_reels_avg_watch_time,reels_skip_rate"
Get = Callable[[str, dict], dict]


def _reel_row(m: dict, niche: str, account: str, followers, stamp: str, source: str) -> dict:
    return {
        "posted_at": m.get("timestamp", ""), "platform": "instagram_reels", "niche": niche,
        "account": account, "post_id": m["id"], "url": m.get("permalink", ""), "duration_s": "",
        "caption": m.get("caption", "") or "", "followers": followers,
        "views": m.get("view_count", ""), "likes": m.get("like_count", ""),
        "comments": m.get("comments_count", ""), "collected_at": stamp, "source": source,
    }


def public(username: str, niche: str, ig_user_id: str, token: str, max_posts: int = 200,
           get: Get = http_get) -> list[dict]:
    media_fields = "id,caption,media_product_type,timestamp,like_count,comments_count,view_count,permalink"
    stamp, rows, after = now_iso(), [], None
    followers = ""
    while len(rows) < max_posts:
        edge = f"media.limit(50){'.after(' + after + ')' if after else ''}{{{media_fields}}}"
        bd = get(f"{GRAPH}/{ig_user_id}", {
            "fields": f"business_discovery.username({username}){{followers_count,{edge}}}",
            "access_token": token,
        })["business_discovery"]
        followers = bd.get("followers_count", followers)
        media = bd.get("media", {})
        for m in media.get("data", []):
            if m.get("media_product_type") == "REELS":
                rows.append(_reel_row(m, niche, username, followers, stamp, "ig_business_discovery"))
        after = media.get("paging", {}).get("cursors", {}).get("after")
        if not after or not media.get("data"):
            break
    return rows[:max_posts]


def _metric(item: dict):
    if "total_value" in item:
        return item["total_value"].get("value")
    vals = item.get("values") or [{}]
    return vals[0].get("value")


def owner(ig_user_id: str, niche: str, token: str, account: str, max_posts: int = 200,
          get: Get = http_get) -> list[dict]:
    stamp, rows, after = now_iso(), [], None
    prof = get(f"{GRAPH}/{ig_user_id}", {"fields": "followers_count", "access_token": token})
    followers = prof.get("followers_count", "")
    while len(rows) < max_posts:
        p = {"fields": "id,caption,media_product_type,timestamp,like_count,comments_count,permalink",
             "limit": 50, "access_token": token}
        if after:
            p["after"] = after
        page = get(f"{GRAPH}/{ig_user_id}/media", p)
        for m in page.get("data", []):
            if m.get("media_product_type") != "REELS":
                continue
            ins = get(f"{GRAPH}/{m['id']}/insights", {"metric": OWNER_METRICS, "access_token": token})
            got = {i["name"]: _metric(i) for i in ins.get("data", [])}
            row = _reel_row(m, niche, account, followers, stamp, "ig_owner_insights")
            watch_ms = got.get("ig_reels_avg_watch_time")
            row.update({"views": got.get("views", ""), "reach": got.get("reach", ""),
                        "saves": got.get("saved", ""), "shares": got.get("shares", ""),
                        "avg_watch_s": round(watch_ms / 1000, 2) if watch_ms else "",
                        "skip_rate": got.get("reels_skip_rate", "")})
            rows.append(row)
        after = page.get("paging", {}).get("cursors", {}).get("after")
        if not after or not page.get("data"):
            break
    return rows[:max_posts]
