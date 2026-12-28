import asyncio, collections, csv, hashlib, hmac, io, json, logging, os, re, secrets, time
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
import httpx
from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.formparsers import MultiPartParser
from . import billing, checks, db, feeds, mail, monitor, pages, texts
from .net import FetchError, fetch, new_client, normalise

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s %(message)s')
logging.getLogger('httpx').setLevel(logging.WARNING)
LOG = logging.getLogger('fvg')
HERE = Path(__file__).parent; BASE = billing.BASE
SECRET = os.getenv('APP_SECRET') or secrets.token_hex(32)
INTERNAL = os.getenv('INTERNAL_TOKEN') or secrets.token_hex(32)
ASSET = hashlib.sha256(b''.join(p.read_bytes() for p in sorted((HERE / 'static').glob('*.*')) if p.suffix in ('.css', '.js'))).hexdigest()[:10]
tpl = Jinja2Templates(directory=HERE / 'templates'); tpl.env.trim_blocks = tpl.env.lstrip_blocks = True
FREE_IMG, FREE_FEED, GLOBAL_DAY = 25, 6, 6000
use = collections.Counter(); use_day = ['']
SAMPLES = json.loads((HERE / 'static/samples/samples.json').read_text())

# Uploads stay in memory. The default would write files above 1 MB to a temporary file on disk. Requests are capped at 17.5 MB below.
MultiPartParser.spool_max_size = 20_000_000

@asynccontextmanager
async def life(app):
    db.init(); app.state.http = httpx.AsyncClient(trust_env=False, limits=httpx.Limits(max_connections=12)); app.state.web = new_client()
    ts = [asyncio.create_task(monitor.loop()), asyncio.create_task(stripe_loop())]; yield
    for t in ts: t.cancel()
    await app.state.http.aclose(); await app.state.web.aclose()

app = FastAPI(lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)
app.mount('/static', StaticFiles(directory=HERE / 'static'), name='static')
CSP = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; connect-src 'self'; form-action 'self' https://checkout.stripe.com https://billing.stripe.com; base-uri 'none'; frame-ancestors 'none'; manifest-src 'self'"

@app.middleware('http')
async def headers(req, nxt):
    p = req.url.path
    if req.headers.get('host', '').split(':')[0].lower() == billing.OLD_HOST and req.method in ('GET', 'HEAD') and not (
            p.startswith(('/static/', '/api/', '/checkout/', '/internal/')) or p in ('/healthz', '/welcome') or ((p == '/app' or p.startswith('/app/')) and req.cookies.get('fvg_session'))):
        return RedirectResponse(BASE + p + (f'?{req.url.query}' if req.url.query else ''), 301, {'Cache-Control': 'no-store' if p.startswith('/app') else 'public, max-age=3600'})
    n = req.headers.get('content-length')
    if req.method == 'POST' and (not (n or '').isdigit() or int(n) > 17_500_000):
        return JSONResponse({'error': texts.err(lang_of(req), 'file_too_large')}, 413 if n else 411)
    if req.method == 'POST' and req.headers.get('origin') not in (None, BASE, 'https://' + billing.OLD_HOST, 'http://testserver', os.getenv('DEV_ORIGIN')):
        return JSONResponse({'error': 'origin'}, 403)
    r = await nxt(req)
    r.headers.update({'Content-Security-Policy': CSP, 'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'strict-origin-when-cross-origin', 'Strict-Transport-Security': 'max-age=31536000', 'Permissions-Policy': 'camera=(), microphone=(), geolocation=()'})
    r.headers['Cache-Control'] = 'public, max-age=31536000, immutable' if req.url.path.startswith('/static/') and req.query_params.get('v') else 'public, max-age=3600' if req.url.path.startswith('/static/') else r.headers.get('Cache-Control', 'no-cache')
    return r

def lang_of(req):
    v = req.query_params.get('lang') or ''
    if v in ('de', 'en'): return v
    return 'de' if req.url.path.startswith('/de') or req.headers.get('x-lang') == 'de' else 'en'
def ip_of(req): return (req.headers.get('x-forwarded-for', '').split(',')[-1].strip() or (req.client.host if req.client else '?'))
def internal(req): return hmac.compare_digest(req.cookies.get('fvg_internal', ''), INTERNAL)
BOT = re.compile(r'bot|crawl|spider|slurp|preview|curl|wget|python|httpx|headless|lighthouse|monitor|probe|scan|internal|quality-check', re.I)

def count(req, event, page=''):
    if internal(req) or BOT.search(req.headers.get('user-agent') or 'bot'): return
    ref = (urlsplit(req.headers.get('referer', '')).hostname or '')[:60]
    if ref in (urlsplit(BASE).hostname, billing.OLD_HOST): ref = 'internal'
    try: db.q('INSERT INTO funnel VALUES(?,?,?,?,1) ON CONFLICT(day,event,page,ref) DO UPDATE SET n=funnel.n+1', date.today().isoformat(), event, page[:80], ref)
    except Exception as e: LOG.warning('funnel %s', type(e).__name__)

def allow(req, kind, limit, cost=1):
    """In-memory daily counters. The visitor key is a salted hash that changes every day."""
    d = datetime.now(timezone.utc).date().isoformat()
    if use_day[0] != d: use.clear(); use_day[0] = d
    k = (kind, hmac.new(SECRET.encode(), (d + ip_of(req)).encode(), hashlib.sha256).hexdigest()[:20])
    if use[k] >= limit or use['all'] + cost > GLOBAL_DAY: return False
    use[k] += 1; use['all'] += cost; return True

def fail(req, code, status=422): return JSONResponse({'error': texts.err(lang_of(req), code), 'code': str(code)}, status)

def page(req, name, lang, path, meta, status=200, **kw):
    days = max(0, (texts.DEADLINE - datetime.now(timezone.utc).date()).days)
    return tpl.TemplateResponse(req, name, {'lang': lang, 'de': lang == 'de', 'path': path, 'base': BASE, 'v': ASSET, 'm': meta, 'days': days, 'nav': pages.NAV[lang], 'src': texts.SRC, 'samples': SAMPLES, 'plans': billing.PLANS, **kw}, status_code=status)

# ---------- public pages ----------
def add_page(p):
    async def view(req: Request):
        count(req, 'visit', p['path'])
        return page(req, p['tpl'], p['lang'], p['path'], p, faq=p.get('faq', []))
    app.add_api_route(p['path'], view, methods=['GET', 'HEAD'], response_class=HTMLResponse)
for _p in pages.PAGES: add_page(_p)

@app.get('/de')
async def de_root(): return RedirectResponse('/de/', 301)

@app.get('/healthz')
async def healthz():
    try: await asyncio.to_thread(db.q, 'SELECT 1 AS x')
    except Exception: return PlainTextResponse('db', 503)
    return PlainTextResponse('ok')

INDEXNOW = 'ac1923d481f196a7704ff6e74fa0e17f'  # public by design: proves to search engines that the URL list comes from this site
@app.api_route(f'/{INDEXNOW}.txt', methods=['GET', 'HEAD'])
async def indexnow(): return PlainTextResponse(INDEXNOW)

@app.api_route('/robots.txt', methods=['GET', 'HEAD'])
async def robots(): return PlainTextResponse(f'User-agent: *\nDisallow: /app\nDisallow: /api/\nDisallow: /login\nDisallow: /checkout/\nDisallow: /welcome\n\nSitemap: {BASE}/sitemap.xml\n')

@app.api_route('/sitemap.xml', methods=['GET', 'HEAD'])
async def sitemap():
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">']
    for p in pages.PAGES:
        if p.get('noindex'): continue
        alt = ''.join(f'<xhtml:link rel="alternate" hreflang="{l}" href="{BASE}{u}"/>' for l, u in p.get('alt', {}).items())
        out.append(f'<url><loc>{BASE}{p["path"]}</loc><lastmod>{pages.UPDATED}</lastmod>{alt}</url>')
    return Response('\n'.join(out + ['</urlset>']), media_type='application/xml')

@app.get('/llms.txt')
async def llms(): return PlainTextResponse(pages.LLMS.replace('{base}', BASE))
@app.get('/favicon.ico')
async def fav(): return RedirectResponse('/static/icon.svg', 301)

# ---------- free checks ----------
async def run_check(req, data, title):
    try: return texts.render(lang_of(req), await checks.check(app.state.http, data, title[:300]))
    except checks.ImageError as e: return fail(req, e)
    except checks.Busy as e: LOG.warning('model %s', e); return fail(req, 'busy', 503)

@app.post('/api/check')
async def api_check(req: Request, image: UploadFile | None = File(None), url: str = Form(''), title: str = Form(''), sample: str = Form('')):
    count(req, 'tool_run', 'sample' if sample else 'image')
    if sample:
        s = next((x for x in SAMPLES if x['id'] == sample), None)
        if not s: return fail(req, 'other', 404)
        if not allow(req, 'sample', 40): return fail(req, 'rate', 429)
        data = (HERE / 'static/samples' / s['file']).read_bytes()
    elif image is None and not url.strip(): return fail(req, 'empty')
    else:
        if not allow(req, 'image', FREE_IMG): return fail(req, 'rate', 429)
        if image is not None: data = await image.read()
        else:
            try: data, *_ = await fetch(app.state.web, url, checks.MAX_FILE, 15)
            except FetchError as e: return fail(req, e)
    r = await run_check(req, data, title)
    if isinstance(r, dict): count(req, 'result', r['verdict'])
    return r

@app.post('/api/check-feed')
async def api_feed(req: Request, url: str = Form('')):
    if not url.strip(): return fail(req, 'empty')
    count(req, 'tool_run', 'feed')
    if not allow(req, 'feed', FREE_FEED, 5): return fail(req, 'rate', 429)
    lang = lang_of(req)
    try: items, total, kind, more = await feeds.load(app.state.web, url, 250)
    except (feeds.FeedError, FetchError) as e: return fail(req, e)
    sem = asyncio.Semaphore(8)
    async def size(it):
        async with sem:
            try: data, *_ = await fetch(app.state.web, it['image'], 300_000, 6, partial=65536)
            except FetchError as e: return it, None, str(e)
            s = checks.header_size(data); return it, s, '' if s else 'unknown'
    withimg = [i for i in items if i['image']][:100]
    step = max(1, len(withimg) / 5); pick = [withimg[int(k * step)] for k in range(min(5, len(withimg)))]
    async def deep(it):
        try: data, *_ = await fetch(app.state.web, it['image'], checks.MAX_FILE, 15); r = texts.render(lang, await checks.check(app.state.http, data, it['title']))
        except (FetchError, checks.ImageError) as e: r = texts.render(lang, {'verdict': 'fix', 'findings': [{'id': 'fetch_' + str(e), 'level': 'fix'}]})
        except checks.Busy: r = {'verdict': 'none', 'findings': []}
        return {**r, 'id': it['id'], 'title': it['title'], 'image': it['image']}
    sizes, full = await asyncio.gather(asyncio.gather(*map(size, withimg)), asyncio.gather(*map(deep, pick)))
    small = [{'id': i['id'], 'title': i['title'], 'w': s[0], 'h': s[1]} for i, s, _ in sizes if s and min(s) < 500]
    count(req, 'result', 'feed')
    return {'kind': kind, 'total': total, 'more': more, 'measured': sum(1 for _, s, _ in sizes if s), 'unreadable': sum(1 for _, s, e in sizes if not s),
            'small': small[:50], 'small_total': len(small), 'missing': sum(1 for i in items if not i['image']), 'items': full}

# ---------- checkout and access ----------
@app.api_route('/checkout/{plan}', methods=['GET', 'POST'])
async def checkout(req: Request, plan: str):
    if plan not in billing.PLANS: return RedirectResponse('/#pricing', 303)
    lang = lang_of(req); count(req, 'checkout_click', plan); a = me(req)
    if a and a['status'] == 'active': return RedirectResponse('/app', 303)
    if not allow(req, 'checkout', 30, 0): return page(req, 'message.html', lang, '/checkout', pages.msg(lang, 'rate'), 429)
    try: s = await billing.checkout(plan, lang, a and a['email'], a and a['customer'])
    except (billing.BillingError, httpx.HTTPError) as e:
        LOG.error('checkout %s', e if isinstance(e, billing.BillingError) else type(e).__name__); return page(req, 'message.html', lang, '/checkout', pages.msg(lang, 'checkout'), 503)
    return RedirectResponse(s['url'], 303)

async def on_event(ev):
    if await asyncio.to_thread(billing.apply, ev) != 'paid': return
    o = ev['data']['object']
    db.q("INSERT INTO funnel VALUES(?,'paid',?,'',1) ON CONFLICT(day,event,page,ref) DO UPDATE SET n=funnel.n+1", date.today().isoformat(), o['metadata']['plan'])
    a = db.q('SELECT * FROM accounts WHERE subscription=?', o.get('subscription')).one
    if a: await login_mail(a)

async def stripe_loop():
    while os.getenv('STRIPE_SECRET_KEY'):
        try:
            evs = await billing.new_events()
            for ev in evs: await on_event(ev)
            billing.set_cursor(evs[-1]['created'] if evs else time.time() - 60)
        except Exception as e: LOG.warning('stripe_events %s', e if isinstance(e, billing.BillingError) else type(e).__name__)
        await asyncio.sleep(45)

H = lambda s: hashlib.sha256(s.encode()).hexdigest()
def token(aid, kind, ttl):
    t = secrets.token_urlsafe(32); db.q('INSERT INTO tokens VALUES(?,?,?,?)', H(t), aid, kind, time.time() + ttl); return t
def me(req):
    t = req.cookies.get('fvg_session')
    return db.q("SELECT a.*,t.hash AS sess FROM tokens t JOIN accounts a ON a.id=t.account_id WHERE t.hash=? AND t.kind='session' AND t.expires>?", H(t), time.time()).one if t else None
def signin(aid, to='/app'):
    r = RedirectResponse(to, 303); r.set_cookie('fvg_session', token(aid, 'session', 30 * 86400), max_age=30 * 86400, httponly=True, secure=BASE.startswith('https'), samesite='lax'); return r
async def login_mail(a):
    link = f'{BASE}/login/{token(a["id"], "login", 1800)}'; de = a['lang'] == 'de'
    return await asyncio.to_thread(mail.send, a['email'], 'Ihr Zugang zu FeedVisualGuard' if de else 'Your FeedVisualGuard sign-in link',
        (f'Mit diesem Link melden Sie sich an. Er gilt 30 Minuten:\n\n{link}\n\nNicht angefordert? Dann können Sie diese E-Mail ignorieren.' if de else f'Use this link to sign in. It works for 30 minutes:\n\n{link}\n\nDid not ask for it? You can ignore this email.'))

@app.get('/welcome')
async def welcome(req: Request, session_id: str = ''):
    lang = lang_of(req)
    if not re.fullmatch(r'cs_(live|test)_[A-Za-z0-9]{10,200}', session_id): return RedirectResponse('/login', 303)
    try: s = await billing.stripe('GET', 'checkout/sessions/' + session_id)
    except (billing.BillingError, httpx.HTTPError): return RedirectResponse('/login', 303)
    aid = await asyncio.to_thread(billing.grant, s) if time.time() - s.get('created', 0) < 86400 else None
    # A checkout link signs in only shortly after payment; later the e-mail link is needed.
    if aid and db.q('INSERT INTO events VALUES(?,?) ON CONFLICT DO NOTHING', 'welcome:' + session_id, time.time()).count: return signin(aid, '/app?new=1')
    return page(req, 'message.html', lang, '/welcome', pages.msg(lang, 'welcome'))

@app.get('/login')
async def login(req: Request): return page(req, 'login.html', lang_of(req), '/login', pages.msg(lang_of(req), 'login'), sent=False)
@app.post('/login')
async def login_post(req: Request, email: str = Form('')):
    lang = lang_of(req)
    if not allow(req, 'login', 8, 0): return page(req, 'message.html', lang, '/login', pages.msg(lang, 'rate'), 429)
    a = db.q('SELECT * FROM accounts WHERE email=?', email.strip().lower()[:200]).one
    if a: asyncio.create_task(login_mail(a))
    return page(req, 'login.html', lang, '/login', pages.msg(lang, 'login'), sent=True)
@app.get('/login/{t}')
async def login_confirm(req: Request, t: str): return page(req, 'login.html', lang_of(req), '/login', pages.msg(lang_of(req), 'login'), token=t[:100])
@app.post('/login/{t}')
async def login_token(req: Request, t: str):
    r = db.q("DELETE FROM tokens WHERE hash=? AND kind='login' AND expires>? RETURNING account_id", H(t), time.time()).one
    return signin(r['account_id']) if r else page(req, 'message.html', lang_of(req), '/login', pages.msg(lang_of(req), 'expired'), 410)
@app.post('/logout')
async def logout(req: Request):
    a = me(req)
    if a: db.q('DELETE FROM tokens WHERE hash=?', a['sess'])
    r = RedirectResponse('/', 303); r.delete_cookie('fvg_session'); return r

# ---------- workspace ----------
def own(req, fid):
    a = me(req); return a, (db.q('SELECT * FROM feeds WHERE id=? AND account_id=?', fid, a['id']).one if a else None)

@app.get('/app')
async def workspace(req: Request, new: int = 0, error: str = ''):
    a = me(req)
    if not a: return RedirectResponse('/login', 303)
    fs = db.q('SELECT * FROM feeds WHERE account_id=? ORDER BY created', a['id'])
    for f in fs:
        n = {r['verdict']: r['n'] for r in db.q('SELECT verdict,COUNT(*) AS n FROM items WHERE feed_id=? GROUP BY verdict', f['id'])}
        f |= {'fix': n.get('fix', 0), 'review': n.get('review', 0), 'pass': n.get('pass', 0), 'err': texts.err(a['lang'], f['error']) if f['error'] else ''}
    return page(req, 'app.html', a['lang'], '/app', pages.msg(a['lang'], 'app'), a=a, feeds=fs, limits=billing.PLANS.get(a['plan'], {'images': 0, 'feeds': 0}), new=new, error=texts.err(a['lang'], error) if error else '')

@app.post('/app/feeds')
async def feed_add(req: Request, url: str = Form(''), name: str = Form(''), every: str = Form('daily')):
    a = me(req)
    if not a or a['status'] != 'active': return RedirectResponse('/login', 303)
    if db.q('SELECT COUNT(*) AS n FROM feeds WHERE account_id=?', a['id'])[0]['n'] >= billing.PLANS[a['plan']]['feeds']: return RedirectResponse('/app?error=limit', 303)
    try: url = normalise(url); await feeds.load(app.state.web, url, 1)
    except (feeds.FeedError, FetchError) as e: return RedirectResponse(f'/app?error={e}', 303)
    db.q('INSERT INTO feeds(id,account_id,url,name,every,created) VALUES(?,?,?,?,?,?)', secrets.token_hex(8), a['id'], url, (name.strip() or urlsplit(url).hostname)[:80], every if every in monitor.EVERY else 'daily', time.time())
    return RedirectResponse('/app', 303)

@app.post('/app/feeds/{fid}/{act}')
async def feed_act(req: Request, fid: str, act: str):
    a, f = own(req, fid)
    if f and act == 'delete': monitor.delete_feed(fid)
    elif f and act == 'run' and a['status'] == 'active' and f['state'] in ('idle', 'paused'): db.q("UPDATE feeds SET state='queued' WHERE id=?", fid)
    return RedirectResponse('/app', 303)

@app.get('/app/feeds/{fid}')
async def feed_view(req: Request, fid: str, v: str = 'fix', p: int = 1):
    a, f = own(req, fid)
    if not f: return RedirectResponse('/app', 303)
    v = v if v in ('fix', 'review', 'pass') else 'fix'; p = max(1, min(p, 1000))
    rows = db.q('SELECT * FROM items WHERE feed_id=? AND verdict=? ORDER BY item_id LIMIT 51 OFFSET ?', fid, v, (p - 1) * 50)
    for r in rows: r['r'] = texts.render(a['lang'], json.loads(r['result']))
    n = {r['verdict']: r['n'] for r in db.q('SELECT verdict,COUNT(*) AS n FROM items WHERE feed_id=? GROUP BY verdict', fid)}
    return page(req, 'feed.html', a['lang'], '/app', pages.msg(a['lang'], 'app'), a=a, f=f, rows=rows[:50], more=len(rows) > 50, v=v, p=p, n=n, err=texts.err(a['lang'], f['error']) if f['error'] else '')

@app.get('/app/feeds/{fid}/export.csv')
async def feed_csv(req: Request, fid: str):
    a, f = own(req, fid)
    if not f: return RedirectResponse('/app', 303)
    safe = lambda s: "'" + s if s[:1] in ('=', '+', '-', '@', '\t', '\r') else s
    b = io.StringIO(); w = csv.writer(b); w.writerow(['id', 'title', 'image_link', 'verdict', 'findings', 'what_to_do', 'checked_utc'])
    for r in db.q('SELECT * FROM items WHERE feed_id=? ORDER BY verdict,item_id', fid):
        fs = [x for x in texts.render(a['lang'], json.loads(r['result']))['findings'] if x['level'] != 'pass']
        w.writerow([safe(r['item_id']), safe(r['title']), safe(r['image']), r['verdict'], ' | '.join(x['title'] for x in fs), ' | '.join(x['todo'] for x in fs), datetime.fromtimestamp(r['checked'], timezone.utc).strftime('%Y-%m-%d %H:%M')])
    return Response('\ufeff' + b.getvalue(), media_type='text/csv; charset=utf-8', headers={'Content-Disposition': 'attachment; filename="feed-image-report.csv"'})

@app.post('/app/billing')
async def portal(req: Request):
    a = me(req)
    if not a or not a['customer']: return RedirectResponse('/login', 303)
    d = {'customer': a['customer'], 'return_url': BASE + '/app'}
    if os.getenv('STRIPE_PORTAL_CONFIG'): d['configuration'] = os.environ['STRIPE_PORTAL_CONFIG']
    try: return RedirectResponse((await billing.stripe('POST', 'billing_portal/sessions', d))['url'], 303)
    except (billing.BillingError, httpx.HTTPError): return page(req, 'message.html', a['lang'], '/app', pages.msg(a['lang'], 'checkout'), 503)

@app.post('/app/delete')
async def account_delete(req: Request):
    a = me(req)
    if not a: return RedirectResponse('/login', 303)
    if a['status'] == 'active': return page(req, 'message.html', a['lang'], '/app', pages.msg(a['lang'], 'cancel_first'), 409)
    monitor.delete_account(a['id']); r = RedirectResponse('/', 303); r.delete_cookie('fvg_session'); return r

@app.get('/internal/{t}')
async def internal_on(t: str, stats: int = 0):
    if not hmac.compare_digest(t, INTERNAL): return PlainTextResponse('not found', 404)
    r = JSONResponse([dict(x) for x in db.q('SELECT * FROM funnel ORDER BY day DESC,event LIMIT 500')]) if stats else PlainTextResponse('internal visit flag set')
    r.set_cookie('fvg_internal', INTERNAL, max_age=86400 * 90, httponly=True, secure=True, samesite='lax'); return r

@app.exception_handler(404)
async def nf(req, _): return page(req, 'message.html', lang_of(req), req.url.path[:100], pages.msg(lang_of(req), '404'), 404) if not req.url.path.startswith(('/api', '/static')) else JSONResponse({'error': 'not found'}, 404)
@app.exception_handler(Exception)
async def boom(req, e): LOG.error('unhandled %s %s', req.url.path[:60], type(e).__name__); return JSONResponse({'error': texts.err(lang_of(req), 'other')}, 500)
