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

async def run(feed):
    fid = feed['id']; acc = db.q('SELECT * FROM accounts WHERE id=?', feed['account_id']).one
    if not acc or acc['status'] != 'active': db.q("UPDATE feeds SET state='paused' WHERE id=?", fid); return
    plan = billing.PLANS[acc['plan']]; start = time.time(); first = feed['last_run'] == 0
    db.q("UPDATE feeds SET state='running',error='',done=0 WHERE id=?", fid)
    err = ''; new_bad = []; limit_hit = False
    async with new_client() as c:
        try: items, total, _, _ = await feeds.load(c, feed['url'], 20000)
        except (feeds.FeedError, FetchError) as e: items, total, err = [], 0, str(e)
        old = {r['item_id']: r['sig'] for r in db.q('SELECT item_id,sig FROM items WHERE feed_id=?', fid)}
        seen = {i['id']: i for i in items}; todo = [i for i in seen.values() if old.get(i['id']) != sig(i)]
        if not err:
            db.q('UPDATE feeds SET total=? WHERE id=?', len(seen), fid)
            db.q('UPDATE feeds SET done=? WHERE id=?', len(seen) - len(todo), fid)
        async def one(it):
            nonlocal limit_hit
            if limit_hit or not db.q('SELECT 1 AS x FROM feeds WHERE id=?', fid): return
            if not reserve(acc['id'], plan['images']): limit_hit = True; return
            try:
                if not it['image']: raise FetchError('no_image')
                data, *_ = await fetch(c, it['image'], checks.MAX_FILE, 25)
                res = await checks.check(c, data, it['title'])
            except (FetchError, checks.ImageError) as e:
                res = {'verdict': 'fix', 'findings': [{'id': 'fetch_' + str(e), 'level': 'fix', 'p': None}]}
                if str(e) in ('timeout', 'unreachable', 'host_not_found'): refund(acc['id'])
            except checks.Busy: refund(acc['id']); return
            now = time.time()
            db.q('INSERT INTO items VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(feed_id,item_id) DO UPDATE SET title=excluded.title,image=excluded.image,link=excluded.link,sig=excluded.sig,verdict=excluded.verdict,result=excluded.result,seen=excluded.seen,checked=excluded.checked',
                 fid, it['id'], it['title'], it['image'][:2000], it['link'], sig(it), res['verdict'], json.dumps(res), now, now)
            db.q('UPDATE feeds SET done=done+1 WHERE id=?', fid)
            if res['verdict'] == 'fix': new_bad.append((it, res))
        sem = asyncio.Semaphore(4)
        async def lim(it):
            async with sem:
                try: await one(it)
                except Exception as e: LOG.error('item_failed %s', type(e).__name__)
        await asyncio.gather(*(lim(i) for i in todo))
    if items:
        gone = [k for k in old if k not in seen]
        for k in gone: db.q('DELETE FROM items WHERE feed_id=? AND item_id=?', fid, k)
    if limit_hit: err = 'limit'
    if not db.q("UPDATE feeds SET state='idle',error=?,last_run=?,next_run=? WHERE id=?", err, start, start + EVERY.get(feed['every'], 86400), fid).count: return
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
