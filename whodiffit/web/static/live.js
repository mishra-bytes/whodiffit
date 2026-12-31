// Keeps the page of a running case up to date. It reads the saved case again every two seconds.
// It draws the same pieces as templates/macros.html. Text only ever becomes a text node.
(() => {
  const EVERY = 2000, LONGEST = 10000, address = '/api' + location.pathname;
  const get = id => document.getElementById(id);
  const make = (tag, name, ...inside) => {
    const element = document.createElement(tag);
    if (name) element.className = name;
    element.append(...inside);
    return element;
  };
  const icon = name => get('i-' + name).content.firstElementChild.cloneNode(true);
  const piece = ([kind, text]) => {
    if (kind === 'text') return text;
    if (kind === 'code') return make('code', '', text);
    if (['ok', 'bad', 'warn', 'live', 'out', 'none'].includes(kind)) return make('span', 'state state--' + kind, icon(kind), text);
    if (['works', 'fails'].includes(kind)) return make('span', 'res res--' + kind, icon(kind), text);
    return make('span', kind, text);
  };
  const words = pieces => pieces.map(piece);
  // Only what is different is replaced. So a marked text and the focus stay, also when a new row comes first.
  const fill = (parent, fresh) => {
    fresh.forEach(each => each.normalize()); // without empty texts, as in the page from the server
    const old = [...parent.children];
    const same = at => old.length && fresh.length && old.at(at).isEqualNode(fresh.at(at));
    let last;
    while (same(0)) { last = old.shift(); fresh.shift(); }
    while (same(-1)) { old.pop(); fresh.pop(); }
    if (last) last.after(...fresh); else parent.prepend(...fresh);
    old.forEach(each => each.remove());
  };

  const row = (cells, columns) => make('tr', '', ...cells.map((cell, i) => {
    const element = make(i ? 'td' : 'th', '', ...words(cell));
    if (i) element.dataset.l = columns[i]; else element.scope = 'row';
    return element;
  }));
  const heading = text => { const element = make('th', '', text); element.scope = 'col'; return element; };
  const table = name => ({ columns, rows }) => {
    fill(get(name).tHead.rows[0], columns.map(heading));
    fill(get(name).tBodies[0], rows.map(cells => row(cells, columns)));
  };
  const stages = all => fill(get('stages'), all.map(stage => {
    const element = make('li', stage.is, ...(stage.is === 'done' ? [icon('done')] : []), make('b', '', stage.name), make('span', '', stage.fact));
    if (stage.is === 'now') element.ariaCurrent = 'step';
    return element;
  }));
  const field = cell => {
    const isKey = cell.name === 'Changed' && cell.reply;
    const inside = cell.reply ? [make('b', '', icon(cell.is === 'works' ? 'tick' : 'cross'), cell.words), make('code', '', cell.reply)] : [cell.words];
    const element = make('td', cell.is + (isKey ? ' key' : ''), ...inside);
    element.dataset.l = cell.name;
    return element;
  };
  const proof = rows => {
    get('proof').hidden = !rows.length;
    fill(get('proof').tBodies[0], rows.map(each => {
      const name = make('th', '', make('span', 'strong', each.setup), make('br'), make('span', 'muted', ...words(each.change)));
      name.scope = 'row';
      return make('tr', '', name, ...each.cells.map(field));
    }));
  };
  const blocks = all => {
    get('blocks').hidden = !all.length;
    fill(get('blocks'), all.map(each =>
      make('div', '', make('h3', '', ...words(each.title)), ...each.lines.map(line => make('p', '', ...words(line))))));
  };
  const steps = all => fill(get('steps'), all.map(each => {
    const quotes = each.quotes.map(quote => make('blockquote', 'quote', make('code', '', quote.text), quote.place));
    const text = each.text ? [make('p', '', each.text)] : [];
    return make('li', '', icon(each.icon), make('div', '', make('p', '', ...words(each.title)), ...text, ...quotes), make('time', '', each.time));
  }));
  const pairs = name => all => fill(get(name), all.flatMap(each => [make('dt', '', each.name), make('dd', '', ...words(each.words))]));
  // The time stays, because app.js counts in it.
  const used = ([, ...others]) => {
    const [head, limits] = [get('used'), get('limits')];
    fill(head, [head.children[0], ...others.filter(each => each.name !== 'Agent steps').map(each =>
      make('div', '', make('dt', '', each.name), make('dd', '', make('b', '', each.used), ' ' + each.limit)))]);
    fill(limits, [limits.children[0], limits.children[1], ...others.flatMap(each =>
      [make('dt', '', each.name), make('dd', '', each.used + ' ' + each.limit)])]);
  };
  const sections = all => all.forEach(({ slug, title, count }) => {
    const tab = get('tab-' + slug);
    if (!tab) return; // the full report comes with the finished page
    tab.hidden = count === 0;
    tab.children[0].textContent = title;
    if (count !== null) tab.children[1].textContent = count;
  });

  // A part is looked at again only if it changed. So nothing is read out twice.
  const drawn = {};
  const draw = (name, data, paint) => {
    const now = JSON.stringify(data);
    if (drawn[name] !== now) paint(data);
    drawn[name] = now;
  };
  const say = id => text => { if (get(id).textContent !== text) get(id).textContent = text; };
  const clocks = value => document.querySelectorAll('[data-clock]').forEach(each => { each.dataset.clock = value; });

  const show = page => {
    const { first, is_live: isLive } = page;
    document.title = page.tab + ' · whodiffit';
    draw('status', page.status, status => fill(get('status'), [piece(status)]));
    draw('claim', isLive ? first.claim : 'This case has finished.', say('claim'));
    draw('under', isLive ? first.under : first.claim, say('under'));
    draw('stages', first.stages, stages);
    draw('proof', first.proof, proof);
    draw('blocks', isLive ? first.blocks : [], blocks);
    for (const name of ['differences', 'causes', 'tests', 'setups']) draw(name, page.tables[name], table('t-' + name));
    draw('steps', page.steps, steps);
    draw('approvals', page.approvals, pairs('approvals'));
    draw('sections', isLive ? page.sections : page.sections.slice(1), sections);
    draw('used', page.used, used);
    get('report-json').textContent = JSON.stringify(page.report, null, 2);
    clocks(page.clock);
    if (isLive) return;
    document.querySelectorAll('[data-clock]').forEach(each => { each.textContent = page.used[0].used; });
    get('hint').hidden = true;
    get('see').hidden = false;
  };

  const wait = () => setTimeout(look, EVERY);
  const look = async () => {
    let found;
    try {
      const reply = await fetch(address, { signal: AbortSignal.timeout(LONGEST) }); // an answer can also hang
      if (!reply.ok) throw new Error();
      found = await reply.json();
    } catch {
      if (get('lost')) { get('lost').hidden = false; clocks('stop'); }
      return wait();
    }
    if ('notStarted' in document.body.dataset) return found.page ? location.reload() : wait();
    get('lost').hidden = true;
    show(found.page);
    if (found.page.is_live) wait();
  };
  wait();
})();
