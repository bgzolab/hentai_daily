import copy
import datetime
import json
import os
import sys

import pytest


ROOT = os.path.dirname(os.path.dirname(__file__))
SRC = os.path.join(ROOT, 'src')
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from sources.hikarinagi import (
    HIKARINAGI_API_URL,
    HIKARINAGI_REQUEST_HEADERS,
    build_hikarinagi_ics,
    build_ics_event,
    build_summary,
    escape_ics_text,
    fold_ics_line,
    get_cover_url,
    get_hikarinagi_posts,
    get_platform_names,
    get_preferred_title,
    map_galgame_entry,
    output_hikarinagi_ics,
    parse_release_datetime,
)


def load_debug(path):
    with open(path, 'r', encoding='utf-8') as file:
        return json.load(file)


def test_parse_release_datetime_supports_z_suffix_and_milliseconds():
    parsed = parse_release_datetime('2026-12-18T00:00:00.000Z')
    assert parsed == datetime.datetime(2026, 12, 18, tzinfo=datetime.timezone.utc)


@pytest.mark.parametrize('value', [None, '', 'not-a-date'])
def test_parse_release_datetime_rejects_invalid_value(value):
    with pytest.raises(ValueError):
        parse_release_datetime(value)


def test_get_cover_url_resolves_relative_and_external_urls():
    payload = load_debug(os.path.join(ROOT, 'debug', 'hikarinagi.json'))
    assert get_cover_url(payload['calendar']['items'][0]) == (
        'https://images.yurari.moe/images/a0dc26a3-2ecf-4f6e-a258-9568867d2ac1.webp'
    )
    assert get_cover_url({'covers': [{'media': {'src': 'https://cdn.example/a.png'}}]}) == (
        'https://cdn.example/a.png'
    )
    assert get_cover_url({'covers': [{'media': {'src': '//cdn.example/a.png'}}]}) == (
        'https://cdn.example/a.png'
    )
    assert get_cover_url({'covers': []}) is None
    assert get_cover_url(None) is None


def test_get_cover_url_skips_missing_media_src():
    assert get_cover_url({'covers': [{}]}) is None
    assert get_cover_url({'covers': [{'media': {'src': ' '}}]}) is None


def test_get_platform_names_maps_known_codes_and_keeps_unknown():
    payload = load_debug(os.path.join(ROOT, 'debug', 'hikarinagi.json'))
    item_with_multiple_platforms = next(
        item for item in payload['calendar']['items'] if item['id'] == 25405
    )
    assert get_platform_names(item_with_multiple_platforms) == ['Windows', 'DVD']
    assert get_platform_names({'platforms': ['win', 'ps4', None, '']}) == [
        'Windows',
        'ps4',
    ]
    assert get_platform_names({'platforms': 'win'}) == []


def test_build_summary_includes_cover_and_details():
    payload = load_debug(os.path.join(ROOT, 'debug', 'hikarinagi.json'))
    items = {item['id']: item for item in payload['calendar']['items']}
    assert build_summary(items[25410]) == (
        '<img src="https://images.yurari.moe/images/'
        'a0dc26a3-2ecf-4f6e-a258-9568867d2ac1.webp" />'
        '<p>アパタイト / 1980 JPY / Windows</p>'
    )
    assert build_summary(items[25405]) == (
        '<img src="https://images.yurari.moe/images/'
        'ce606674-1d1e-495a-a328-53d17e882e3f.webp" />'
        '<p>Guilty Nightmare Project / 3000 JPY / Windows/DVD</p>'
    )


def test_build_summary_handles_missing_cover_and_price():
    payload = load_debug(os.path.join(ROOT, 'debug', 'hikarinagi.json'))
    items = {item['id']: item for item in payload['calendar']['items']}
    assert build_summary(items[25531]) == '<p>Kazuhide Oka / Windows</p>'
    assert build_summary(None) == ''


def test_get_preferred_title_prefers_trans_title():
    assert get_preferred_title({
        'origin_title': 'original',
        'trans_title': ' translated ',
    }) == 'translated'
    assert get_preferred_title({
        'origin_title': ' original ',
        'trans_title': None,
    }) == 'original'
    assert get_preferred_title({'origin_title': ' ', 'trans_title': ''}) is None


def test_map_galgame_entry_returns_standard_shape():
    payload = load_debug(os.path.join(ROOT, 'debug', 'hikarinagi.json'))
    items = {item['id']: item for item in payload['calendar']['items']}
    assert map_galgame_entry(items[25411]) == {
        'title': '铁堡的灰烬之花',
        'url': 'https://www.hikarinagi.org/galgames/25411',
        'summary': (
            '<img src="https://images.yurari.moe/images/'
            '23e3bc54-d2c7-437a-bb16-0ec9f5f13c48.webp" />'
            '<p>VISUAL ARTS Scripts / 1200 JPY / Windows</p>'
        ),
        'timestamp': 1797552000,
    }
    mapped_without_translation = map_galgame_entry(items[25410])
    assert mapped_without_translation['title'] == (
        '憑いてる彼女はオカルト女子～俺しか見えてないのかよっ～'
    )
    assert mapped_without_translation['timestamp'] == 1796342400


def test_map_galgame_entry_skips_invalid_entries():
    payload = load_debug(os.path.join(ROOT, 'debug', 'hikarinagi.json'))
    valid = payload['calendar']['items'][0]
    assert map_galgame_entry(None) is None
    assert map_galgame_entry({**valid, 'id': None}) is None
    assert map_galgame_entry({**valid, 'origin_title': None, 'trans_title': None}) is None
    assert map_galgame_entry({**valid, 'release_date': None}) is None
    assert map_galgame_entry({**valid, 'release_date': 'not-a-date'}) is None


def test_get_hikarinagi_posts_filters_today_releases(monkeypatch):
    payload = load_debug(os.path.join(ROOT, 'debug', 'hikarinagi.json'))
    payload['calendar']['today'] = '2026-12-18'

    class DummyResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return payload

    def fake_get(url, headers=None):
        assert url == HIKARINAGI_API_URL
        assert headers == HIKARINAGI_REQUEST_HEADERS
        return DummyResponse()

    monkeypatch.setattr('sources.hikarinagi.session.get', fake_get)

    result = get_hikarinagi_posts()
    assert [entry['url'] for entry in result] == [
        'https://www.hikarinagi.org/galgames/25439',
        'https://www.hikarinagi.org/galgames/25364',
        'https://www.hikarinagi.org/galgames/25411',
        'https://www.hikarinagi.org/galgames/25412',
    ]
    assert all(entry['timestamp'] == 1797552000 for entry in result)


def test_get_hikarinagi_posts_skips_malformed_items(monkeypatch):
    payload = load_debug(os.path.join(ROOT, 'debug', 'hikarinagi.json'))
    valid_item = payload['calendar']['items'][0]
    payload = {
        'calendar': {
            'today': '2026-12-18',
            'items': [
                None,
                {**valid_item, 'id': 25439, 'release_date': 'bad-date'},
                {
                    **valid_item,
                    'id': 25364,
                    'release_date': '2026-12-18T00:00:00.000Z',
                    'origin_title': None,
                    'trans_title': None,
                },
                {
                    **valid_item,
                    'id': 25411,
                    'release_date': '2026-12-18T00:00:00.000Z',
                },
            ],
        },
    }

    class DummyResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return payload

    monkeypatch.setattr(
        'sources.hikarinagi.session.get',
        lambda url, headers=None: DummyResponse(),
    )

    result = get_hikarinagi_posts()
    assert [entry['url'] for entry in result] == [
        'https://www.hikarinagi.org/galgames/25411',
    ]


@pytest.mark.parametrize(
    'payload',
    [
        None,
        {},
        {'calendar': None},
        {'calendar': {}},
        {'calendar': {'today': '2026-12-18', 'items': None}},
    ],
)
def test_get_hikarinagi_posts_handles_missing_calendar_data(monkeypatch, payload):
    class DummyResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return copy.deepcopy(payload)

    monkeypatch.setattr(
        'sources.hikarinagi.session.get',
        lambda url, headers=None: DummyResponse(),
    )

    assert get_hikarinagi_posts() == []


def test_build_hikarinagi_ics_includes_all_month_events():
    payload = load_debug(os.path.join(ROOT, 'debug', 'hikarinagi.json'))
    ics = build_hikarinagi_ics(
        payload['calendar']['items'],
        dtstamp='20261216T000000Z',
    )
    assert ics.startswith('BEGIN:VCALENDAR\r\n')
    assert ics.endswith('END:VCALENDAR\r\n')
    assert '\n' not in ics.replace('\r\n', '')
    assert ics.count('BEGIN:VEVENT') == 19
    assert ics.count('END:VEVENT') == 19

    unfolded = ics.replace('\r\n ', '')
    assert 'DTSTAMP:20261216T000000Z\r\n' in unfolded
    assert 'UID:hikarinagi-25411@hentai.bgzo.cc\r\n' in unfolded
    assert 'DTSTART;VALUE=DATE:20261218\r\n' in unfolded
    assert 'DTEND;VALUE=DATE:20261219\r\n' in unfolded
    assert 'SUMMARY:铁堡的灰烬之花\r\n' in unfolded
    assert 'DESCRIPTION:VISUAL ARTS Scripts / 1200 JPY / Windows' in unfolded
    assert (
        '\\nhttps://www.hikarinagi.org/galgames/25411\\n' in unfolded
    )
    assert 'URL:https://www.hikarinagi.org/galgames/25411\r\n' in unfolded
    assert unfolded.index('DTSTART;VALUE=DATE:20261201') < unfolded.index(
        'DTSTART;VALUE=DATE:20261229'
    )


def test_escape_ics_text_and_fold_ics_line():
    assert escape_ics_text('a,b;c\\d\ne') == 'a\\,b\\;c\\\\d\\ne'
    long_line = 'SUMMARY:' + 'あ' * 40
    folded = fold_ics_line(long_line)
    assert folded != long_line
    for line in folded.split('\r\n'):
        assert len(line.encode('utf-8')) <= 75
    assert folded.replace('\r\n ', '') == long_line


def test_build_ics_event_skips_invalid_entries():
    assert build_ics_event(None, '20261216T000000Z') is None
    assert build_ics_event({'id': 1}, '20261216T000000Z') is None
    assert build_ics_event(
        {'id': 1, 'origin_title': 'x', 'release_date': 'bad'},
        '20261216T000000Z',
    ) is None
    assert build_ics_event(
        {'origin_title': 'x', 'release_date': '2026-12-18T00:00:00Z'},
        '20261216T000000Z',
    ) is None


def test_build_hikarinagi_ics_handles_invalid_items():
    ics = build_hikarinagi_ics(None, dtstamp='20261216T000000Z')
    assert ics.count('BEGIN:VEVENT') == 0
    assert ics.endswith('END:VCALENDAR\r\n')


def test_output_hikarinagi_ics_writes_file(tmp_path):
    payload = load_debug(os.path.join(ROOT, 'debug', 'hikarinagi.json'))
    target = tmp_path / 'hikarinagi.ics'
    output_hikarinagi_ics(payload['calendar']['items'], str(target))
    with open(target, 'r', encoding='utf-8', newline='') as file:
        text = file.read()
    assert text.startswith('BEGIN:VCALENDAR\r\n')
    assert text.count('BEGIN:VEVENT') == 19


def test_build_hikarinagi_ics_keeps_existing_events():
    payload = load_debug(os.path.join(ROOT, 'debug', 'hikarinagi.json'))
    items = payload['calendar']['items']
    old_ics = build_hikarinagi_ics([items[0]], dtstamp='20260101T000000Z')

    merged = build_hikarinagi_ics(
        [items[1]],
        dtstamp='20261216T000000Z',
        existing_ics=old_ics,
    )
    assert merged.count('BEGIN:VEVENT') == 2
    assert 'UID:hikarinagi-25410@hentai.bgzo.cc' in merged
    assert 'UID:hikarinagi-25349@hentai.bgzo.cc' in merged
    assert 'DTSTAMP:20260101T000000Z' in merged

    updated = {**items[0], 'trans_title': 'Updated Title'}
    replaced = build_hikarinagi_ics(
        [updated],
        dtstamp='20261217T000000Z',
        existing_ics=old_ics,
    )
    assert replaced.count('BEGIN:VEVENT') == 1
    assert 'SUMMARY:Updated Title' in replaced
    assert 'DTSTAMP:20261217T000000Z' in replaced
    assert 'DTSTAMP:20260101T000000Z' not in replaced


def test_output_hikarinagi_ics_appends_to_existing_file(tmp_path):
    payload = load_debug(os.path.join(ROOT, 'debug', 'hikarinagi.json'))
    items = payload['calendar']['items']
    target = tmp_path / 'hikarinagi.ics'

    output_hikarinagi_ics([items[0]], str(target))
    with open(target, 'r', encoding='utf-8', newline='') as file:
        assert file.read().count('BEGIN:VEVENT') == 1

    output_hikarinagi_ics([items[1]], str(target))
    with open(target, 'r', encoding='utf-8', newline='') as file:
        text = file.read()
    assert text.count('BEGIN:VEVENT') == 2
    assert 'UID:hikarinagi-25410@hentai.bgzo.cc' in text
    assert 'UID:hikarinagi-25349@hentai.bgzo.cc' in text
