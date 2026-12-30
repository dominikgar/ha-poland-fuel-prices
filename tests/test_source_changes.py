"""Regressions for redesigned market cards and renamed/incomplete official teasers."""
import asyncio
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

from bs4 import BeautifulSoup
import pytest
from test_parser import p, ROOT, MARKET
from test_freshness import load_coordinator, Hass, Store

MODERN = (ROOT / 'tests/market_modern.html').read_text()
URL = 'https://www.gov.pl/web/energia/minister-energii-podal-maksymalne-ceny-detaliczne-paliw-obowiazujace-11-grudnia-2026-r'
TITLE = 'Minister Energii podał maksymalne ceny detaliczne paliw obowiązujące 11 grudnia 2026 r.'
TEASER = 'Benzyna 95 – 5,94 zł/l, benzyna 98 – 6,53 zł/l, olej napędowy – 6,99.'
LISTING = f'<ul><li><span class="date">10.12.2026</span><div class="title"><a href="{URL}">{TITLE}</a></div><div class="intro">{TEASER}</div></li></ul>'
DETAIL = f'<article><h2>{TITLE}</h2><p>{TEASER}</p><div class="editor-content"><ul><li>benzyna 95 – 5,94 zł/l</li><li>benzyna 98 – 6,53 zł/l</li><li>olej napędowy – 6,99 zł/l</li></ul></div></article>'


def test_redesigned_market_and_missing_premium_do_not_hide_other_fuels():
    data = p.parse_market(MODERN)
    assert data['prices']['pb']['avg'] == 5.74
    assert data['prices']['pb']['regional_min'] == 5.50
    assert data['prices']['pb']['regions_count'] == 2
    assert data['prices']['lpg']['regional_max'] == 4.01
    assert data['prices']['onp']['avg'] is None
    assert data['prices']['onp']['regional_min'] is None
    assert data['prices']['onp']['regional_max'] is None
    assert data['prices']['onp']['regions_count'] == 0
    assert data['missing_fuels'] == ['onp']
    assert data['source_updated_text'] == '24h temu'


def test_legacy_missing_price_is_also_supported():
    data = p.parse_market(MARKET.replace('7,68 zł', '-'))
    assert data['prices']['pb']['avg'] == 6.72
    assert data['prices']['onp']['avg'] is None


def test_market_columns_are_matched_by_fuel_not_position():
    soup = BeautifulSoup(MODERN, 'html.parser')
    for row in soup.select('table tr'):
        cells = row.find_all(['td', 'th'], recursive=False)
        row.clear()
        for index in [0, 5, 1, 2, 3, 4]:
            row.append(cells[index])
    data = p.parse_market(str(soup))
    assert data['prices']['pb']['regional_min'] == 5.50
    assert data['prices']['lpg']['regional_min'] == 3.73


@pytest.mark.parametrize('change', ['missing_card', 'invalid_currency', 'no_table', 'bad_header', 'all_missing', 'conflicting_card'])
def test_redesigned_market_still_rejects_broken_or_conflicting_data(change):
    soup = BeautifulSoup(MODERN, 'html.parser')
    card = soup.select_one('a[href="/paliwa/ceny-paliw/pb/"]')
    if change == 'missing_card':
        card.decompose()
    elif change == 'invalid_currency':
        card.div.string = '5,74 EUR'
    elif change == 'no_table':
        soup.table.decompose()
    elif change == 'bad_header':
        soup.select('thead th')[1].string = 'Unknown'
    elif change == 'all_missing':
        for a in soup.select('section a'):
            a.div.string = '-'
    else:
        extra = BeautifulSoup(str(card), 'html.parser').a
        extra.div.string = '9,99 zł'
        soup.section.append(extra)
    with pytest.raises(ValueError):
        p.parse_market(str(soup))


def test_renamed_announcement_requests_full_article_when_unit_missing():
    with pytest.raises(p.GovernmentDetailsRequired) as exc:
        p.parse_government(LISTING)
    assert exc.value.urls == [URL]


def test_full_article_restores_current_limit_without_guessing_missing_unit():
    data = p.parse_government(LISTING, details={URL: DETAIL})
    record = p.select_record(data['records'], date(2026, 12, 11))
    assert record['prices'] == {'pb': 5.94, 'pbp': 6.53, 'on': 6.99}
    assert record['valid_from'] == record['valid_to'] == '2026-12-11'
    assert record['announcement_url'] == URL
    assert p.select_record(data['records'], date(2026, 12, 12)) is None


def test_renamed_complete_teaser_needs_no_additional_download():
    data = p.parse_government(LISTING.replace('6,99.', '6,99 zł/l.'))
    assert data['records'][0]['prices']['on'] == 6.99


@pytest.mark.parametrize('detail', [
    DETAIL.replace('obowiązujące 11 grudnia', 'obowiązujące 12 grudnia'),
    DETAIL.replace('<li>olej napędowy – 6,99 zł/l</li>', ''),
    DETAIL.replace('</ul>', '<li>benzyna 95 – 9,99 zł/l</li></ul>'),
    '<html>Przerwa techniczna</html>',
])
def test_incomplete_or_conflicting_article_is_rejected(detail):
    with pytest.raises(ValueError):
        p.parse_government(LISTING, details={URL: detail})


@pytest.mark.parametrize('url', ['https://example.invalid/web/energia/test',
    'https://www.gov.pl.evil.invalid/web/energia/test', 'http://www.gov.pl/web/energia/test',
    'https://www.gov.pl/web/other/test'])
def test_article_downloads_are_restricted_to_official_ministry(url):
    with pytest.raises(ValueError) as exc:
        p.parse_government(LISTING.replace(URL, url))
    assert not isinstance(exc.value, p.GovernmentDetailsRequired)


def test_coordinator_fetches_only_the_incomplete_official_article():
    obj = object.__new__(load_coordinator())
    obj.hass = Hass()
    obj.source = 'government'
    obj.url = p.GOV_URL
    obj.snapshot = {}
    obj.store = Store()
    obj.parser = obj._async_fetch.__func__.__globals__['parse_government']
    obj._async_fetch_text = AsyncMock(side_effect=[LISTING, DETAIL])
    clock = obj._async_update_data.__func__.__globals__['dt_util']
    with patch.object(clock, 'utcnow', return_value=datetime(2026, 12, 11, 12, tzinfo=timezone.utc)):
        result = asyncio.run(obj._async_update_data())
    assert result['ok'] is True
    assert result['records'][0]['prices']['on'] == 6.99
    assert [c.args[0] for c in obj._async_fetch_text.await_args_list] == [p.GOV_URL, URL]
    assert obj.store.saved['snapshot']['last_success'] == result['last_success']
