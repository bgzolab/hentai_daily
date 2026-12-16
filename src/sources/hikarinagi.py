import datetime
import logging
from html import escape

from interceptor.request import MySession


logger = logging.getLogger(__name__)
session = MySession()

HIKARINAGI_API_URL = "https://www.hikarinagi.org/api/pages/galgames/calendar"
HIKARINAGI_SITE_URL = "https://www.hikarinagi.org"
HIKARINAGI_IMAGE_HOST = "https://images.yurari.moe/"

HIKARINAGI_REQUEST_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.hikarinagi.org/galgames/calendar",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
    ),
}

PLATFORM_LABELS = {
    "win": "Windows",
    "swi": "Nintendo Switch",
    "mac": "macOS",
    "dvd": "DVD",
}


def package_content(title, url, summary, timestamp):
    return {
        "title": title,
        "url": url,
        "summary": summary,
        "timestamp": timestamp,
    }


def parse_release_datetime(release_date):
    if not isinstance(release_date, str) or not release_date.strip():
        raise ValueError("release_date is required")

    normalized_time = release_date.strip().replace("Z", "+00:00")

    try:
        return datetime.datetime.fromisoformat(normalized_time)
    except ValueError as error:
        raise ValueError("release_date must be a valid ISO 8601 string") from error


def get_cover_url(entry):
    covers = entry.get("covers") if isinstance(entry, dict) else None
    if not isinstance(covers, list) or not covers:
        return None

    cover = covers[0]
    media = cover.get("media") if isinstance(cover, dict) else None
    src = media.get("src") if isinstance(media, dict) else None
    if not isinstance(src, str) or not src.strip():
        return None

    src = src.strip()
    if src.startswith("http://") or src.startswith("https://"):
        return src
    if src.startswith("//"):
        return "https:" + src
    return HIKARINAGI_IMAGE_HOST + src.lstrip("/")


def get_platform_names(entry):
    platforms = entry.get("platforms") if isinstance(entry, dict) else None
    if not isinstance(platforms, list):
        return []

    names = []
    for platform in platforms:
        if not isinstance(platform, str) or not platform.strip():
            continue
        code = platform.strip()
        names.append(PLATFORM_LABELS.get(code, code))

    return names


def build_summary(entry):
    if not isinstance(entry, dict):
        entry = {}

    summary_parts = []

    cover_url = get_cover_url(entry)
    if cover_url:
        summary_parts.append(f'<img src="{escape(cover_url, quote=True)}" />')
    else:
        logger.warning("Build Hikarinagi summary without cover")

    details = []

    maker = entry.get("maker")
    if isinstance(maker, str) and maker.strip():
        details.append(maker.strip())

    price = entry.get("price")
    if isinstance(price, str) and price.strip():
        details.append(f"{price.strip()} JPY")

    platform_names = get_platform_names(entry)
    if platform_names:
        details.append("/".join(platform_names))

    if details:
        summary_parts.append(f"<p>{escape(' / '.join(details))}</p>")

    return "".join(summary_parts)


def get_preferred_title(entry):
    trans_title = entry.get("trans_title")
    if isinstance(trans_title, str) and trans_title.strip():
        return trans_title.strip()

    origin_title = entry.get("origin_title")
    if isinstance(origin_title, str) and origin_title.strip():
        return origin_title.strip()

    return None


def map_galgame_entry(entry):
    if not isinstance(entry, dict):
        logger.warning("Skip Hikarinagi entry because payload is not a dict")
        return None

    galgame_id = entry.get("id")
    if galgame_id is None:
        logger.warning("Skip Hikarinagi entry because id is missing")
        return None

    title = get_preferred_title(entry)
    if title is None:
        logger.warning("Skip Hikarinagi entry %s because title is missing", galgame_id)
        return None

    release_date = entry.get("release_date")
    if not isinstance(release_date, str) or not release_date.strip():
        logger.warning(
            "Skip Hikarinagi entry %s because release_date is missing",
            galgame_id,
        )
        return None

    try:
        timestamp = int(parse_release_datetime(release_date).timestamp())
    except ValueError as error:
        logger.warning(
            "Skip Hikarinagi entry %s because release_date is invalid: %s",
            galgame_id,
            error,
        )
        return None

    return package_content(
        title,
        f"{HIKARINAGI_SITE_URL}/galgames/{galgame_id}",
        build_summary(entry),
        timestamp,
    )


def get_hikarinagi_posts():
    response = session.get(HIKARINAGI_API_URL, headers=HIKARINAGI_REQUEST_HEADERS)
    response.raise_for_status()

    payload = response.json()
    calendar = payload.get("calendar") if isinstance(payload, dict) else None
    if not isinstance(calendar, dict):
        logger.warning("Hikarinagi response does not contain calendar")
        return []

    today = calendar.get("today")
    if not isinstance(today, str) or not today.strip():
        logger.warning("Hikarinagi calendar today is missing")
        return []

    items = calendar.get("items")
    if not isinstance(items, list):
        logger.warning("Hikarinagi calendar items is not a list")
        return []

    today = today.strip()
    content_list = []
    for entry in items:
        if not isinstance(entry, dict):
            logger.warning("Skip Hikarinagi entry because payload is not a dict")
            continue

        release_date = entry.get("release_date")
        try:
            release_day = parse_release_datetime(release_date).date().isoformat()
        except ValueError as error:
            logger.warning(
                "Skip Hikarinagi entry %s because release_date is invalid: %s",
                entry.get("id"),
                error,
            )
            continue

        if release_day != today:
            continue

        mapped_entry = map_galgame_entry(entry)
        if mapped_entry is not None:
            content_list.append(mapped_entry)

    logger.info("Fetched %s Hikarinagi entries", len(content_list))
    return content_list
