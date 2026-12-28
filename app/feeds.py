"""Parse Google Shopping feeds (RSS/Atom XML, CSV, TSV) and public Shopify product lists."""
import csv, gzip, html, io, json, re, zlib
from urllib.parse import urlsplit
from defusedxml.ElementTree import iterparse
from defusedxml.common import DefusedXmlException
from xml.etree.ElementTree import ParseError
from .net import FetchError, fetch, normalise

MAX_FEED = 40_000_000

class FeedError(ValueError):
    pass

def _tag(t): return t.rsplit('}', 1)[-1].lower()
def _clean(s): return re.sub(r'\s+', ' ', html.unescape(s or '')).strip()

def parse_xml(data: bytes, limit: int):
    out, total = [], 0
    try:
        for _, el in iterparse(io.BytesIO(data), events=('end',)):
            if _tag(el.tag) in ('item', 'entry', 'product', 'offer'):
                d = {}
                for c in el:
                    k = _tag(c.tag)
                    v = c.text or (c.get('href') if k == 'link' else '') or ''
                    if k not in d and v.strip(): d[k] = _clean(v)
                img = d.get('image_link') or d.get('imagelink') or d.get('image')
                if img or d.get('title'):
                    total += 1
                    if len(out) < limit:
                        out.append({'id': (d.get('id') or d.get('guid') or str(total))[:120], 'title': d.get('title', '')[:300], 'image': img or '', 'link': d.get('link', '')[:1000]})
                el.clear()
    except (ParseError, DefusedXmlException, ValueError) as e:
        if not out: raise FeedError('feed_unreadable') from e
    return out, total

def parse_table(text: str, limit: int):
    first = text.split('\n', 1)[0]
    delim = max('\t,;|', key=first.count)
    csv.field_size_limit(1_000_000)
    rd = csv.reader(io.StringIO(text), delimiter=delim)
    try: head = [re.sub(r'[\s_-]+', ' ', h.replace('\ufeff', '').strip().lower()).removeprefix('g:') for h in next(rd)]
    except (StopIteration, csv.Error): raise FeedError('feed_unreadable')
    def col(*names):
        for n in names:
            if n in head: return head.index(n)
    ci = col('image link', 'image src', 'image url', 'image', 'bild url', 'bildlink', 'main image url')
    ct = col('title', 'name', 'product name', 'titel'); cid = col('id', 'variant sku', 'sku', 'handle', 'offer id', 'artikelnummer'); cl = col('link', 'url')
    if ci is None: raise FeedError('no_image_column')
    out, total = [], 0
    try:
        for row in rd:
            g = lambda i: row[i].strip() if i is not None and i < len(row) else ''
            if not g(ci) and not g(ct): continue
            total += 1
            if len(out) < limit:
                out.append({'id': (g(cid) or str(total))[:120], 'title': _clean(g(ct))[:300], 'image': g(ci), 'link': g(cl)[:1000]})
    except csv.Error as e:
        if not out: raise FeedError('feed_unreadable') from e
    return out, total

def parse(data: bytes, limit: int):
    if data[:2] == b'\x1f\x8b':
        try:
            d = zlib.decompressobj(31); data = d.decompress(data, MAX_FEED)
            if d.unconsumed_tail: raise FeedError('too_large')
        except zlib.error: raise FeedError('feed_unreadable')
    head = data[:600].lstrip(b'\xef\xbb\xbf \r\n\t').lower()
    if head.startswith((b'<!doctype html', b'<html')): raise FeedError('not_a_feed')
    if head.startswith(b'<'): items, total = parse_xml(data, limit)
    else:
        try: text = data.decode('utf-8-sig')
        except UnicodeDecodeError: text = data.decode('utf-16' if data[:2] in (b'\xff\xfe', b'\xfe\xff') else 'cp1252', 'replace')
        items, total = parse_table(text, limit)
    if not items: raise FeedError('feed_empty')
    return items, total

async def _shopify(client, base, limit):
    out, page, full = [], 1, False
    while len(out) < limit and page <= 60:
        data, *_ = await fetch(client, f'{base}/products.json?limit=250&page={page}', MAX_FEED, 25)
        try: ps = json.loads(data)['products']; assert isinstance(ps, list)
        except (ValueError, KeyError, TypeError, AssertionError): raise FeedError('not_a_feed')
        for p in ps:
            imgs = p.get('images') or []
            out.append({'id': str(p.get('id')), 'title': _clean(p.get('title'))[:300], 'image': (imgs[0].get('src') if imgs else '') or '', 'link': f"{base}/products/{p.get('handle', '')}"})
        if len(ps) < 250: full = True; break
        page += 1
    if not out: raise FeedError('feed_empty')
    return out[:limit], len(out), not full

async def load(client, url: str, limit: int):
    """Return items, total, kind, total_is_minimum."""
    url = normalise(url); p = urlsplit(url)
    bare = p.path in ('', '/') and not p.query
    if bare or p.path.endswith('/products.json'):
        try:
            items, total, more = await _shopify(client, f'{p.scheme}://{p.netloc}', limit)
            return items, total, 'shopify', more
        except (FeedError, FetchError) as e:
            if str(e) in ('address_not_allowed', 'host_not_found', 'feed_empty', 'timeout'): raise
            raise FeedError('not_a_feed')
    data, *_ = await fetch(client, url, MAX_FEED, 40)
    items, total = parse(data, limit)
    return items, total, 'feed', False
