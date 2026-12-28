(() => {
  document.querySelectorAll('form[data-confirm]').forEach(f => f.addEventListener('submit', e => { if (!confirm(f.dataset.confirm)) e.preventDefault(); }));
  if (document.querySelector('[data-refresh]')) setTimeout(() => { const a = document.activeElement; if (!a || !/INPUT|SELECT/.test(a.tagName)) location.replace(location.pathname); }, 6000);
  const tool = document.getElementById('tool'); if (!tool) return;
  const de = tool.dataset.lang === 'de', out = document.getElementById('out'), img = document.getElementById('p-image'), feed = document.getElementById('p-feed'), file = document.getElementById('file'), drop = tool.querySelector('.drop');
  const t = de ? { fix: 'Korrigieren', review: 'Bitte ansehen', pass: 'Bestanden', none: 'Nicht geprüft', fixS: 'Dieses Bild verstößt wahrscheinlich gegen Googles Bildregeln.', reviewS: 'Kein klarer Verstoß, aber ein Blick lohnt sich.', passS: 'Kein Verstoß gegen die geprüften Bildregeln gefunden.', wait: 'Bild wird geprüft …', waitF: 'Feed wird gelesen, Bilder werden gemessen. Das kann bis zu einer Minute dauern …', net: 'Keine Verbindung. Bitte erneut versuchen.', big: 'Dieses Bild ist größer als 16 MB. Das ist auch Googles Grenze.', max: 'Es werden die ersten 5 Bilder geprüft.', up: 'Den ganzen Feed prüfen und neue Bilder täglich überwachen:', cta: 'Shop-Tarif starten, 39 € pro Monat', prod: 'Produkte im Feed', small: 'gemessene Bilder unter 500 px', bad: 'von 5 geprüften zu korrigieren', badN: n => `von ${n} geprüften zu korrigieren`, smallH: 'Zu klein für die Regel ab 31. Januar 2027:', smallMore: (a, b) => `Gezeigt werden ${a} von ${b}.`, deep: 'Vollständig geprüfte Bilder', meas: (m, u, x) => `${m} Bilder gemessen` + (u ? `, ${u} nicht lesbar` : '') + (x ? `, ${x} Produkte ohne Bild` : '') + '.', rest: n => `Ihr Feed hat ${n} Produkte. Alle prüfen und neue Bilder täglich überwachen:` }
    : { fix: 'Fix this image', review: 'Take a look', pass: 'Pass', none: 'Not checked', fixS: 'This image probably breaks Google’s image rules.', reviewS: 'No clear violation, but worth a look.', passS: 'We found no conflict with the image rules we check.', wait: 'Checking the image …', waitF: 'Reading the feed and measuring images. This can take up to a minute …', net: 'No connection. Please try again.', big: 'This image is larger than 16 MB, which is also Google’s limit.', max: 'The first 5 images are checked.', up: 'Check the whole feed and watch new images every day:', cta: 'Start Shop plan, €39 a month', prod: 'products in the feed', small: 'measured images under 500 px', badN: n => `of ${n} checked need a fix`, smallH: 'Too small for the rule from 31 January 2027:', smallMore: (a, b) => `Showing ${a} of ${b}.`, deep: 'Fully checked images', meas: (m, u, x) => `${m} images measured` + (u ? `, ${u} not readable` : '') + (x ? `, ${x} products without an image` : '') + '.', rest: n => `Your feed has ${n} products. Check all of them and watch new images every day:` };
  const el = (n, c, s) => { const e = document.createElement(n); if (c) e.className = c; if (s != null) e.textContent = s; return e; };
  const num = n => n.toLocaleString(de ? 'de-DE' : 'en-GB');
  const tabs = [['t-image', img], ['t-feed', feed]];
  const pick = i => tabs.forEach(([id, p], j) => { const b = document.getElementById(id); b.setAttribute('aria-selected', i === j); b.tabIndex = i === j ? 0 : -1; p.hidden = i !== j; });
  tabs.forEach(([id], i) => { const b = document.getElementById(id); b.tabIndex = b.getAttribute('aria-selected') === 'true' ? 0 : -1; b.onclick = () => pick(i); b.onkeydown = e => { if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') { pick(1 - i); document.getElementById(tabs[1 - i][0]).focus(); } }; });
  const err = s => { const p = el('p', 'note bad', s); p.setAttribute('role', 'alert'); return p; };
  const busy = on => tool.querySelectorAll('button').forEach(b => { if (b.getAttribute('role') !== 'tab') b.disabled = on; });
  const upsell = s => { const u = el('div', 'up'); u.append(el('p', '', s)); const a = el('a', 'btn', t.cta); a.href = '/checkout/shop?lang=' + (de ? 'de' : 'en'); a.rel = 'nofollow'; u.append(a); return u; };
  const card = (r, src, name) => {
    const c = el('div', 'res'), f = el('div', 'frame');
    if (src) { const i = el('img'); i.alt = name || ''; i.src = src; i.onerror = () => i.remove(); f.append(i); }
    const b = el('div'); if (name) b.append(el('div', 'hint', name));
    b.append(el('p', 'vd ' + r.verdict, t[r.verdict])); if (t[r.verdict + 'S']) b.append(el('div', 'hint', t[r.verdict + 'S']));
    const ul = el('ul', 'finds');
    r.findings.forEach(x => { const li = el('li'); li.append(el('span', 'dot ' + x.level)); if (x.p != null) li.append(el('span', 'p', Math.min(99, Math.round(x.p * 100)) + ' %')); li.append(el('strong', '', x.title)); if (x.level !== 'pass' && x.why) li.append(el('small', '', x.why)); if (x.todo) li.append(el('small', 'todo', '→ ' + x.todo)); ul.append(li); });
    b.append(ul); c.append(f, b); return c;
  };
  const post = async (url, fd) => { let r; try { r = await fetch(url, { method: 'POST', body: fd, headers: de ? { 'X-Lang': 'de' } : {} }); } catch { return { error: t.net }; } try { return await r.json(); } catch { return { error: t.net }; } };
  const show = () => { if (out.getBoundingClientRect().top > innerHeight * .75) out.scrollIntoView({ block: 'center' }); };
  async function images(jobs) {
    busy(true); out.replaceChildren(); let ok = 0;
    for (const j of jobs) {
      const w = el('div', 'wait', t.wait); out.append(w); show();
      const r = j.size > 16e6 ? { error: t.big } : await post('/api/check', j.fd);
      w.replaceWith(r.error ? err((j.name ? j.name + ': ' : '') + r.error) : card(r, j.src, j.name)); if (!r.error) ok++;
      if (r.code === 'rate') { ok++; break; }
    }
    if (ok) out.append(upsell(t.up)); busy(false);
  }
  const fromFiles = list => { const a = [...list], title = img.title2.value.trim(); images(a.slice(0, 5).map(f => { const fd = new FormData(); fd.append('image', f); if (a.length === 1) fd.append('title', title); return { fd, name: f.name, size: f.size, src: URL.createObjectURL(f) }; })).then(() => { if (a.length > 5) out.prepend(el('p', 'hint', t.max)); }); };
  img.title2 = img.querySelector('[name=title]'); const urlIn = img.querySelector('[name=url]');
  file.onchange = () => { if (file.files.length) fromFiles(file.files); };
  img.onsubmit = e => { e.preventDefault(); const u = urlIn.value.trim(); if (u) { const fd = new FormData(); fd.append('url', u); fd.append('title', img.title2.value.trim()); images([{ fd, name: u.length > 70 ? u.slice(0, 67) + '…' : u }]); } else if (file.files.length) fromFiles(file.files); else out.replaceChildren(err(de ? 'Bitte zuerst ein Bild wählen oder eine Adresse eingeben.' : 'Choose an image or enter an address first.')); };
  ['dragover', 'dragenter'].forEach(n => drop.addEventListener(n, e => { e.preventDefault(); drop.classList.add('over'); }));
  ['dragleave', 'drop'].forEach(n => drop.addEventListener(n, e => { e.preventDefault(); drop.classList.remove('over'); }));
  drop.addEventListener('drop', e => { if (e.dataTransfer.files.length) fromFiles(e.dataTransfer.files); });
  tool.querySelectorAll('[data-sample]').forEach(b => b.onclick = () => { pick(0); const fd = new FormData(); fd.append('sample', b.dataset.sample); fd.append('title', b.dataset.title); images([{ fd, name: b.dataset.title, src: '/static/samples/' + b.dataset.sample + '.jpg' }]); });
  const ex = document.getElementById('exfeed'); ex.onclick = () => { feed.querySelector('[name=url]').value = ex.dataset.url; feed.requestSubmit(); };
  feed.onsubmit = async e => {
    e.preventDefault(); busy(true); out.replaceChildren(el('div', 'wait', t.waitF)); show();
    const r = await post('/api/check-feed', new FormData(feed)); busy(false);
    if (r.error) { out.replaceChildren(err(r.error)); if (r.code === 'rate') out.append(upsell(t.up)); return; }
    const s = el('div', 'sum'), done = r.items.filter(i => i.verdict !== 'none'), bad = done.filter(i => i.verdict === 'fix').length;
    [[num(r.total) + (r.more ? '+' : ''), t.prod, 0], [num(r.small_total), t.small, r.small_total], [num(bad), t.badN(done.length), bad]].forEach(([n, l, hot]) => { const d = el('div', hot ? 'hot' : ''); d.append(el('b', '', n), l); s.append(d); });
    out.replaceChildren(s, el('p', 'hint', t.meas(r.measured, r.unreadable, r.missing)));
    if (r.small.length) { out.append(el('strong', '', t.smallH)); const ul = el('ul', 'smalls'); r.small.forEach(i => ul.append(el('li', '', `${i.title || i.id}: ${i.w} × ${i.h} px`))); out.append(ul); if (r.small_total > r.small.length) out.append(el('p', 'hint', t.smallMore(r.small.length, r.small_total))); }
    out.append(upsell(r.total > 5 ? t.rest(num(r.total) + (r.more ? '+' : '')) : t.up));
    if (r.items.length) { out.append(el('h3', 'deep', t.deep)); r.items.forEach(i => out.append(card(i, null, i.title || i.id))); }
  };
})();
