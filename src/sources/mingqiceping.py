#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
@Author : bgzo
@Date : 2025-02-16
@Links : https://github.com/bgzo
"""
import datetime
import logging
import sys
from html import escape

from interceptor.request import MySession

logger = logging.getLogger(__name__)
session = MySession()

MINGQICEPING_API_URL = "https://uniapp.mingqiceping.com/wp-json/mingqiceping/v1/posts"
MINGQICEPING_SITE_URL = "https://mingqiceping.com"
MINGQICEPING_CATEGORY_ID = 62  # 测评专区 (cepingzhuanqu)

MINGQICEPING_REQUEST_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Content-Type": "application/json",
    "Referer": "https://mingqiceping.com/",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
}


def package_content(title, url, summary, timestamp):
    return {
        "title": title,
        "url": url,
        "summary": summary,
        "timestamp": timestamp,
    }


def parse_published_at(published_at):
    if not isinstance(published_at, str) or not published_at.strip():
        raise ValueError("published_at is required")

    normalized_time = published_at.strip().replace("Z", "+00:00")
    try:
        parsed_time = datetime.datetime.fromisoformat(normalized_time)
    except ValueError as error:
        raise ValueError("published_at must be a valid ISO 8601 string") from error

    return int(parsed_time.timestamp())


def build_summary(entry):
    featured_image = entry.get("featured_image") if isinstance(entry, dict) else None
    image_url = (
        featured_image.get("url") if isinstance(featured_image, dict) else None
    )
    if not isinstance(image_url, str) or not image_url.strip():
        logger.warning("Build mingqiceping summary without featured_image")
        return ""

    return f'<img src="{escape(image_url.strip(), quote=True)}"/>'


def map_post_entry(entry):
    if not isinstance(entry, dict):
        logger.warning("Skip mingqiceping entry because payload is not a dict")
        return None

    post_id = entry.get("id")
    title = entry.get("title")
    published_at = entry.get("published_at")

    if post_id is None or str(post_id).strip() == "":
        logger.warning("Skip mingqiceping entry because id is missing")
        return None

    if not isinstance(title, str) or not title.strip():
        logger.warning("Skip mingqiceping entry %s because title is missing", post_id)
        return None

    timestamp = parse_published_at(published_at)
    return package_content(
        title.strip(),
        f"{MINGQICEPING_SITE_URL}/pages/article-detail/index?id={post_id}",
        build_summary(entry),
        timestamp,
    )


def get_mingqiceping_post(limit=10):
    payload = {
        "category_ids": [MINGQICEPING_CATEGORY_ID],
        "page": 1,
        "per_page": max(1, int(limit)),
    }
    response = session.post(
        MINGQICEPING_API_URL,
        headers=MINGQICEPING_REQUEST_HEADERS,
        json=payload,
    )
    response.raise_for_status()

    data = response.json()
    posts = data.get("posts") if isinstance(data, dict) else None
    if posts is None:
        logger.warning("mingqiceping response does not contain posts list")
        return []

    if not isinstance(posts, list):
        logger.warning("mingqiceping response posts is not a list")
        return []

    content_list = []
    for post in posts:
        try:
            mapped_post = map_post_entry(post)
        except ValueError as error:
            logger.warning("Skip mingqiceping entry because date is invalid: %s", error)
            continue

        if mapped_post is not None:
            content_list.append(mapped_post)

    logger.info("Fetched %s mingqiceping entries", len(content_list))
    return content_list


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO, stream=sys.stdout)
    logging.info(get_mingqiceping_post())
