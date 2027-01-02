/* Pharmacy list, search and pharmacy page. Used by the public site and the patient portal.
   All data is written with textContent, never as HTML. */
(function () {
  'use strict';
  var T = {
    en: { state: 'Select state', city: 'Select city', pick: 'Select a state and city.', pharm: 'Search pharmacy', med: 'Search medicine', go: 'Search',
      sort: 'Sort by price', low: 'Price: low to high', high: 'Price: high to low', none: 'Nothing found.', more: 'Show more', loading: 'Loading…', error: 'Something went wrong. Please try again.',
      slow: 'Too many requests. Please wait a few minutes.', gone: 'Pharmacy not found.', back: 'All pharmacies', all: 'All types', pack: 'per pack of', yes: 'Available', no: 'Not available',
      stale: 'Prices last updated on', unknown: 'Stock not shown', details: 'Details', call: 'Call', close: 'Close', view: 'View image',
      licence_no: 'Drug licence number', licence_holder: 'Licence holder', pharmacist_name: 'Registered pharmacist', pharmacist_reg_no: 'Pharmacist registration number',
      owner_name: 'Owner', username: 'Username', mobile: 'Mobile', email: 'Email', address: 'Address', front: 'Pharmacy front', pharmacist: 'Pharmacist', owner: 'Owner' },
    hi: { state: 'राज्य चुनें', city: 'शहर चुनें', pick: 'राज्य और शहर चुनें।', pharm: 'Pharmacy खोजें', med: 'दवा खोजें', go: 'खोजें',
      sort: 'दाम से क्रम', low: 'दाम: कम से ज़्यादा', high: 'दाम: ज़्यादा से कम', none: 'कुछ नहीं मिला।', more: 'और देखें', loading: 'लोड हो रहा है…', error: 'कुछ गड़बड़ हुई। दोबारा कोशिश करें।',
      slow: 'बहुत ज़्यादा requests। कुछ मिनट रुकें।', gone: 'Pharmacy नहीं मिली।', back: 'सभी pharmacy', all: 'सभी प्रकार', pack: 'प्रति pack, मात्रा', yes: 'उपलब्ध', no: 'उपलब्ध नहीं',
      stale: 'दाम आखिरी बार बदले गए', unknown: 'Stock नहीं दिखाया गया', details: 'विवरण', call: 'Call करें', close: 'बंद करें', view: 'फ़ोटो देखें',
      licence_no: 'Drug licence नंबर', licence_holder: 'Licence धारक', pharmacist_name: 'Registered pharmacist', pharmacist_reg_no: 'Pharmacist registration नंबर',
      owner_name: 'मालिक', username: 'Username', mobile: 'Mobile', email: 'Email', address: 'पता', front: 'Pharmacy का सामने का हिस्सा', pharmacist: 'Pharmacist', owner: 'मालिक' }
  };

  function el(tag, props, kids) {
    var n = document.createElement(tag);
    Object.keys(props || {}).forEach(function (k) { if (props[k] != null) n[k] = props[k]; });
    (kids || []).forEach(function (c) { if (c) n.append(c); });
    return n;
  }
  function memo(key, value) {
    try {
      if (value === undefined) return sessionStorage.getItem('sk_ph_' + key) || '';
      sessionStorage.setItem('sk_ph_' + key, value);
    } catch (e) { return ''; }
  }

  /* opts: lang, state, city, username, q, href(username), onRoute(username, q) */
  function mount(root, opts) {
    opts = opts || {};
    var lang = opts.lang || (document.documentElement.lang.indexOf('hi') === 0 ? 'hi' : 'en');
    var t = T[lang], origin = window.MEDSCRIBE_API_BASE || '', turn = 0;

    function get(path, params) {
      var q = new URLSearchParams();
      Object.keys(params || {}).forEach(function (k) { if (params[k]) q.set(k, params[k]); });
      return fetch(origin + '/public/pharmacies' + path + (String(q) ? '?' + q : '')).then(function (r) {
        if (!r.ok) throw r.status;
        return r.json();
      });
    }
    function note(text) { return el('p', { className: 'ph-note', textContent: text }); }
    function problem(status) { return note(status === 429 ? t.slow : status === 404 ? t.gone : t.error); }
    function button(text, run, cls) { return el('button', { type: 'button', className: cls || 'btn btn-ghost', textContent: text, onclick: run }); }
    function select(label, values, current) {
      var s = el('select', { ariaLabel: label }, [el('option', { value: '', textContent: label })]);
      values.forEach(function (v) { s.append(el('option', { value: v, textContent: v })); });
      var want = (current || '').trim().toLowerCase();
      var match = values.filter(function (v) { return v.toLowerCase() === want; })[0];
      s.value = match || (values.length === 1 ? values[0] : '');
      return s;
    }
    function search(label, run, value) {
      var input = el('input', { type: 'search', placeholder: label, ariaLabel: label, maxLength: 60, value: value || '' });
      input.onkeydown = function (e) { if (e.key === 'Enter') run(); };
      return { input: input, box: el('div', { className: 'ph-search' }, [input, button(t.go, run, 'btn btn-primary')]) };
    }
    /* A saved default (patient portal) beats what was picked earlier in this browser tab */
    if (opts.state) { memo('state', opts.state); memo('city', opts.city || ''); }

    function go(username, q) {
      if (opts.onRoute) opts.onRoute(username, q);
      if (username) shop(username, q); else list();
    }
    function link(username, q, cls, kids) {
      var a = el('a', { className: cls, href: opts.href ? opts.href(username) : '#' }, kids);
      a.onclick = function (e) {
        if (e.ctrlKey || e.metaKey || e.shiftKey) return;
        e.preventDefault();
        go(username, q);
      };
      return a;
    }
    /* Paged results: fetch(page) -> {items,total}; draw(item) -> node */
    function pager(box, fetchPage, draw) {
      var mine = ++box.seq || (box.seq = 1), page = 0, shown = 0;
      var grid = el('div', { className: 'ph-grid' }), foot = el('div');
      box.replaceChildren(grid, foot);
      (function next() {
        foot.replaceChildren(note(t.loading));
        fetchPage(++page).then(function (d) {
          if (mine !== box.seq) return;
          d.items.forEach(function (x) { grid.append(draw(x)); });
          shown += d.items.length;
          foot.replaceChildren(!shown ? note(t.none) : shown < d.total && d.items.length ? button(t.more, next) : '');
        }).catch(function (s) { if (mine === box.seq) foot.replaceChildren(problem(s)); });
      })();
    }

    function card(p) {
      return link(p.username, '', 'card ph-card', [
        p.photo_url && el('img', { src: origin + p.photo_url, alt: '', loading: 'lazy' }),
        el('strong', { textContent: p.name }),
        el('span', { textContent: [p.locality, p.city].filter(Boolean).join(', ') })]);
    }

    function list() {
      var mine = ++turn, results = el('div'), stateBox = el('span'), cityBox = el('span');
      var state = memo('state') || opts.state || '', city = memo('city') || opts.city || '', term = '';
      var sort = el('select', { hidden: true, ariaLabel: t.sort }, [el('option', { value: 'price_asc', textContent: t.low }), el('option', { value: 'price_desc', textContent: t.high })]);
      var pharm = search(t.pharm, byName), med = search(t.med, byMedicine);
      root.replaceChildren(el('div', { className: 'ph-bar' }, [stateBox, cityBox]), el('div', { className: 'ph-bar' }, [pharm.box, med.box, sort]), results);
      sort.onchange = byMedicine;

      function browse() {
        sort.hidden = true;
        if (!state || !city) { results.seq = (results.seq || 0) + 1; results.replaceChildren(note(t.pick)); return; }
        pager(results, function (page) {
          return get('', { state: state, city: city, page: page, seed: memo('seed') }).then(function (d) { memo('seed', d.seed); return d; });
        }, card);
      }
      function byName() {
        var q = pharm.input.value.trim();
        sort.hidden = true;
        if (q.length < 2) return browse();
        pager(results, function (page) { return get('/search/pharmacies', { q: q, state: state, city: city, page: page, seed: memo('seed') }); }, card);
      }
      function byMedicine() {
        term = med.input.value.trim();
        if (term.length < 2) return browse();
        if (!state || !city) { results.seq = (results.seq || 0) + 1; results.replaceChildren(note(t.pick)); return; }
        sort.hidden = false;
        pager(results, function (page) { return get('/search/medicines', { q: term, state: state, city: city, sort: sort.value, page: page }); }, function (m) {
          return link(m.username, m.term, 'card ph-card', [el('strong', { textContent: m.medicine_name }), el('span', { textContent: m.pharmacy_name }),
            el('b', { textContent: '₹' + m.price.toFixed(2) + ' ' + t.pack + ' ' + m.pack_size })]);
        });
      }
      /* A new city keeps the medicine search the visitor already typed */
      function refresh() { return med.input.value.trim().length < 2 ? browse() : byMedicine(); }
      function cities() {
        var fill = function (values) {
          if (mine !== turn) return;
          var s = select(t.city, values, city);
          city = s.value;
          s.onchange = function () { city = s.value; memo('city', city); refresh(); };
          cityBox.replaceChildren(s);
          refresh();
        };
        if (!state) return fill([]);
        get('/cities', { state: state }).then(fill).catch(function (e) { results.replaceChildren(problem(e)); });
      }
      get('/states').then(function (values) {
        if (mine !== turn) return;
        var s = select(t.state, values, state);
        if (s.value.toLowerCase() !== state.toLowerCase()) city = ''; // that city belonged to another state
        state = s.value;
        s.onchange = function () { state = s.value; city = ''; memo('state', state); memo('city', ''); cities(); };
        stateBox.replaceChildren(s);
        cities();
      }).catch(function (e) { results.replaceChildren(problem(e)); });
    }

    function detailsDialog(d) {
      var dialog = el('dialog', { className: 'ph-dialog' }), big = el('img', { className: 'ph-big', hidden: true, alt: '' });
      var rows = el('dl');
      ['licence_no', 'licence_holder', 'pharmacist_name', 'pharmacist_reg_no', 'owner_name', 'username', 'mobile', 'email', 'address'].forEach(function (k) {
        var v = k === 'address' ? [d.address, d.city, d.state].filter(Boolean).join(', ') : d[k];
        rows.append(el('dt', { textContent: t[k] }), el('dd', { textContent: v || '-' }));
      });
      var photos = el('div', { className: 'ph-photos' });
      Object.keys(d.photos).forEach(function (k) {
        photos.append(el('figure', null, [el('img', { src: origin + d.photos[k].thumb, alt: t[k], loading: 'lazy' }),
          button(t.view, function () { big.src = origin + d.photos[k].medium; big.alt = t[k]; big.hidden = false; })]));
      });
      dialog.append(button(t.close, function () { dialog.close(); }), el('h3', { textContent: d.name }), rows, photos, big);
      return dialog;
    }

    function shop(username, q) {
      var mine = ++turn, path = '/' + encodeURIComponent(username);
      root.replaceChildren(note(t.loading));
      Promise.all([get(path), get(path + '/details')]).then(function (res) {
        if (mine !== turn) return;
        var p = res[0], d = res[1], dialog = detailsDialog(d), results = el('div');
        var find = search(t.med, load, q), type = select(t.all, p.types, '');
        type.onchange = load;
        function load() {
          pager(results, function (page) { return get(path, { q: find.input.value.trim(), type: type.value, page: page }); }, function (m) {
            var status = m.available == null ? ['ph-unknown', t.unknown] : m.available ? ['ph-yes', t.yes] : ['ph-no', t.no];
            return el('div', { className: 'card ph-card' }, [el('strong', { textContent: m.name }),
              el('span', { textContent: [m.generic_name, m.type].filter(Boolean).join(' · ') }),
              el('b', { textContent: '₹' + m.price.toFixed(2) + ' ' + t.pack + ' ' + m.pack_size }),
              el('span', { className: status[0], textContent: status[1] })]);
          });
        }
        var address = [d.address, d.city, d.state].filter(Boolean).join(', ');
        root.replaceChildren(
          link('', '', 'ph-back', ['← ' + t.back]),
          el('h2', { textContent: p.name }),
          el('p', null, [el('a', { href: 'https://www.google.com/maps/search/?api=1&query=' + encodeURIComponent(p.name + ', ' + address), target: '_blank', rel: 'noopener', textContent: address })]),
          el('div', { className: 'ph-bar' }, [el('a', { className: 'btn btn-primary', href: 'tel:' + d.mobile.replace(/[^\d+]/g, ''), textContent: t.call }),
            button(t.details, function () { dialog.showModal(); })]),
          p.stale ? el('p', { className: 'ph-stale', textContent: t.stale + ' ' + (p.prices_as_of || '-') }) : '',
          el('div', { className: 'ph-bar' }, [find.box, type]), results, dialog);
        load();
      }).catch(function (s) {
        if (mine === turn) root.replaceChildren(link('', '', 'ph-back', ['← ' + t.back]), problem(s));
      });
    }

    if (opts.username) shop(opts.username, opts.q); else list();
  }

  window.PharmacyFinder = { mount: mount };

  var root = document.querySelector('#pharmacyFinder[data-public]');
  if (!root) return;
  var local = /^(localhost|127\.0\.0\.1)$/.test(location.hostname);
  var base = (document.documentElement.lang.indexOf('hi') === 0 ? '/hi' : '') + '/pharmacy-list';
  var page = local ? location.pathname : base;
  function current() {
    var m = location.pathname.match(/\/pharmacy-list\/([a-z0-9-]{4,30})\/?$/i);
    return m ? m[1] : new URLSearchParams(location.search).get('u');
  }
  function href(u) { return !u ? page : local ? page + '?u=' + u : base + '/' + u; }
  function langLinks(u) {
    document.querySelectorAll('[data-lang]').forEach(function (a) {
      a.setAttribute('href', (a.getAttribute('data-lang') === 'hi' ? '/hi' : '') + '/pharmacy-list' + (u ? '/' + u : ''));
    });
    var canonical = document.querySelector('link[rel="canonical"]');
    if (canonical && u) canonical.remove();
  }
  function start() {
    var u = current();
    langLinks(u);
    mount(root, { username: u, q: (history.state || {}).q, href: href,
      onRoute: function (next, q) { history.pushState({ q: q }, '', href(next)); langLinks(next); } });
  }
  window.addEventListener('popstate', start);
  start();
})();