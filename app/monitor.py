"""Feed monitoring for paid accounts: checks new or changed images only and mails a report."""
import asyncio, hashlib, json, logging, secrets, time
from . import billing, checks, db, feeds, mail, texts
from .net import FetchError, fetch, new_client
LOG = logging.getLogger('fvg.monitor')
EVERY = {'daily': 86400, 'weekly': 604800}
RULES = '1'  # raise to re-check all items after a rule change

def sig(it): return hashlib.sha256(json.dumps([RULES, it['image'], it['title']]).encode()).hexdigest()[:32]

def reserve(aid, limit):
    return db.q("UPDATE accounts SET used=used+1 WHERE id=? AND status='active' AND used<?", aid, limit).count == 1

def refund(aid): db.q('UPDATE accounts SET used=used-1 WHERE id=? AND used>0', aid)

def passing(e): return e in ('timeout', 'unreachable', 'host_not_found', 'http_429') or e.startswith('http_5')

async def run(feed):
    """Look at every image of the feed. Only new or changed images are checked and counted. An image also counts as
    changed when the file behind the same address was replaced."""
    fid = feed['id']; acc = db.q('SELECT * FROM accounts WHERE id=?', feed['account_id']).one
    if not acc or acc['status'] != 'active': db.q("UPDATE feeds SET state='paused' WHERE id=?", fid); return
    plan = billing.PLANS[acc['plan']]; start = time.time(); first = feed['last_run'] == 0
    db.q("UPDATE feeds SET state='running',error='',done=0 WHERE id=?", fid)
    err = ''; new_bad = []; limit_hit = stop = False; n = 0
    async with new_client() as c:
        try: items, total, _, _ = await feeds.load(c, feed['url'], 20000)
        except (feeds.FeedError, FetchError) as e: items, total, err = [], 0, str(e)
        old = {r['item_id']: r for r in db.q('SELECT item_id,sig,tag,hash,verdict FROM items WHERE feed_id=?', fid)}
        seen = {i['id']: i for i in items}
        if not err: db.q('UPDATE feeds SET total=? WHERE id=?', len(seen), fid)
        async def one(it):
            nonlocal limit_hit
            s = sig(it); o = old.get(it['id']); o = o if o and o['sig'] == s else None
            meta = {'tag': o['tag'] if o else ''}; h = ''
            try:
                if not it['image']: raise FetchError('no_image')
                data, *_ = await fetch(c, it['image'], checks.MAX_FILE, 25, meta=meta)
                if data is None: return
                h = hashlib.sha256(data).hexdigest()
                if o and o['hash'] == h: db.q('UPDATE items SET tag=? WHERE feed_id=? AND item_id=?', meta['tag'], fid, it['id']); return
                if not reserve(acc['id'], plan['images']): limit_hit = True; return
                res = await checks.check(c, data, it['title'])
            except FetchError as e:
                if o and passing(str(e)): return  # a short outage does not replace an earlier result
                res = {'verdict': 'fix', 'findings': [{'id': 'fetch_' + str(e), 'level': 'fix', 'p': None}]}; meta['tag'] = ''
                if o and not o['hash']: return  # already reported as not loadable
            except checks.ImageError as e: res = {'verdict': 'fix', 'findings': [{'id': 'fetch_' + str(e), 'level': 'fix', 'p': None}]}
            except checks.Busy: refund(acc['id']); return
            now = time.time()
            db.q('INSERT INTO items(feed_id,item_id,title,image,link,sig,verdict,result,seen,checked,tag,hash) VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(feed_id,item_id) DO UPDATE SET title=excluded.title,image=excluded.image,link=excluded.link,sig=excluded.sig,verdict=excluded.verdict,result=excluded.result,seen=excluded.seen,checked=excluded.checked,tag=excluded.tag,hash=excluded.hash',
                 fid, it['id'], it['title'], it['image'][:2000], it['link'], s, res['verdict'], json.dumps(res), now, now, meta['tag'], h)
            if res['verdict'] == 'fix': new_bad.append((it, res))
        sem = asyncio.Semaphore(6)
        async def lim(it):
            nonlocal n, stop
            async with sem:
                if stop or limit_hit: return
                try: await one(it)
                except Exception as e: LOG.error('item_failed %s', type(e).__name__)
                n += 1
                if n % 10 == 0 and not db.q('UPDATE feeds SET done=? WHERE id=?', n, fid).count: stop = True  # feed was deleted
        await asyncio.gather(*(lim(i) for i in seen.values()))
    if items:
        gone = [k for k in old if k not in seen]
        for k in gone: db.q('DELETE FROM items WHERE feed_id=? AND item_id=?', fid, k)
    if limit_hit: err = 'limit'
    if not db.q("UPDATE feeds SET state='idle',error=?,done=?,last_run=?,next_run=? WHERE id=?", err, n, start, start + EVERY.get(feed['every'], 86400), fid).count:
        db.q('DELETE FROM items WHERE feed_id=?', fid); return
    if new_bad or err or first:
        subject, body = texts.report(acc['lang'], feed, len(seen), new_bad, err, first)
        await asyncio.to_thread(mail.send, acc['email'], subject, body)

def cleanup():
    cut = time.time() - 30 * 86400
    for a in db.q("SELECT id FROM accounts WHERE status='ended' AND ended<?", cut): delete_account(a['id'])
    db.q('DELETE FROM tokens WHERE expires<?', time.time()); db.q('DELETE FROM events WHERE at<? AND id<>\'cursor\'', cut)

def delete_feed(fid): db.q('DELETE FROM items WHERE feed_id=?', fid); db.q('DELETE FROM feeds WHERE id=?', fid)
def delete_account(aid):
    for f in db.q('SELECT id FROM feeds WHERE account_id=?', aid): delete_feed(f['id'])
    db.q('DELETE FROM tokens WHERE account_id=?', aid); db.q('DELETE FROM accounts WHERE id=?', aid)

async def loop():
    db.q("UPDATE feeds SET state='queued' WHERE state='running'"); last = 0; active = {}
    while True:
        try:
            now = time.time()
            for k in [k for k, t in active.items() if t.done()]:
                if active.pop(k).exception(): db.q("UPDATE feeds SET state='idle',error='internal',next_run=? WHERE id=?", now + 1800, k)
            for f in db.q("SELECT * FROM feeds WHERE state='queued' OR (state='idle' AND next_run<?) ORDER BY next_run LIMIT 20", now):
                if len(active) < 2 and f['id'] not in active: active[f['id']] = asyncio.create_task(run(f))
            if now - last > 3600: last = now; cleanup()
        except Exception as e: LOG.error('loop_failed %s', type(e).__name__)
        await asyncio.sleep(3)
