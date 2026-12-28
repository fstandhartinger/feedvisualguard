"""Outbound fetches of customer-supplied URLs. Only public addresses, pinned after the check, size-capped."""
import asyncio, ipaddress, socket
from urllib.parse import urljoin, urlsplit
import httpx

UA = 'FeedVisualGuard/1.0 (+https://feedvisualguard.decisionmodels.io/bot)'

class FetchError(ValueError):
    pass

def _public(ip: str) -> bool:
    a = ipaddress.ip_address(ip)
    m = getattr(a, 'ipv4_mapped', None)
    if m: a = m
    return a.is_global and not a.is_multicast and not a.is_reserved and not (a.version == 6 and (a.sixtofour or a.teredo))

async def _resolve(host: str, port: int) -> str:
    try:
        infos = await asyncio.wait_for(asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM), 5)
    except (OSError, asyncio.TimeoutError, UnicodeError):
        raise FetchError('host_not_found')
    ips = [i[4][0] for i in infos]
    if not ips or not all(_public(i) for i in ips):
        raise FetchError('address_not_allowed')
    v4 = [i for i in ips if ':' not in i]
    return (v4 or ips)[0]

def normalise(url: str) -> str:
    url = (url or '').strip()
    if url and '://' not in url:
        url = 'https://' + url
    p = urlsplit(url)
    try: port = p.port
    except ValueError: raise FetchError('bad_url')
    if p.scheme not in ('http', 'https') or not p.hostname or p.username or p.password or len(url) > 2000 or port not in (None, 80, 443):
        raise FetchError('bad_url')
    return url

async def fetch(client: httpx.AsyncClient, url: str, max_bytes: int, timeout: float = 15, partial: int = 0, meta: dict | None = None):
    """Return (bytes, content_type, final_url, complete). With partial>0 stop after that many bytes.
    meta['tag'] is the server's version mark of a file. If it is still the same, bytes is None and nothing is downloaded."""
    url = normalise(url)
    try:
        async with asyncio.timeout(timeout):
            for _ in range(4):
                p = urlsplit(url)
                port = p.port or (443 if p.scheme == 'https' else 80)
                ip = await _resolve(p.hostname, port)
                target = httpx.URL(url).copy_with(host=ip)
                hdr = {'Host': p.netloc, 'User-Agent': UA, 'Accept': '*/*', 'Accept-Encoding': 'gzip'}
                if partial: hdr |= {'Range': f'bytes=0-{partial - 1}', 'Accept-Encoding': 'identity'}
                async with client.stream('GET', target, headers=hdr, extensions={'sni_hostname': p.hostname}, follow_redirects=False) as r:
                    if r.status_code in (301, 302, 303, 307, 308) and r.headers.get('location'):
                        url = normalise(urljoin(url, r.headers['location']))
                        continue
                    if r.status_code not in (200, 206):
                        raise FetchError(f'http_{r.status_code}')
                    if meta is not None:
                        e, l = r.headers.get('etag', ''), r.headers.get('last-modified', '')
                        tag = '|'.join((e, l, r.headers.get('content-length', ''), url))[:600] if e or l else ''
                        if tag and tag == meta.get('tag'): return None, '', url, True
                        meta['tag'] = tag
                    buf = bytearray()
                    async for chunk in r.aiter_bytes(65536):
                        buf += chunk
                        if partial and len(buf) >= partial:
                            return bytes(buf), r.headers.get('content-type', ''), url, False
                        if len(buf) > max_bytes:
                            raise FetchError('too_large')
                    return bytes(buf), r.headers.get('content-type', ''), url, r.status_code == 200
            raise FetchError('too_many_redirects')
    except (TimeoutError, httpx.TimeoutException):
        raise FetchError('timeout')
    except httpx.HTTPError:
        raise FetchError('unreachable')

def new_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=15, trust_env=False, limits=httpx.Limits(max_connections=40, max_keepalive_connections=0))
