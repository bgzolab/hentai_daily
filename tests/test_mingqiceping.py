import json
import os
import sys

import pytest


ROOT = os.path.dirname(os.path.dirname(__file__))
SRC = os.path.join(ROOT, 'src')
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from sources.mingqiceping import (
    MINGQICEPING_API_URL,
    MINGQICEPING_REQUEST_HEADERS,
    build_summary,
    get_mingqiceping_post,
    map_post_entry,
    parse_published_at,
)


def load_debug(path):
    with open(path, 'r', encoding='utf-8') as file:
        return json.load(file)


class DummyResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


def test_parse_published_at_supports_iso8601():
    assert parse_published_at('2026-12-31T10:28:21+00:00') == 1798712901
    assert parse_published_at('2026-12-31T10:28:21Z') == 1798712901


@pytest.mark.parametrize('value', [None, '', 'not-a-date'])
def test_parse_published_at_rejects_invalid_value(value):
    with pytest.raises(ValueError):
        parse_published_at(value)


def test_build_summary_includes_featured_image():
    payload = load_debug(os.path.join(ROOT, 'debug', 'mingqiceping.json'))
    assert build_summary(payload['posts'][0]) == (
        '<img src="https://uniapp.mingqiceping.com/wp-content/uploads/2026/12/'
        'wallpaper_1.jpg"/>'
    )
    assert build_summary({
        'featured_image': {'url': 'https://example.com/a.jpg?x="1"'}
    }) == '<img src="https://example.com/a.jpg?x=&quot;1&quot;"/>'


def test_build_summary_handles_missing_featured_image():
    assert build_summary({}) == ''
    assert build_summary({'featured_image': {}}) == ''
    assert build_summary(None) == ''


def test_map_post_entry_returns_standard_shape():
    payload = load_debug(os.path.join(ROOT, 'debug', 'mingqiceping.json'))
    assert map_post_entry(payload['posts'][0]) == {
        'title': 'キテルキテル/KITERU KITERU【独角兽高级版】评测！——'
                 '“看似是螺旋绞肉机的高刺激，但实际是超爽的天选软榨杯！？”',
        'url': 'https://mingqiceping.com/pages/article-detail/index?id=20379',
        'summary': (
            '<img src="https://uniapp.mingqiceping.com/wp-content/uploads/2026/12/'
            'wallpaper_1.jpg"/>'
        ),
        'timestamp': 1798712901,
    }


def test_map_post_entry_skips_invalid_entries():
    payload = load_debug(os.path.join(ROOT, 'debug', 'mingqiceping.json'))
    valid = payload['posts'][0]
    assert map_post_entry(None) is None
    assert map_post_entry({**valid, 'id': None}) is None
    assert map_post_entry({**valid, 'id': ' '}) is None
    assert map_post_entry({**valid, 'title': None}) is None
    assert map_post_entry({**valid, 'title': ' '}) is None
    with pytest.raises(ValueError):
        map_post_entry({**valid, 'published_at': 'bad-date'})


def test_get_mingqiceping_post_requests_new_api(monkeypatch):
    payload = load_debug(os.path.join(ROOT, 'debug', 'mingqiceping.json'))

    def fake_post(url, headers=None, json=None):
        assert url == MINGQICEPING_API_URL
        assert headers == MINGQICEPING_REQUEST_HEADERS
        assert json == {'category_ids': [62], 'page': 1, 'per_page': 5}
        return DummyResponse(payload)

    monkeypatch.setattr('sources.mingqiceping.session.post', fake_post)

    result = get_mingqiceping_post(limit=5)
    assert len(result) == 5
    assert result[0]['url'] == (
        'https://mingqiceping.com/pages/article-detail/index?id=20379'
    )
    assert result[0]['timestamp'] == 1798712901


def test_get_mingqiceping_post_handles_malformed_response(monkeypatch):
    payload = load_debug(os.path.join(ROOT, 'debug', 'mingqiceping.json'))
    valid = payload['posts'][0]

    responses = [
        None,
        {'posts': 'not-a-list'},
        {'posts': [None, {**valid, 'published_at': 'bad-date'}, valid]},
    ]

    def fake_post(url, headers=None, json=None):
        return DummyResponse(responses.pop(0))

    monkeypatch.setattr('sources.mingqiceping.session.post', fake_post)

    assert get_mingqiceping_post(limit=0) == []
    assert get_mingqiceping_post() == []
    result = get_mingqiceping_post()
    assert len(result) == 1
    assert result[0]['url'] == (
        'https://mingqiceping.com/pages/article-detail/index?id=20379'
    )
