import asyncio, io, json, re, time
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from app import billing, checks, db, feeds, main, monitor, net, pages, texts

OK = {'overlay': {'none': .97, 'promo_text': .01, 'watermark': .01, 'badge_logo': .01}, 'shot': {'ok': .96, 'cropped': .02, 'placeholder': .01, 'collage': .01}, 'match': {'match': .95, 'variant': .03, 'different': .02}}
def jpg(size=(800, 800), box=(100, 80, 700, 720), bg='white', frame=None, fmt='JPEG'):
    im = Image.new('RGB', size, bg); d = ImageDraw.Draw(im)
    if frame: d.rectangle((0, 0, size[0] - 1, size[1] - 1), outline=frame, width=20)
    if box: d.ellipse(box, fill='#365')
    b = io.BytesIO(); im.save(b, fmt); return b.getvalue()

@pytest.fixture
def c(monkeypatch):
    async def ask(client, j, title): return {k: v for k, v in OK.items() if k != 'match' or title}
    monkeypatch.setattr(checks, 'ask', ask); main.use.clear()
    with TestClient(main.app, headers={'user-agent': 'Mozilla/5.0 test'}) as cl: yield cl

def test_every_page_and_seo(c):
    titles = set()
    for p in pages.PAGES:
        r = c.get(p['path']); assert r.status_code == 200, p['path']; h = r.text
        assert h.count('<h1') == 1 and f'<html lang="{p["lang"]}">' in h
        assert ('noindex' in h) == bool(p.get('noindex'))
        assert p['title'] not in titles; titles.add(p['title'])
        if not p.get('noindex'):
            assert f'<link rel="canonical" href="http://testserver{p["path"]}">' in h and len(p['title']) <= 65 and len(p['desc']) <= 160
        for s in re.findall(r'<script type="application/ld\+json">(.*?)</script>', h, re.S): json.loads(s)
        for u in set(re.findall(r'href="(/[^"#?]*)', h)):
            if not u.startswith('/checkout'): assert c.get(u).status_code == 200, u
    sm = c.get('/sitemap.xml').text
    assert all(p['path'] + '</loc>' in sm for p in pages.PAGES if not p.get('noindex')) and '/bot<' not in sm
    assert 'sitemap.xml' in c.get('/robots.txt').text and c.get('/nope').status_code == 404

def test_texts_complete():
    assert texts.T['en'].keys() == texts.T['de'].keys() and texts.ERR['en'].keys() == texts.ERR['de'].keys()

def test_check_ok_small_border_flat(c):
    r = c.post('/api/check', files={'image': ('a.jpg', jpg())}, data={'title': 'Green ball'}).json(); assert r['verdict'] == 'pass', r
    r = c.post('/api/check', files={'image': ('a.jpg', jpg((400, 900), (50, 100, 350, 800)))}).json(); assert r['verdict'] == 'fix' and '400' in r['findings'][0]['title']
    assert any('Border' in f['title'] for f in c.post('/api/check', files={'image': ('a.png', jpg(frame='red', fmt='PNG'))}).json()['findings'])
    assert any('flat colour' in f['title'] for f in c.post('/api/check', files={'image': ('a.png', jpg(box=None, fmt='PNG'))}).json()['findings'])
    assert any('fills only' in f['title'] for f in c.post('/api/check', files={'image': ('a.jpg', jpg(box=(300, 300, 500, 500)))}).json()['findings'])

def test_check_errors(c):
    assert c.post('/api/check', files={'image': ('a.jpg', b'hello')}).status_code == 422
    assert c.post('/api/check', data={'title': 'x'}).json()['code'] == 'empty'
    assert 'lesbares' in c.post('/api/check', files={'image': ('a.jpg', b'hello')}, headers={'X-Lang': 'de'}).json()['error']
    assert c.post('/api/check', data={'url': 'http://127.0.0.1/x'}).json()['code'] == 'address_not_allowed'
    assert c.post('/api/check', data={'title': 'x'}, headers={'origin': 'https://evil.example'}).status_code == 403

def test_model_busy_is_503(c, monkeypatch):
    async def busy(*a): raise checks.Busy('api_busy')
    monkeypatch.setattr(checks, 'ask', busy); assert c.post('/api/check', files={'image': ('a.jpg', jpg())}).status_code == 503

def test_rate_limit_and_salted_key(c):
    for _ in range(main.FREE_IMG): assert c.post('/api/check', files={'image': ('a.jpg', jpg())}).status_code == 200
    r = c.post('/api/check', files={'image': ('a.jpg', jpg())}); assert r.status_code == 429 and r.json()['code'] == 'rate'
    assert c.post('/api/check', files={'image': ('a.jpg', jpg())}, headers={'x-forwarded-for': '1.2.3.4, 8.8.8.8'}).status_code == 200
    assert 'testclient' not in str(main.use)

@pytest.mark.parametrize('ip', ['127.0.0.1', '10.0.0.1', '169.254.169.254', '172.17.0.1', '::1', '::ffff:127.0.0.1', '100.64.0.1', 'fd00::1', '0.0.0.0', '224.0.0.1', '2002:7f00:1::'])
def test_private_addresses(ip): assert not net._public(ip)
@pytest.mark.parametrize('u', ['ftp://a.de', 'http://a.de:22/', 'http://u:p@a.de', '', 'file:///etc/passwd', 'http://a.de:99999/'])
def test_bad_urls(u):
    with pytest.raises(net.FetchError): net.normalise(u)

XML = b'''<?xml version="1.0"?><rss xmlns:g="http://base.google.com/ns/1.0"><channel><title>Shop</title>
<item><g:id>1</g:id><g:title>Red &amp; blue mug</g:title><g:image_link>https://x.de/1.jpg</g:image_link></item>
<item><g:id>2</g:id><title>Chair</title><g:image_link>https://x.de/2.jpg</g:image_link></item></channel></rss>'''
def test_feeds():
    i, n = feeds.parse(XML, 10); assert n == 2 and i[0] == {'id': '1', 'title': 'Red & blue mug', 'image': 'https://x.de/1.jpg', 'link': ''}
    i, n = feeds.parse('id\ttitle\timage link\n7\tTasse grün\thttps://x.de/7.jpg\n'.encode('cp1252'), 10); assert i[0]['title'] == 'Tasse grün'
    assert feeds.parse(b'id,title,image_link\n1,"a, b",https://x/1.jpg\n2,c,https://x/2.jpg\n', 1)[1] == 2
    import gzip; assert feeds.parse(gzip.compress(XML), 10)[1] == 2
    for bad, code in [(b'<html><body>', 'not_a_feed'), (b'a,b\n1,2\n', 'no_image_column'), (b'<rss></rss>', 'feed_empty'), (b'<!DOCTYPE x [<!ENTITY a "b">]><rss><item><title>&a;</title></item></rss>', 'feed_unreadable')]:
        with pytest.raises(feeds.FeedError) as e: feeds.parse(bad, 5)
        assert str(e.value) == code

def fake_web(monkeypatch, img=None, xml=XML):
    async def f(client, url, *a, **k):
        if 'feed' in url: return xml, '', url, True
        r = img() if callable(img) else img or jpg()
        if isinstance(r, Exception): raise r
        return r, '', url, True
    monkeypatch.setattr(feeds, 'fetch', f); monkeypatch.setattr(main, 'fetch', f); monkeypatch.setattr(monitor, 'fetch', f)

def test_feed_check(c, monkeypatch):
    fake_web(monkeypatch, jpg((300, 300), (30, 30, 270, 270)))
    r = c.post('/api/check-feed', data={'url': 'https://x.de/feed.xml'}).json()
    assert r['total'] == 2 and r['small_total'] == 2 and len(r['items']) == 2 and r['small'][0]['w'] == 300

def event(c, body): asyncio.run(main.on_event(body))
def paid(sub='sub_1', email='A@Shop.de', plan='shop', eid='evt_1'):
    return {'id': eid, 'type': 'checkout.session.completed', 'data': {'object': {'status': 'complete', 'payment_status': 'paid', 'metadata': {'app': 'feedvisual', 'plan': plan, 'lang': 'de'}, 'customer': 'cus_1', 'subscription': sub, 'customer_details': {'email': email}}}}

def test_paid_flow(c, monkeypatch):
    sent = []; monkeypatch.setattr(main.mail, 'send', lambda to, s, b: sent.append((to, s, b)) or True); fake_web(monkeypatch)
    other = paid(eid='evt_0', email='x@y.de'); other['data']['object']['metadata'] = {'app': 'other'}; event(c, other); assert not db.q("SELECT * FROM accounts WHERE email='x@y.de'")
    event(c, paid()); event(c, paid()); assert len(sent) == 1
    a = db.q("SELECT * FROM accounts WHERE email='a@shop.de'").one; assert a['plan'] == 'shop' and a['status'] == 'active'
    link = re.search(r'http://testserver(/login/\S+)', sent[0][2])[1]
    assert c.get('/app', follow_redirects=False).status_code == 303 and 'Jetzt' not in c.get(link).text and c.get(link).status_code == 200
    r = c.post(link, follow_redirects=False); assert r.status_code == 303 and 'HttpOnly' in r.headers['set-cookie']
    assert c.post(link).status_code == 410
    r = c.post('/app/feeds', data={'url': 'https://x.de/feed.xml', 'name': '<b>x</b>'}); assert r.status_code == 200 and '&lt;b&gt;' in r.text
    for _ in range(40):
        time.sleep(.25); f = db.q('SELECT * FROM feeds').one
        if f['state'] == 'idle': break
    assert f['state'] == 'idle' and f['error'] == '' and db.q('SELECT used FROM accounts').one['used'] == 2 and len(sent) == 2
    asyncio.run(monitor.run(f)); assert db.q('SELECT used FROM accounts').one['used'] == 2 and len(sent) == 2, 'unchanged images are free and silent'
    assert 'Tasse' not in c.get(f'/app/feeds/{f["id"]}?v=pass').text and 'Chair' in c.get(f'/app/feeds/{f["id"]}?v=pass').text
    assert 'https://x.de/2.jpg' in c.get(f'/app/feeds/{f["id"]}/export.csv').text
    db.q('UPDATE accounts SET used=2500'); db.q('DELETE FROM items'); asyncio.run(monitor.run(db.q('SELECT * FROM feeds').one)); assert db.q('SELECT error FROM feeds').one['error'] == 'limit' and db.q('SELECT used FROM accounts').one['used'] == 2500
    event(c, {'id': 'evt_c', 'type': 'invoice.paid', 'data': {'object': {'billing_reason': 'subscription_cycle', 'parent': {'subscription_details': {'subscription': 'sub_1'}}}}}); assert db.q('SELECT used FROM accounts').one['used'] == 0
    assert c.post('/app/delete').status_code == 409
    event(c, {'id': 'evt_d', 'type': 'customer.subscription.deleted', 'data': {'object': {'id': 'sub_1'}}}); assert db.q('SELECT status FROM accounts').one['status'] == 'ended'
    # another account cannot see this feed
    db.q("INSERT INTO accounts(id,email,plan,status,created) VALUES('z','z@z.de','shop','active',0)"); t = main.token('z', 'session', 99)
    assert 'Chair' not in c.get(f'/app/feeds/{f["id"]}?v=pass', headers={'cookie': f'fvg_session={t}'}).text
    c.post(f'/app/feeds/{f["id"]}/delete', headers={'cookie': f'fvg_session={t}'})
    assert c.post('/app/delete').status_code == 200 and not db.q("SELECT * FROM accounts WHERE email='a@shop.de'") and not db.q('SELECT * FROM feeds')

def test_funnel_excludes_bots_and_internal(c):
    n = lambda: sum(r['n'] for r in db.q("SELECT n FROM funnel WHERE event='visit' AND page='/'")) ; a = n()
    c.get('/'); assert n() == a + 1
    for ua in ('Googlebot', 'Mozilla/5.0 internal', 'FeedVisualGuard-independent-quality-check/2'): c.get('/', headers={'user-agent': ua}); assert n() == a + 1
    assert c.get('/internal/wrong').status_code == 404
    c.get('/', headers={'cookie': 'fvg_internal=' + 'i' * 32}); assert n() == a + 1

def test_checkout_unconfigured_is_friendly(c): assert c.get('/checkout/shop').status_code == 503 and c.get('/checkout/x', follow_redirects=False).status_code == 303

def test_stripe_events_paged_oldest_first(monkeypatch):
    db.init(); billing.set_cursor(1000); seen = []
    async def st(m, path, *a):
        seen.append(path); return {'data': [{'id': 'e3'}, {'id': 'e2'}], 'has_more': True} if 'starting_after' not in path else {'data': [{'id': 'e1'}], 'has_more': False}
    monkeypatch.setattr(billing, 'stripe', st); assert [e['id'] for e in asyncio.run(billing.new_events())] == ['e1', 'e2', 'e3'] and 'created[gte]=700' in seen[0] and 'e2' in seen[1]


XML1 = b"""<rss xmlns:g="http://base.google.com/ns/1.0"><channel><item><g:id>1</g:id><title>Chair</title><g:image_link>https://x.de/1.jpg</g:image_link></item></channel></rss>"""

def test_monitor_notices_replaced_file_at_same_address(c, monkeypatch):
    sent = []; monkeypatch.setattr(monitor.mail, 'send', lambda *a: sent.append(a) or True); cur = [jpg()]; fake_web(monkeypatch, lambda: cur[0], XML1)
    db.q("INSERT INTO accounts(id,email,plan,status,created) VALUES('r','r@r.de','shop','active',0)")
    db.q("INSERT INTO feeds(id,account_id,url,name,state,next_run,created) VALUES('rf','r','https://x.de/feed.xml','R','test',9e12,0)")
    def run(): asyncio.run(monitor.run(db.q("SELECT * FROM feeds WHERE id='rf'").one)); return db.q("SELECT used FROM accounts WHERE id='r'").one['used'], db.q("SELECT verdict FROM items WHERE feed_id='rf'").one['verdict'], len(sent)
    assert run() == (1, 'pass', 1) and run() == (1, 'pass', 1), 'same file is free and silent'
    cur[0] = jpg(frame='red'); assert run() == (2, 'fix', 2), 'same address, new file: checked again and reported'
    assert run() == (2, 'fix', 2)
    cur[0] = net.FetchError('timeout'); assert run() == (2, 'fix', 2), 'a short outage keeps the result'
    cur[0] = net.FetchError('http_404'); assert run() == (2, 'fix', 3) and run() == (2, 'fix', 3), 'a missing image is reported once and not charged'
    cur[0] = jpg(); assert run() == (3, 'pass', 3)
    db.q("UPDATE feeds SET id='gone' WHERE id='rf'"); asyncio.run(monitor.run({**db.q("SELECT * FROM feeds WHERE id='gone'").one, 'id': 'rf'})); assert not db.q("SELECT * FROM items WHERE feed_id='rf'"), 'nothing is left of a deleted feed'
    monitor.delete_account('r')

def test_fetch_skips_download_when_version_mark_is_the_same(monkeypatch):
    import httpx
    async def ip(h, p): return '93.184.216.34'
    monkeypatch.setattr(net, '_resolve', ip)
    async def go(headers):
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b'abc', headers=headers))) as cl:
            m = {'tag': ''}; a = (await net.fetch(cl, 'https://x.de/1.jpg', 99, meta=m))[0]; return a, (await net.fetch(cl, 'https://x.de/1.jpg', 99, meta=m))[0]
    assert asyncio.run(go({'etag': '"1"'})) == (b'abc', None) and asyncio.run(go({})) == (b'abc', b'abc')

def test_large_upload_never_touches_the_disk(c, monkeypatch):
    import tempfile
    def no(self): raise AssertionError('written to disk')
    monkeypatch.setattr(tempfile.SpooledTemporaryFile, 'rollover', no)
    im = Image.effect_noise((2000, 2000), 90).convert('RGB'); b = io.BytesIO(); im.save(b, 'PNG'); assert 5_000_000 < len(b.getvalue()) < 16_000_000
    assert c.post('/api/check', files={'image': ('a.png', b.getvalue(), 'image/png')}).status_code == 200

def test_example_feed(c):
    from pathlib import Path
    items, total, *_ = feeds.parse(Path('app/static/samples/feed.xml').read_bytes(), 250)
    assert total == 4 and all(Path('app/static/samples/' + i['image'].rsplit('/', 1)[1]).exists() for i in items)

def test_flat_colour_is_a_hint_not_a_verdict(c):
    r = c.post('/api/check', files={'image': ('a.jpg', jpg(bg='red', box=None), 'image/jpeg')}).json(); assert r['verdict'] == 'review' and 'paint' in json.dumps(r)

def test_older_host_redirects_pages_but_serves_api_and_sessions(c):
    from app import billing
    old = {'host': billing.OLD_HOST}
    for p in ('/', '/de/agb?x=1', '/login/abc', '/app'):
        r = c.get(p, headers=old, follow_redirects=False); assert r.status_code == 301 and r.headers['location'] == billing.BASE + p
    assert c.get('/healthz', headers=old, follow_redirects=False).status_code == 200
    assert c.get('/static/samples/feed.xml', headers=old, follow_redirects=False).status_code == 200
    assert c.get('/welcome?session_id=x', headers=old, follow_redirects=False).headers['location'] == '/login'
    assert c.get('/app', headers=old | {'cookie': 'fvg_session=x'}, follow_redirects=False).status_code != 301
    assert c.post('/api/check', headers=old | {'origin': 'https://' + billing.OLD_HOST}, follow_redirects=False).status_code != 403
    assert c.post('/api/check', headers=old | {'origin': 'https://evil.example'}, follow_redirects=False).status_code == 403
