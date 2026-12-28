"""Stripe Checkout, events and account state. Entitlement comes only from our own two prices."""
import os, secrets, time
import httpx
from . import db

PLANS = {'shop': {'env': 'STRIPE_PRICE_SHOP', 'images': 2500, 'feeds': 5, 'eur': 39}, 'agency': {'env': 'STRIPE_PRICE_AGENCY', 'images': 15000, 'feeds': 50, 'eur': 99}}
BASE = os.getenv('PUBLIC_URL', 'https://feedvisualguard.decisionmodels.io')
# Older public address: pages redirect (301); API, running checkouts, files and signed-in sessions are served there directly.
OLD_HOST = 'feedvisual.app.mintapis.com'

class BillingError(ValueError): pass

def price_plan(price): return next((p for p, v in PLANS.items() if price and os.getenv(v['env']) == price), None)

async def stripe(method, path, data=None, idem=None):
    key = os.getenv('STRIPE_SECRET_KEY', '')
    if not key: raise BillingError('not_configured')
    async with httpx.AsyncClient(timeout=25, trust_env=False) as c:
        r = await c.request(method, 'https://api.stripe.com/v1/' + path, auth=(key, ''), data=data, headers={'Idempotency-Key': idem} if idem else {})
    if r.status_code >= 400: raise BillingError(f'stripe_{r.status_code}')
    return r.json()

async def checkout(plan, lang, email=None, customer=None):
    price = os.getenv(PLANS[plan]['env'], '')
    if not price: raise BillingError('not_configured')
    de = lang == 'de'; t = f'{BASE}/de/agb' if de else f'{BASE}/terms'; a = f'{BASE}/de/avv' if de else f'{BASE}/dpa'
    msg = (f'Mit dem Abschluss bestätigen Sie, als Unternehmer zu handeln, und akzeptieren die [AGB]({t}) und den [AVV]({a}). Monatlich kündbar.' if de else
           f'By subscribing you confirm that you act as a business and accept the [Terms]({t}) and the [DPA]({a}). Cancel any month.')
    d = {'mode': 'subscription', 'line_items[0][price]': price, 'line_items[0][quantity]': '1', 'locale': 'de' if de else 'en',
         'success_url': f'{BASE}/welcome?session_id={{CHECKOUT_SESSION_ID}}', 'cancel_url': f'{BASE}{"/de/" if de else "/"}#pricing',
         'billing_address_collection': 'required', 'tax_id_collection[enabled]': 'true', 'automatic_tax[enabled]': 'true',
         'custom_text[submit][message]': msg, 'metadata[app]': 'feedvisual', 'metadata[plan]': plan, 'metadata[lang]': lang,
         'subscription_data[metadata][app]': 'feedvisual', 'subscription_data[metadata][plan]': plan}
    if customer: d |= {'customer': customer, 'customer_update[address]': 'auto', 'customer_update[name]': 'auto'}
    elif email: d['customer_email'] = email
    return await stripe('POST', 'checkout/sessions', d)

KINDS = ['checkout.session.completed', 'checkout.session.async_payment_succeeded', 'customer.subscription.updated', 'customer.subscription.deleted', 'invoice.paid']

async def new_events():
    """Read finished Stripe events since the last run, oldest first. Used instead of a webhook endpoint."""
    cur = db.q("SELECT at FROM events WHERE id='cursor'").one; since = int(cur['at']) - 300 if cur else int(time.time()) - 3600
    qs = '&'.join(f'types[]={k}' for k in KINDS); out, after = [], ''
    for _ in range(50):
        d = await stripe('GET', f'events?limit=100&created[gte]={since}&{qs}{after}')
        out += d['data']
        if not d.get('has_more'): break
        after = '&starting_after=' + d['data'][-1]['id']
    return out[::-1]

def set_cursor(at): db.q("INSERT INTO events VALUES('cursor',?) ON CONFLICT(id) DO UPDATE SET at=excluded.at", at)

def grant(session):
    """Create or update the account for a finished checkout session. Safe to run twice."""
    plan = (session.get('metadata') or {}).get('plan')
    if (session.get('metadata') or {}).get('app') != 'feedvisual' or plan not in PLANS or session.get('status') != 'complete' or session.get('payment_status') not in ('paid', 'no_payment_required'): return None
    email = ((session.get('customer_details') or {}).get('email') or session.get('customer_email') or '').strip().lower()
    if not email: return None
    lang = 'de' if session['metadata'].get('lang') == 'de' else 'en'; now = time.time()
    with db.tx() as q:
        a = q('SELECT * FROM accounts WHERE email=?', email).one
        if a and a['subscription'] == session.get('subscription'): return a['id']
        if a: q("UPDATE accounts SET plan=?,status='active',customer=?,subscription=?,lang=?,period_start=?,used=0,ended=NULL WHERE id=?", plan, session.get('customer'), session.get('subscription'), lang, now, a['id']); return a['id']
        aid = secrets.token_hex(12)
        q("INSERT INTO accounts(id,email,plan,status,customer,subscription,lang,period_start,used,created) VALUES(?,?,?,'active',?,?,?,?,0,?)", aid, email, plan, session.get('customer'), session.get('subscription'), lang, now, now)
        return aid

def apply(event):
    """Returns 'paid' for a new paid checkout."""
    o = event['data']['object']; kind = event['type']
    if db.q('SELECT 1 AS x FROM events WHERE id=?', event['id']): return None
    out = None
    if kind in ('checkout.session.completed', 'checkout.session.async_payment_succeeded'):
        if grant(o): out = 'paid'
    elif kind in ('customer.subscription.updated', 'customer.subscription.deleted'):
        items = ((o.get('items') or {}).get('data') or [{}]); plan = price_plan((items[0].get('price') or {}).get('id'))
        live = kind.endswith('updated') and o.get('status') in ('active', 'trialing', 'past_due') and plan
        a = db.q('SELECT * FROM accounts WHERE subscription=?', o.get('id')).one
        if a:
            if live: db.q("UPDATE accounts SET plan=?,status='active',ended=NULL WHERE id=?", plan, a['id'])
            else: db.q("UPDATE accounts SET status='ended',ended=? WHERE id=?", time.time(), a['id'])
    elif kind == 'invoice.paid' and o.get('billing_reason') == 'subscription_cycle':
        sub = o.get('subscription') or (((o.get('parent') or {}).get('subscription_details') or {}).get('subscription'))
        if sub: db.q('UPDATE accounts SET period_start=?,used=0 WHERE subscription=?', time.time(), sub)
    db.q('INSERT INTO events VALUES(?,?) ON CONFLICT DO NOTHING', event['id'], time.time())
    return out
