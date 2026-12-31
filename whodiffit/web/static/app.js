// The case list and board, the sections of a case, and the copy buttons.
// Text is only ever set with textContent.
(() => {
  const all = (s, r = document) => [...r.querySelectorAll(s)];
  const one = (s, r = document) => r.querySelector(s);
  const live = 'live' in document.body.dataset;
  const find = one('#find');

  // Each board column starts short. Its button shows the next cards.
  const FIRST = 5, NEXT = 10;
  let more = {};
  if (live) try { more = JSON.parse(sessionStorage.getItem('wd-more')) || {}; } catch { /* storage is off */ }

  // Home. The address keeps the view and the search: /?show=proven&q=orders
  const pressed = name => one(`[data-${name}][aria-pressed=true]`)?.dataset[name] || '';
  const press = (name, value) => all(`[data-${name}][aria-pressed]`).forEach(b => { b.ariaPressed = b.dataset[name] === value; });
  const update = () => {
    const word = find.value.trim().toLowerCase(), board = pressed('view') === 'board', show = pressed('show');
    // A chosen status filters the list only. The board already has a column for each.
    const found = x => x.textContent.toLowerCase().includes(word);
    const fits = x => board || !show || x.dataset.status === show;
    const rows = all('tr[data-status]'), hits = rows.filter(found), n = hits.filter(fits).length;
    [...rows, ...all('.ticket')].forEach(x => { x.hidden = !found(x) || !fits(x); });
    all('[data-count]').forEach(c => { c.textContent = hits.filter(r => !c.dataset.count || r.dataset.status === c.dataset.count).length; });
    all('[data-lane]').forEach(l => {
      const k = l.dataset.lane, cards = all('.ticket', l).filter(x => !x.hidden);
      const limit = FIRST + (more[k] || 0), rest = cards.length - limit, button = one('[data-more]', l);
      cards.forEach((x, i) => { x.hidden = i >= limit; });
      button.hidden = cards.length <= FIRST;
      button.dataset.less = rest > 0 ? '' : 'yes';
      one('span', button).textContent = rest > 0 ? `Show ${Math.min(rest, NEXT)} more` : 'Show less';
    });
    one('.strip').hidden = board;
    one('.list').hidden = board || !n;
    one('.board').hidden = !board || !n;
    one('#none').hidden = n > 0;
    one('[data-clear]').hidden = !word;
    one('#count').textContent = n === 1 ? '1 case' : n + ' cases';
    if (!live) return;
    const q = new URLSearchParams();
    if (board) q.set('view', 'board');
    if (show) q.set('show', show);
    if (word) q.set('q', find.value.trim());
    const query = q.size ? '?' + q : '';
    try { history.replaceState(null, '', location.pathname + query); sessionStorage.setItem('wd-cases', query); } catch { /* opened as a file */ }
  };
  // Each case name glides from its row to its card, so the eye can follow it.
  const glide = change => {
    const step = () => { change(); update(); };
    if (!document.startViewTransition || matchMedia('(prefers-reduced-motion:reduce)').matches) return step();
    const mark = on => all('.home [data-case] .name').forEach(a => {
      a.style.viewTransitionName = on && a.getClientRects().length ? 'case-' + a.closest('[data-case]').dataset.case : '';
    });
    mark(true);
    const t = document.startViewTransition(() => { mark(false); step(); mark(true); });
    t.ready.catch(() => {});
    t.finished.catch(() => {}).then(() => mark(false));
  };
  if (find) {
    if (live) {
      const q = new URLSearchParams(location.search), show = q.get('show');
      press('view', q.get('view') === 'board' ? 'board' : 'list');
      press('show', all('.strip [data-show]').some(b => b.dataset.show === show) ? show : '');
      find.value = q.get('q') || '';
    }
    update();
    if (live) try {
      // "Back to cases" also returns to the same place on the page.
      if (sessionStorage.getItem('wd-back')) scrollTo(0, +sessionStorage.getItem('wd-top'));
      sessionStorage.removeItem('wd-back');
      addEventListener('pagehide', () => sessionStorage.setItem('wd-top', scrollY));
    } catch { /* storage is off */ }
    find.addEventListener('input', update);
  } else if (live) {
    // "Back to cases" returns to the view, status and search that were open.
    try { all('[data-back]').forEach(a => { a.search = sessionStorage.getItem('wd-cases') || ''; }); } catch { /* storage is off */ }
  }

  const openTab = (tab, focus) => {
    all('[role=tab]', tab.closest('[role=tablist]')).forEach(t => {
      const on = t === tab;
      t.ariaSelected = on;
      t.tabIndex = on ? 0 : -1;
      document.getElementById(t.getAttribute('aria-controls')).hidden = !on;
    });
    if (focus) tab.focus();
    if (live) try { history.replaceState(null, '', '#' + tab.id.slice(4)); } catch { /* opened as a file */ }
  };
  // The address keeps the open section: case.html#tests
  const openHash = () => {
    const tab = document.getElementById('tab-' + location.hash.slice(1));
    if (tab) openTab(tab);
  };
  if (live) { openHash(); addEventListener('hashchange', openHash); }
  // The time used by a running case. The server gives the seconds in data-clock, and each update corrects them.
  const clocks = all('[data-clock]').map(el => ({ el }));
  const tick = () => clocks.forEach(c => {
    const given = c.el.dataset.clock, now = performance.now();
    if (given === 'stop') return;
    if (given !== c.given) { c.given = given; c.from = now; }
    const t = +given + Math.floor((now - c.from) / 1000), two = n => String(n).padStart(2, '0');
    const h = Math.floor(t / 3600), m = Math.floor(t / 60) % 60;
    c.el.textContent = (h ? h + ':' + two(m) : m) + ':' + two(t % 60);
  });
  if (clocks.length) { tick(); setInterval(tick, 1000); }
  const copyText = async text => {
    try { await navigator.clipboard.writeText(text); return true; } catch { /* try the older way */ }
    const box = document.createElement('textarea'), was = document.activeElement;
    box.value = text; box.className = 'sr'; document.body.append(box); box.select();
    const ok = document.execCommand('copy');
    box.remove(); was?.focus();
    return ok;
  };
  document.addEventListener('click', async e => {
    const tab = e.target.closest('[role=tab]');
    if (tab) return openTab(tab);
    const view = e.target.closest('[data-view]');
    if (view) return glide(() => press('view', view.dataset.view));
    const show = e.target.closest('[data-show]');
    if (show) return glide(() => press('show', show.dataset.show));
    const skip = e.target.closest('[data-skip]');
    if (skip) { e.preventDefault(); return one('main', skip.parentNode).focus(); }
    if (live && e.target.closest('[data-back]')) try { sessionStorage.setItem('wd-back', '1'); } catch { /* storage is off */ }
    if (e.target.closest('[data-clear]')) { find.value = ''; update(); return find.focus(); }
    const next = e.target.closest('[data-more]');
    if (next) {
      const k = next.dataset.more, shown = all('.ticket', next.parentNode).filter(x => !x.hidden);
      more[k] = next.dataset.less ? 0 : (more[k] || 0) + NEXT;
      if (live) try { sessionStorage.setItem('wd-more', JSON.stringify(more)); } catch { /* storage is off */ }
      update();
      if (more[k]) one('.name', all('.ticket', next.parentNode).filter(x => !x.hidden)[shown.length]).focus({ preventScroll: true });
      else next.scrollIntoView({ block: 'nearest' });
      return;
    }
    const copy = e.target.closest('[data-copy]');
    if (copy) {
      const label = one('span', copy), was = label.textContent;
      if (was === 'Copied' || was === 'Could not copy') return;
      const text = document.getElementById(copy.dataset.copy).textContent.trim();
      const done = await copyText(text);
      label.textContent = done ? 'Copied' : 'Could not copy';
      copy.toggleAttribute('data-done', done);
      setTimeout(() => { label.textContent = was; copy.removeAttribute('data-done'); }, 1600);
    }
  });
  document.addEventListener('keydown', e => {
    const tab = e.target.closest?.('[role=tab]');
    if (!tab) return;
    const tabs = all('[role=tab]:not([hidden])', tab.closest('[role=tablist]')), i = tabs.indexOf(tab), n = tabs.length;
    const to = { ArrowUp: (i + n - 1) % n, ArrowDown: (i + 1) % n, Home: 0, End: n - 1 }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    openTab(tabs[to], true);
  });
})();
