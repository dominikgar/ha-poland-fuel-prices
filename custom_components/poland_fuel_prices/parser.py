"""Strict parsers for public fuel price pages; no invented prices or dates."""
from __future__ import annotations
from datetime import date
import re
from urllib.parse import urljoin, urlparse
from bs4 import BeautifulSoup

MARKET_URL = 'https://www.autocentrum.pl/paliwa/ceny-paliw/'
GOV_URL = 'https://www.gov.pl/web/energia/wiadomosci'
FUELS = {'pb': 'Pb95', 'pbp': 'Pb98', 'on': 'ON', 'onp': 'ON+', 'lpg': 'LPG'}
MONTHS = dict(zip(('stycznia lutego marca kwietnia maja czerwca lipca sierpnia września października listopada grudnia').split(), range(1, 13)))


def price(text):
    match = re.fullmatch(r'\s*(\d{1,2}[,.]\d{2})\s*(?:zł(?:/l)?)?\s*', text)
    if not match:
        raise ValueError('Unrecognized price')
    value = float(match[1].replace(',', '.'))
    if not 0.1 <= value <= 30:
        raise ValueError('Price outside plausible range')
    return value


def parse_market(html):
    soup = BeautifulSoup(html, 'html.parser')
    values = {}
    for a in soup.select('a.station-detail-wrapper'):
        codes = set(a.get('class', [])) & FUELS.keys()
        node = a.select_one('.price')
        if len(codes) == 1 and node:
            text = node.get_text(' ', strip=True)
            values[codes.pop()] = {'avg': None if text in ('-', '–', '—') else price(text)}
    # Current layout: identify cards by their stable fuel URLs and headings,
    # rather than generated styling classes. Do not mistake regional links for cards.
    paths = {'pb': 'pb', 'pb-premium': 'pbp', 'on': 'on',
             'on-premium': 'onp', 'lpg': 'lpg'}
    for a in soup.select('a[href]'):
        path = urlparse(a['href']).path.rstrip('/')
        code = paths.get(path.removeprefix('/paliwa/ceny-paliw/'))
        heading = a.find('h3')
        if not path.startswith('/paliwa/ceny-paliw/') or code is None or heading is None:
            continue
        node = heading.find_next_sibling('div')
        if node is None:
            raise ValueError('National price card has no value')
        text = node.get_text(' ', strip=True)
        value = None if text in ('-', '–', '—') else price(text)
        if code in values and values[code]['avg'] != value:
            raise ValueError('Conflicting national prices')
        values[code] = {'avg': value}
    if set(values) != set(FUELS):
        raise ValueError('Missing national prices: page structure may have changed')
    if not any(item['avg'] is not None for item in values.values()):
        raise ValueError('No national prices available')
    labels = {'95': 'pb', '98': 'pbp', 'on': 'on', 'on+': 'onp', 'lpg': 'lpg'}
    table = soup.select_one('table.petrols-table')
    if table is None:
        candidates = []
        for candidate in soup.select('table'):
            headers = [th.get_text(' ', strip=True).casefold()
                       for th in candidate.select('thead th')[1:]]
            if len(headers) == len(labels) and set(headers) == set(labels):
                candidates.append(candidate)
        if len(candidates) == 1:
            table = candidates[0]
    if table is None:
        raise ValueError('Regional price table missing')
    columns = []
    for th in table.select('thead th')[1:]:
        node = th.select_one('.fuel-logo')
        codes = set(node.get('class', [])) & FUELS.keys() if node else set()
        if not codes:
            label = labels.get(th.get_text(' ', strip=True).casefold())
            codes = {label} if label else set()
        if len(codes) != 1:
            raise ValueError('Unknown regional table column')
        columns.append(codes.pop())
    if len(columns) != len(FUELS) or set(columns) != set(FUELS):
        raise ValueError('Incomplete regional table headers')
    regions = {f: [] for f in FUELS}
    for row in table.select('tbody tr'):
        cells = row.find_all('td', recursive=False)
        if len(cells) != len(columns) + 1:
            continue
        region = cells[0].get_text(' ', strip=True)
        if region.casefold() == 'polska':
            continue
        for code, cell in zip(columns, cells[1:]):
            text = cell.get_text(' ', strip=True)
            if text in ('', '-', '—'):
                continue
            regions[code].append((price(text), region))
    for code, entries in regions.items():
        values[code]['regional_min'] = min((v for v, _ in entries), default=None)
        values[code]['regional_max'] = max((v for v, _ in entries), default=None)
        values[code]['regions_count'] = len(entries)
        for metric in ('regional_min', 'regional_max'):
            values[code][metric + '_regions'] = [r for v, r in entries if v == values[code][metric]]
    text = soup.get_text(' ', strip=True)
    updated = re.search(r'Ostatnia aktualizacja\s+(.{1,60}?)\s+(?:Średnie ceny|Stacje Paliw)', text)
    return {'prices': values, 'source_url': MARKET_URL,
            'missing_fuels': [code for code, item in values.items() if item['avg'] is None],
            'source_updated_text': updated[1].strip() if updated else None}


def effective_dates(title):
    # Parse the entire validity clause, never just the last day of a range.
    normalized = ' '.join(title.casefold().split())
    prefix = re.search(r'\bobowiązując\w*\s+(?:(?:w\s+)?(?:dniach|dniu)\s+)?', normalized)
    if not prefix:
        raise ValueError('Missing explicit validity dates')
    clause = normalized[prefix.end():].strip()
    month = r'[a-ząćęłńóśźż]+'
    suffix = r'(?:\s*r\.?)?\.?'
    span = re.fullmatch(
        rf'(?P<start_day>\d{{1,2}})(?:\s+(?P<start_month>{month}))?'
        rf'(?:\s+(?P<start_year>\d{{4}})(?:\s*r\.?)?)?'
        rf'\s*[-–—]\s*(?P<end_day>\d{{1,2}})\s+(?P<end_month>{month})'
        rf'\s+(?P<end_year>\d{{4}}){suffix}', clause)
    if span:
        parts = span.groupdict()
        start_month = parts['start_month'] or parts['end_month']
        if (start_month not in MONTHS or parts['end_month'] not in MONTHS
                or (parts['start_year'] and not parts['start_month'])):
            raise ValueError('Invalid validity range')
        start = date(int(parts['start_year'] or parts['end_year']),
                     MONTHS[start_month], int(parts['start_day']))
        end = date(int(parts['end_year']), MONTHS[parts['end_month']], int(parts['end_day']))
    else:
        single = re.fullmatch(rf'(\d{{1,2}})\s+({month})\s+(\d{{4}}){suffix}', clause)
        if not single or single[2] not in MONTHS:
            raise ValueError('Missing explicit validity dates')
        start = end = date(int(single[3]), MONTHS[single[2]], int(single[1]))
    if end < start:
        raise ValueError('Reversed validity range')
    return start.isoformat(), end.isoformat()


class GovernmentDetailsRequired(ValueError):
    """An incomplete teaser requires reading the linked official article."""
    def __init__(self, urls):
        self.urls = urls
        super().__init__('Full government announcements required')


def government_prices(text):
    result = {}
    for code, label in [('pb', r'benzyna\s+95'), ('pbp', r'benzyna\s+98'), ('on', r'olej\s+napędowy')]:
        matches = re.findall(label + r'\s*[-–—:]\s*(\d{1,2}[,.]\d{2})\s*zł\s*/\s*l\b', text, re.I)
        values = {price(value) for value in matches}
        if len(values) != 1:
            raise ValueError('Missing or conflicting government prices')
        result[code] = values.pop()
    return result


def parse_government(html, details=None, today=None):
    soup = BeautifulSoup(html, 'html.parser')
    records = []
    errors = 0
    pending = []
    seen = set()
    for a in soup.select('li a[href]'):
        title = a.get_text(' ', strip=True)
        if not re.search(r'maksymaln\w*\s+cen\w*\s+detaliczn\w*\s+paliw', title, re.I):
            continue
        url = urljoin(GOV_URL, a['href'])
        parsed_url = urlparse(url)
        if parsed_url.scheme != 'https' or parsed_url.netloc != 'www.gov.pl' or not parsed_url.path.startswith('/web/energia/'):
            continue
        if url in seen:
            continue
        seen.add(url)
        item = a.find_parent('li')
        if item is None:
            continue
        try:
            start, end = effective_dates(title)
            # Expired notices must not trigger detail downloads or block new prices.
            # The caller supplies the Polish calendar day; offline analysis may omit it.
            if today is not None and end < today.isoformat():
                continue
            intro = item.select_one('.intro')
            text = intro.get_text(' ', strip=True) if intro else ''
            try:
                prices = government_prices(text)
            except ValueError:
                if not details or url not in details:
                    pending.append(url)
                    continue
                article = BeautifulSoup(details[url], 'html.parser').select_one('article')
                heading = article.find(['h1', 'h2']) if article else None
                if heading is None or effective_dates(heading.get_text(' ', strip=True)) != (start, end):
                    raise ValueError('Full announcement validity does not match listing')
                prices = government_prices(article.get_text(' ', strip=True))
            published = item.select_one('.date')
            published = published.get_text(strip=True) if published else None
            if published:
                d, m, y = published.split('.')
                published = date(int(y), int(m), int(d)).isoformat()
                if published > start:
                    raise ValueError('Publication after validity start')
            records.append({'valid_from': start, 'valid_to': end, 'published_on': published,
                            'prices': prices, 'source_url': GOV_URL, 'announcement_url': url,
                            'title': a.get_text(' ', strip=True)})
        except (ValueError, AttributeError):
            errors += 1
    if errors:
        raise ValueError(f'Incomplete government announcements ({errors} invalid, {len(records)} parsed)')
    if pending:
        raise GovernmentDetailsRequired(pending)
    if not records:
        raise ValueError('No government announcements found')
    return {'records': records, 'source_url': GOV_URL}


def select_record(records, today, future=False):
    day = today.isoformat()
    candidates = [r for r in records if (r['valid_from'] > day if future else r['valid_from'] <= day <= r['valid_to'])]
    if not candidates:
        return None
    if future:
        return min(candidates, key=lambda r: (r['valid_from'], r['published_on'] or ''))
    return max(candidates, key=lambda r: (r['published_on'] or '', r['valid_from']))
