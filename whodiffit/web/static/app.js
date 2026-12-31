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
  const size = one('#size'), pager = one('.pager'), cause = one('#cause'), time = one('#time'), error = one('#error');
  const filters = [error, cause, time];
  const text = (s, row) => one(s, row).textContent.replace(/\s+/g, ' ').trim();
  // Each case has a row in the list and a card on the board. Both are found by the words of the row.
  const cards = new Map(all('.ticket').map(card => [card.dataset.case, card]));
  const cases = all('tr[data-status]').map(row => ({
    row, card: cards.get(row.dataset.case), status: row.dataset.status, words: row.textContent.toLowerCase(),
    cause: text('.cause', row), error: text('.error', row), when: Date.parse(one('time', row).dateTime),
  }));
  // The causes and reasons in the list, under their status. What a running case tests now is not one of them.
  if (cause) all('.shows [data-show]').filter(b => !['', 'running'].includes(b.dataset.show)).forEach(b => {
    const names = new Set(cases.filter(c => c.status === b.dataset.show && c.cause).map(c => c.cause));
    if (!names.size) return;
    const group = document.createElement('optgroup');
    group.label = one('.state', b).textContent.trim();
    group.append(...[...names].sort().map(name => new Option(name)));
    cause.append(group);
  });
  if (error) error.append(...[...new Set(cases.map(c => c.error).filter(Boolean))].sort().map(name => new Option(name)));
  const since = days => days === 'today' ? new Date().setHours(0, 0, 0, 0) : days ? Date.now() - days * 864e5 : 0;
  let page = 1;
  const update = (to = 1) => {
    const word = find.value.trim().toLowerCase(), board = pressed('view') === 'board', show = pressed('show');
    const from = since(time.value);
    const hits = cases.filter(c => c.words.includes(word) && c.when >= from
      && (!cause.value || c.cause === cause.value) && (!error.value || c.error === error.value));
    // A chosen status filters the list only. The board already has a column for each.
    const fits = hits.filter(c => board || !show || c.status === show), n = fits.length;
    const last = Math.max(1, Math.ceil(n / size.value));
    page = Math.min(Math.max(1, to), last);
    const start = (page - 1) * size.value, end = Math.min(n, page * size.value);
    const listed = new Set(fits.slice(start, end)), found = new Set(hits);
    cases.forEach(c => { c.row.hidden = !listed.has(c); c.card.hidden = !found.has(c); });
    all('[data-count]').forEach(x => { x.textContent = hits.filter(c => !x.dataset.count || c.status === x.dataset.count).length; });
    pager.hidden = n <= size.options[0].value;  // one short page needs no buttons
    one('.range').textContent = `${start + 1}–${end} of ${n}`;
    one('[data-turn="-1"]').disabled = page === 1;
    one('[data-turn="1"]').disabled = page === last;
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
    one('[data-clear]').hidden = !word && !filters.some(f => f.value);
    // The board has no headings, so what is chosen also stands beside the search.
    filters.forEach(f => {
      const chosen = one(`[data-any=${f.id}]`);
      chosen.hidden = !f.value;
      one('.value', chosen).textContent = f.selectedOptions[0].textContent;
    });
    const total = n === 1 ? '1 case' : n + ' cases';
    one('#count').textContent = board || last === 1 ? total : `${start + 1} to ${end} of ${total}`;
    if (!live) return;
    const q = new URLSearchParams();
    if (board) q.set('view', 'board');
    if (show) q.set('show', show);
    if (word) q.set('q', find.value.trim());
    if (time.value) q.set('time', time.value);
    // Text of a case does not go into an address.
    if (cause.value) q.set('cause', 'chosen');
    if (error.value) q.set('error', 'chosen');
    if (size.selectedIndex) q.set('size', size.value);
    if (page > 1 && !board) q.set('page', page);
    const query = q.size ? '?' + q : '';
    try { history.replaceState(null, '', location.pathname + query); sessionStorage.setItem('wd-cases', query); sessionStorage.setItem('wd-cause', cause.value); sessionStorage.setItem('wd-error', error.value); } catch { /* opened as a file */ }
  };
  if (find) {
    let open = 1;
    if (live) {
      const q = new URLSearchParams(location.search), show = q.get('show');
      press('view', q.get('view') === 'board' ? 'board' : 'list');
      press('show', all('.strip [data-show]').some(b => b.dataset.show === show) ? show : '');
      find.value = q.get('q') || '';
      const choose = (list, value) => { list.selectedIndex = Math.max(0, [...list.options].findIndex(o => o.value === value)); };
      choose(size, q.get('size'));
      choose(time, q.get('time'));
      try {
        if (q.has('cause')) choose(cause, sessionStorage.getItem('wd-cause'));
        if (q.has('error')) choose(error, sessionStorage.getItem('wd-error'));
      } catch { /* storage is off */ }
      open = parseInt(q.get('page')) || 1;
    }
    update(open);
    if (live) try {
      // "Back to cases" also returns to the same place on the page.
      if (sessionStorage.getItem('wd-back')) scrollTo(0, +sessionStorage.getItem('wd-top'));
      sessionStorage.removeItem('wd-back');
      addEventListener('pagehide', () => sessionStorage.setItem('wd-top', scrollY));
    } catch { /* storage is off */ }
    find.addEventListener('input', () => update());
    [size, ...filters].forEach(list => list.addEventListener('change', () => update()));
    // While the page scrolls, the row under the mouse is not marked. A click still works.
    let rest;
    addEventListener('scroll', () => {
      clearTimeout(rest);
      if (!('scrolls' in document.body.dataset)) document.body.dataset.scrolls = '';
      rest = setTimeout(() => { delete document.body.dataset.scrolls; }, 100);
    }, { passive: true });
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
    if (view) { press('view', view.dataset.view); return update(); }
    const show = e.target.closest('[data-show]');
    if (show) { press('show', show.dataset.show); return update(); }
    const turn = e.target.closest('[data-turn]');
    if (turn) {
      update(page + +turn.dataset.turn);
      if (turn.disabled) all('[data-turn]').find(b => b !== turn).focus({ preventScroll: true });
      return scrollTo(0, Math.min(scrollY, one('main').offsetTop));  // the new rows start under the heading
    }
    const skip = e.target.closest('[data-skip]');
    if (skip) { e.preventDefault(); return one('main', skip.parentNode).focus(); }
    if (live && e.target.closest('[data-back]')) try { sessionStorage.setItem('wd-back', '1'); } catch { /* storage is off */ }
    if (e.target.closest('[data-clear]')) { [find, ...filters].forEach(x => { x.value = ''; }); update(); return find.focus(); }
    const any = e.target.closest('[data-any]');
    if (any) {
      const filter = one('#' + any.dataset.any);
      filter.value = '';
      update();
      return (filter.offsetParent ? filter : find).focus({ preventScroll: true });
    }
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
