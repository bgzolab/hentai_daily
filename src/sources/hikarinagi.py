import datetime
import logging
import os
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


def get_detail_strings(entry):
    if not isinstance(entry, dict):
        entry = {}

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

    return details


def build_summary(entry):
    summary_parts = []

    cover_url = get_cover_url(entry)
    if cover_url:
        summary_parts.append(f'<img src="{escape(cover_url, quote=True)}" />')
    else:
        logger.warning("Build Hikarinagi summary without cover")

    details = get_detail_strings(entry)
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


def get_hikarinagi_calendar():
    response = session.get(HIKARINAGI_API_URL, headers=HIKARINAGI_REQUEST_HEADERS)
    response.raise_for_status()

    payload = response.json()
    calendar = payload.get("calendar") if isinstance(payload, dict) else None
    if not isinstance(calendar, dict):
        logger.warning("Hikarinagi response does not contain calendar")
        return None

    today = calendar.get("today")
    if not isinstance(today, str) or not today.strip():
        logger.warning("Hikarinagi calendar today is missing")
        return None

    items = calendar.get("items")
    if not isinstance(items, list):
        logger.warning("Hikarinagi calendar items is not a list")
        return None

    return today.strip(), items


def build_hikarinagi_posts(today, items):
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


def get_hikarinagi_posts():
    calendar = get_hikarinagi_calendar()
    if calendar is None:
        return []
    today, items = calendar
    return build_hikarinagi_posts(today, items)


def escape_ics_text(value):
    return (
        str(value)
        .replace("\\", "\\\\")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\n", "\\n")
        .replace(";", "\\;")
        .replace(",", "\\,")
    )


def fold_ics_line(line):
    if len(line.encode("utf-8")) <= 75:
        return line

    parts = []
    current = ""
    current_len = 0
    for char in line:
        char_len = len(char.encode("utf-8"))
        if current_len + char_len > 75:
            parts.append(current)
            current = " "
            current_len = 1
        current += char
        current_len += char_len
    parts.append(current)
    return "\r\n".join(parts)


def build_ics_event(entry, dtstamp):
    if not isinstance(entry, dict):
        return None

    galgame_id = entry.get("id")
    if galgame_id is None:
        return None

    title = get_preferred_title(entry)
    if title is None:
        return None

    try:
        release_date = parse_release_datetime(entry.get("release_date")).date()
    except ValueError:
        return None

    page_url = f"{HIKARINAGI_SITE_URL}/galgames/{galgame_id}"
    description_lines = []
    details = get_detail_strings(entry)
    if details:
        description_lines.append(" / ".join(details))
    description_lines.append(page_url)
    cover_url = get_cover_url(entry)
    if cover_url:
        description_lines.append(cover_url)
    description = "\n".join(description_lines)

    lines = [
        "BEGIN:VEVENT",
        f"UID:hikarinagi-{galgame_id}@hentai.bgzo.cc",
        f"DTSTAMP:{dtstamp}",
        f"DTSTART;VALUE=DATE:{release_date.strftime('%Y%m%d')}",
        f"DTEND;VALUE=DATE:{(release_date + datetime.timedelta(days=1)).strftime('%Y%m%d')}",
        f"SUMMARY:{escape_ics_text(title)}",
    ]
    if description:
        lines.append(f"DESCRIPTION:{escape_ics_text(description)}")
    lines.extend([
        f"URL:{page_url}",
        "END:VEVENT",
    ])
    return release_date, title, lines


def parse_ics_events(content):
    events = {}
    current = []
    normalized = (content or "").replace("\r\n ", "").replace("\n ", "")
    for line in normalized.splitlines():
        if line == "BEGIN:VEVENT":
            current = [line]
        elif current:
            current.append(line)
            if line == "END:VEVENT":
                uid = None
                dtstart = ""
                for event_line in current:
                    if event_line.startswith("UID:"):
                        uid = event_line[4:]
                    elif event_line.startswith("DTSTART"):
                        dtstart = event_line.rsplit(":", 1)[-1]
                if uid:
                    events[uid] = (dtstart, current)
                current = []
    return events


def build_hikarinagi_ics(items, dtstamp=None, existing_ics=None):
    if dtstamp is None:
        dtstamp = datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y%m%dT%H%M%SZ"
        )

    events = dict(parse_ics_events(existing_ics))
    if isinstance(items, list):
        for entry in items:
            event = build_ics_event(entry, dtstamp)
            if event is None:
                continue
            release_date, _, event_lines = event
            uid = next(
                (line[4:] for line in event_lines if line.startswith("UID:")),
                None,
            )
            if uid:
                events[uid] = (release_date.strftime("%Y%m%d"), event_lines)

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//bgzo//Hikarinagi Galgame Calendar//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:Hikarinagi Galgame Release Calendar",
        "X-WR-CALDESC:Galgame release dates from Hikarinagi",
    ]
    for _, (_, event_lines) in sorted(
        events.items(),
        key=lambda item: (item[1][0], item[0]),
    ):
        lines.extend(event_lines)
    lines.append("END:VCALENDAR")

    return "".join(
        fold_ics_line(line) + "\r\n" for line in lines
    )


def output_hikarinagi_ics(items, feed_filename="api/feeds/hikarinagi.ics"):
    existing_ics = None
    if os.path.exists(feed_filename):
        try:
            with open(feed_filename, "r", encoding="utf-8", newline="") as file:
                existing_ics = file.read()
        except OSError as error:
            logger.warning("Failed to read existing Hikarinagi ICS feed: %s", error)

    content = build_hikarinagi_ics(items, existing_ics=existing_ics)
    os.makedirs(os.path.dirname(feed_filename), exist_ok=True)
    with open(feed_filename, "w", encoding="utf-8", newline="") as file:
        file.write(content)
    logger.info("Output Hikarinagi ICS feed successfully")
