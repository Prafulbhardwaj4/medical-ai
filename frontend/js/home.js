
    (function () {
      'use strict';
      var $ = function (s, r) { return (r || document).querySelector(s) || document.createElement('div'); };
      var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
      var NS = 'http://www.w3.org/2000/svg';
      var reduce = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;

      function el(tag, cls, text) {
        var n = document.createElement(tag);
        if (cls) n.className = cls;
        if (text != null) n.textContent = text;
        return n;
      }
      function icon(name, cls) {
        var s = document.createElementNS(NS, 'svg');
        s.setAttribute('class', 'ic' + (cls ? ' ' + cls : ''));
        s.setAttribute('aria-hidden', 'true');
        var u = document.createElementNS(NS, 'use');
        u.setAttribute('href', '#i-' + name);
        s.appendChild(u);
        return s;
      }

      // API base: same logic as before (config.js sets MEDSCRIBE_API_BASE).
      var LP_API_BASE = window.MEDSCRIBE_API_BASE || (["localhost", "127.0.0.1"].indexOf(window.location.hostname) !== -1 ? "http://localhost:8000" : "");

      // Header, dropdowns and mobile menu now live in js/site.js

      // Tabs (roving tabindex, arrow keys)
      function initTabs(list, onChange) {
        var tabs = $$('[role="tab"]', list);
        function select(t, focus) {
          tabs.forEach(function (x) {
            var on = x === t;
            x.setAttribute('aria-selected', String(on));
            x.tabIndex = on ? 0 : -1;
            var p = document.getElementById(x.getAttribute('aria-controls'));
            if (p) onChange(p, on);
          });
          if (focus) t.focus();
        }
        list.addEventListener('click', function (e) { var t = e.target.closest('[role="tab"]'); if (t) select(t, false); });
        list.addEventListener('keydown', function (e) {
          var i = tabs.indexOf(document.activeElement); if (i < 0) return;
          var vertical = list.getAttribute('aria-orientation') === 'vertical' && window.innerWidth >= 900;
          var next = null;
          if (e.key === (vertical ? 'ArrowDown' : 'ArrowRight') || (!vertical && e.key === 'ArrowDown')) next = tabs[(i + 1) % tabs.length];
          else if (e.key === (vertical ? 'ArrowUp' : 'ArrowLeft') || (!vertical && e.key === 'ArrowUp')) next = tabs[(i - 1 + tabs.length) % tabs.length];
          else if (e.key === 'Home') next = tabs[0];
          else if (e.key === 'End') next = tabs[tabs.length - 1];
          if (next) { e.preventDefault(); select(next, true); }
        });
      }
      initTabs($('#roleTabs'), function (p, on) { p.hidden = !on; });
      var rt = document.getElementById('roleTabs');
      if (rt && window.ResizeObserver) {
        var last = 0;
        var slide = function () {
          var tabs = $$('[role="tab"]', rt), t = rt.querySelector('[aria-selected="true"]'), i = tabs.indexOf(t), ind = rt.querySelector('.rx-ind');
          ind.style.width = t.offsetWidth + 'px';
          ind.style.transform = 'translateX(' + t.offsetLeft + 'px)';
          if (i !== last) {
            rt.parentNode.setAttribute('data-dir', i > last ? 'next' : 'prev');
            rt.scrollTo({ left: t.offsetLeft - (rt.clientWidth - t.offsetWidth) / 2 });
            last = i;
          }
          rt.classList.add('on');
        };
        new MutationObserver(slide).observe(rt, { subtree: true, attributeFilter: ['aria-selected'] });
        var ro = new ResizeObserver(slide);
        ro.observe(rt);
        $$('[role="tab"]', rt).forEach(function (t) { ro.observe(t); });
      }
      initTabs($('.mock-tabs'), function (p, on) { p.classList.toggle('off', !on); if (on) p.removeAttribute('inert'); else p.setAttribute('inert', ''); });

      // Plans: hospital-type cards + plan modal, rendered from pricing-catalog.js (marketing pricing only)
      var PR = window.PRICING || { hospitalTypes: [], PRICE_NOTE: '' };
      var grid = $('#plansGrid'), tierSel = $('#f-tier');
      var pnote = $('#priceNote'); if (pnote) pnote.textContent = PR.PRICE_NOTE || '';
      if (!PR.hospitalTypes.length) grid.appendChild(el('p', 'plans-foot', 'Plans are shown here shortly. Please contact us for pricing.'));

      grid.textContent = '';
      PR.hospitalTypes.forEach(function (h) {
        var ent = h.key === 'enterprise';
        var card = el('article', 'plan reveal' + (ent ? ' plan-ent' : ''));
        var top = el('div', 'plan-top');
        var ic = el('span', 'plan-ic'); ic.appendChild(icon(h.icon || 'building')); top.appendChild(ic);
        var hd = el('div', 'plan-hd'); hd.appendChild(el('h3', '', h.label)); hd.appendChild(el('p', 'ptag', h.tagline)); top.appendChild(hd);
        card.appendChild(top);
        var fu = el('ul', 'plan-facts');
        (h.facts && h.facts.length ? h.facts : [h.size]).forEach(function (f) {
          var li = el('li'); li.appendChild(icon('check')); li.appendChild(el('span', '', f)); fu.appendChild(li);
        });
        card.appendChild(fu);
        if (h.tiers.length) {
          var pl = el('div', 'plan-names'); pl.appendChild(el('span', 'plan-names-l', h.tiers.length + ' plans'));
          h.tiers.forEach(function (t) { pl.appendChild(el('span', 'plan-pill', t.label)); });
          card.appendChild(pl);
        }
        var from = el('p', 'from');
        if (ent) { from.appendChild(el('strong', '', 'Price on demand')); }
        else {
          var low = PR.lowestYear1(h);
          from.appendChild(document.createTextNode('Plans from'));
          var st = el('strong', '', PR.priceText(low)); st.appendChild(el('small', '', ' a year')); from.appendChild(st);
        }
        card.appendChild(from);
        var cta = el('button', 'btn ' + (ent ? 'btn-ghost' : 'btn-primary') + ' btn-block', ent ? 'Tell us your needs' : 'See plans and prices');
        cta.type = 'button'; cta.setAttribute('data-type', h.key);
        card.appendChild(cta);
        grid.appendChild(card);
      });

      // Contact form select: grouped by hospital type (values are requested_tier keys)
      PR.hospitalTypes.forEach(function (h) {
        if (!h.tiers.length) return;
        var og = document.createElement('optgroup'); og.label = h.label;
        h.tiers.forEach(function (t) { var o = el('option', '', h.label + ': ' + t.label); o.value = t.key; og.appendChild(o); });
        tierSel.appendChild(og);
      });
      var entOpt = el('option', '', 'Enterprise (on demand)'); entOpt.value = 'enterprise'; tierSel.appendChild(entOpt);

      // One plan pre-select for every entry point: any [data-plan] link or button
      var pickPlan = function () {
        var s = document.getElementById('f-tier'); if (!s) return;
        try { var k = sessionStorage.getItem('sk-plan'); if (k) { s.value = k; sessionStorage.removeItem('sk-plan'); } } catch (e) {}
      };
      document.addEventListener('click', function (e) {
        var a = e.target.closest('[data-plan]'); if (!a) return;
        try { sessionStorage.setItem('sk-plan', a.getAttribute('data-plan')); } catch (err) {}
        pickPlan();
      });
      pickPlan();

      var pmBack = $('#planModal'), pmBox = $('#pmBox'), entBack = $('#entModal'), entBox = $('#entBox'), mActive = null, pmOpener = null, pmPrevOverflow = '';
      function goContact() {
        var c = $('#contact'); c.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' });
        setTimeout(function () { $('#f-hospital').focus({ preventScroll: true }); }, reduce ? 0 : 600);
      }
      function pmClose(skipFocus) {
        if (!mActive) return;
        mActive.back.hidden = true; mActive = null; document.body.style.overflow = pmPrevOverflow;
        if (!skipFocus && pmOpener) pmOpener.focus();
        pmOpener = null;
      }
      function mOpen(back, box, opener) {
        pmOpener = opener; pmPrevOverflow = document.body.style.overflow; document.body.style.overflow = 'hidden';
        mActive = { back: back, box: box }; back.hidden = false; box.scrollTop = 0; box.focus();
      }
      function pmOpen(h, opener) {
        $('#pmTitle').textContent = h.label; $('#pmSize').textContent = h.size;
        var pic = $('#pmIc'); pic.textContent = ''; pic.appendChild(icon(h.icon || 'building'));
        var g = $('#pmGrid'); g.textContent = ''; g.scrollLeft = 0; g.style.setProperty('--cols', h.tiers.length);
        $('#pmSwipe').hidden = h.tiers.length < 2;
        h.tiers.forEach(function (t) {
          var ai = /AI/.test(t.note || '');
          var c = el('article', 'pm-tier' + (ai ? ' has-ai' : ''));
          if (ai) { var bd = el('span', 'pm-ai'); bd.appendChild(icon('sparkle')); bd.appendChild(document.createTextNode('AI scribe')); c.appendChild(bd); }
          c.appendChild(el('h4', '', t.label));
          if (t.note) c.appendChild(el('p', 'pm-for', t.note));
          var pr = el('div', 'pm-pr');
          var d1 = el('div', 'pm-p1'); d1.appendChild(el('span', '', 'Year 1'));
          var b1 = el('b', '', PR.priceText(t.year1)); if (t.year1 != null) b1.appendChild(el('small', '', ' a year')); d1.appendChild(b1); pr.appendChild(d1);
          var d2 = el('div', 'pm-p2'); d2.appendChild(el('span', '', 'Year 2 onwards')); d2.appendChild(el('b', '', PR.priceText(t.year2))); pr.appendChild(d2);
          c.appendChild(pr);
          var ul = el('ul');
          t.includes.forEach(function (i) {
            var li = el('li', /^Everything in/.test(i.t) ? 'ev' : ''); li.appendChild(icon(/^Everything in/.test(i.t) ? 'layers' : 'check'));
            var sp = el('span', '', i.t); if (i.soon) sp.appendChild(el('span', 'soon-tag', 'Coming soon')); li.appendChild(sp); ul.appendChild(li);
          });
          c.appendChild(ul);
          var b = el('button', 'btn ' + (ai ? 'btn-primary' : 'btn-ghost') + ' btn-block', t.year1 == null ? 'Ask for a quote' : 'Choose this plan');
          b.type = 'button'; b.setAttribute('data-tier', t.key); c.appendChild(b); g.appendChild(c);
        });
        $('#pmNote').textContent = PR.PRICE_NOTE || '';
        mOpen(pmBack, pmBox, opener);
      }
      grid.addEventListener('click', function (e) {
        var b = e.target.closest('[data-type]'); if (!b) return;
        var h = PR.hospitalTypes.filter(function (x) { return x.key === b.getAttribute('data-type'); })[0]; if (!h) return;
        if (h.key === 'enterprise') { entReset(); mOpen(entBack, entBox, b); return; }
        pmOpen(h, b);
      });
      pmBack.addEventListener('click', function (e) {
        if (e.target === pmBack || e.target.closest('#pmClose')) { pmClose(); return; }
        var b = e.target.closest('[data-tier]'); if (!b) return;
        var key = b.getAttribute('data-tier'); pmClose(true);
        if (document.getElementById('f-tier')) { tierSel.value = key; goContact(); return; }
        try { sessionStorage.setItem('sk-plan', key); } catch (err) {}
        location.href = (document.documentElement.lang === 'hi' ? '/hi' : '') + '/about-contact#contact';
      });
      document.addEventListener('keydown', function (e) {
        if (!mActive) return;
        if (e.key === 'Escape') { e.preventDefault(); pmClose(); return; }
        if (e.key !== 'Tab') return;
        var box = mActive.box;
        var f = $$('button, a[href], input, select, textarea, [tabindex]:not([tabindex="-1"])', box).filter(function (x) { return !x.disabled && !x.closest('[hidden]'); });
        if (!f.length) return;
        var first = f[0], last = f[f.length - 1], cur = document.activeElement;
        if (e.shiftKey && (cur === first || cur === box)) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && cur === last) { e.preventDefault(); first.focus(); }
        else if (!box.contains(cur)) { e.preventDefault(); first.focus(); }
      });

      // Roadmap: interactive previews
      var rl = $('#rmList'), rs = $('#rmStage');
      if (rl && rs && typeof ROADMAP !== 'undefined') {
        var rmTimer = null, rmScene = null, rmTabs = [];
        rl.textContent = '';
        ROADMAP.forEach(function (r, i) {
          var b = el('button', 'rm-item'); b.type = 'button'; b.setAttribute('role', 'tab');
          b.setAttribute('aria-selected', i === 0 ? 'true' : 'false'); b.setAttribute('aria-controls', 'rmStage'); b.tabIndex = i === 0 ? 0 : -1;
          var fi = el('span', 'fi'); fi.appendChild(icon(r.icon || 'sparkle')); b.appendChild(fi);
          var tx = el('span'); tx.appendChild(el('b', '', r.title)); tx.appendChild(el('small', '', r.desc)); b.appendChild(tx);
          b.appendChild(el('span', 'rm-n' + (r.status === 'In progress' ? ' ip' : ''), r.status));
          rl.appendChild(b); rmTabs.push(b);
        });
        var rmStop = function () { if (rmTimer) { clearInterval(rmTimer); rmTimer = null; } };
        var rmShow = function (n, max) {
          $$('[data-s]', rmScene).forEach(function (x) { x.classList.toggle('on', +x.getAttribute('data-s') <= n); });
          $('#rmCount').textContent = max && !reduce ? 'Step ' + Math.min(n, max) + ' of ' + max : '';
        };
        var rmPlay = function () {
          rmStop(); if (!rmScene) return;
          var els = $$('[data-s]', rmScene);
          if (!els.length) { $('#rmCount').textContent = ''; return; }
          var max = Math.max.apply(null, els.map(function (x) { return +x.getAttribute('data-s'); }));
          if (reduce) { rs.classList.remove('anim'); rmShow(max, max); return; }
          rs.classList.add('anim'); var n = 0; rmShow(0, max);
          var step = function () { n++; rmShow(n, max); if (n >= max) rmStop(); };
          step(); rmTimer = setInterval(step, 1500);
        };
        var rmSelect = function (i, focus) {
          var r = ROADMAP[i]; if (!r) return;
          rmTabs.forEach(function (t, k) { t.setAttribute('aria-selected', String(k === i)); t.tabIndex = k === i ? 0 : -1; });
          if (focus) rmTabs[i].focus();
          $('#rmTitle').textContent = r.title; $('#rmDesc').textContent = r.desc;
          var st = $('#rmStatus'); st.textContent = r.status; st.className = 'rm-n' + (r.status === 'In progress' ? ' ip' : '');
          rmScene = null;
          $$('.rm-scene', rs).forEach(function (s) { var on = s.getAttribute('data-demo') === r.id; s.hidden = !on; if (on) rmScene = s; });
          rmPlay();
        };
        rl.addEventListener('click', function (e) { var t = e.target.closest('[role="tab"]'); if (t) rmSelect(rmTabs.indexOf(t)); });
        rl.addEventListener('keydown', function (e) {
          var shown = rmTabs.filter(function (t) { return !t.hidden; });   // the role filter may hide some
          var i = shown.indexOf(document.activeElement); if (i < 0) return; var n = null;
          if (e.key === 'ArrowDown' || e.key === 'ArrowRight') n = (i + 1) % shown.length;
          else if (e.key === 'ArrowUp' || e.key === 'ArrowLeft') n = (i - 1 + shown.length) % shown.length;
          else if (e.key === 'Home') n = 0; else if (e.key === 'End') n = shown.length - 1;
          if (n !== null) { e.preventDefault(); rmSelect(rmTabs.indexOf(shown[n]), true); }
        });
        $('#rmReplay').addEventListener('click', rmPlay);
        rmSelect(0);
        if ('IntersectionObserver' in window && !reduce) {
          rmStop(); $$('[data-s]', rmScene).forEach(function (x) { x.classList.remove('on'); });
          var rmSeen = false;
          var rmIo = new IntersectionObserver(function (es) { es.forEach(function (en) { if (en.isIntersecting && !rmSeen) { rmSeen = true; rmPlay(); rmIo.disconnect(); } }); }, { threshold: 0.35 });
          rmIo.observe(rs);
        }
      }

      // Optional contact links
      var cl = $('#contactLinks');
      if (typeof CONTACT !== 'undefined') {
        if (CONTACT.email) { var a = el('a', '', CONTACT.email); a.href = 'mailto:' + CONTACT.email; a.prepend(icon('mail')); cl.appendChild(a); }
        if (CONTACT.phone) { var p = el('a', '', CONTACT.phone); p.href = 'tel:' + CONTACT.phone.replace(/[^\d+]/g, ''); p.prepend(icon('call')); cl.appendChild(p); }
      }

      // Inquiry form (same endpoint and validation as before)
      var form = $('#inqForm'), err = $('#inqErr'), btn = $('#inqBtn');
      $('#f-phone').addEventListener('input', function (e) { e.target.value = e.target.value.replace(/\D/g, '').slice(0, 10); });
      function val(id) { return $('#' + id).value.trim(); }
      function checkContact(ids, errEl, scope) {
        $$('input', scope).forEach(function (i) { i.removeAttribute('aria-invalid'); });
        var req = [ids.org, ids.name, ids.phone, ids.email, ids.state, ids.city, ids.lang];
        var bad = req.filter(function (id) { return !val(id); });
        if (bad.length) { bad.forEach(function (id) { $('#' + id).setAttribute('aria-invalid', 'true'); }); errEl.textContent = 'Please fill in all required fields.'; $('#' + bad[0]).focus(); return false; }
        if (val(ids.phone).length !== 10) { $('#' + ids.phone).setAttribute('aria-invalid', 'true'); errEl.textContent = 'Phone number must be exactly 10 digits.'; $('#' + ids.phone).focus(); return false; }
        if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(val(ids.email))) { $('#' + ids.email).setAttribute('aria-invalid', 'true'); errEl.textContent = 'Please enter a valid email address.'; $('#' + ids.email).focus(); return false; }
        return true;
      }
      function sendInquiry(payload) {
        return fetch(LP_API_BASE + '/plan-inquiries', {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload)
        }).then(function (res) {
          if (res.ok) return;
          return res.json().catch(function () { return {}; }).then(function (d) {
            if (typeof d.detail === 'string') throw new Error(d.detail);
            throw new Error(res.status === 429 ? 'Too many requests from this device. Please try again in a while.' : 'Something went wrong. Please try again.');
          });
        });
      }
      form.addEventListener('submit', function (e) {
        e.preventDefault();
        if (!checkContact({ org: 'f-hospital', name: 'f-name', phone: 'f-phone', email: 'f-email', state: 'f-state', city: 'f-city', lang: 'f-lang' }, err, form)) return;
        var tier = $('#f-tier').value;
        var note = tier ? '[Demo request] ' : '[Demo request. Plan not decided] ';
        var msg = (note + val('f-msg')).trim().slice(0, 1000);
        btn.disabled = true; btn.textContent = 'Sending…'; err.textContent = '';
        sendInquiry({
          requested_tier: tier || 'clinic_basic', billing_period: 'yearly',
          hospital_name: val('f-hospital'), contact_name: val('f-name'), contact_phone: '+91' + val('f-phone'),
          contact_email: val('f-email'), state: val('f-state'), city: val('f-city'),
          preferred_language: val('f-lang'), message: msg
        }).then(function () { $('#inqBody').hidden = true; var ok = $('#inqOk'); ok.hidden = false; ok.focus(); })
          .catch(function (x) { err.textContent = x.message || 'Something went wrong. Please try again.'; })
          .then(function () { btn.disabled = false; btn.textContent = "Send. We'll reach out"; });
      });

      // Enterprise modal: same endpoint, validation, error display and success state as the form above
      var entForm = $('#entForm'), entErr = $('#entErr'), entBtn = $('#entBtn'), entBody = $('#entBody'), entOk = $('#entOk');
      $('#e-phone').addEventListener('input', function (e) { e.target.value = e.target.value.replace(/\D/g, '').slice(0, 10); });
      ['e-branches', 'e-doctors'].forEach(function (id) { $('#' + id).addEventListener('input', function (e) { e.target.value = e.target.value.replace(/\D/g, '').slice(0, 5); }); });
      function entReset() {
        if (!entOk.hidden) entForm.reset();
        entBody.hidden = false; entOk.hidden = true; entErr.textContent = '';
        $$('input', entForm).forEach(function (i) { i.removeAttribute('aria-invalid'); });
      }
      entBack.addEventListener('click', function (e) {
        if (e.target === entBack || e.target.closest('[data-ent-close]')) pmClose();
      });
      entForm.addEventListener('submit', function (e) {
        e.preventDefault();
        if (!checkContact({ org: 'e-org', name: 'e-name', phone: 'e-phone', email: 'e-email', state: 'e-state', city: 'e-city', lang: 'e-lang' }, entErr, entForm)) return;
        var head = '[Enterprise requirements] Branches: ' + (val('e-branches') || 'not given') + '. Doctors: ' + (val('e-doctors') || 'not given') + '. Requirements: ';
        var msg = (head + val('e-req')).trim().slice(0, 1000);
        entBtn.disabled = true; entBtn.textContent = 'Sending…'; entErr.textContent = '';
        sendInquiry({
          requested_tier: 'enterprise', billing_period: 'yearly',
          hospital_name: val('e-org'), contact_name: val('e-name'), contact_phone: '+91' + val('e-phone'),
          contact_email: val('e-email'), state: val('e-state'), city: val('e-city'),
          preferred_language: val('e-lang'), message: msg
        }).then(function () { entBody.hidden = true; entOk.hidden = false; entOk.focus(); })
          .catch(function (x) { entErr.textContent = x.message || 'Something went wrong. Please try again.'; })
          .then(function () { entBtn.disabled = false; entBtn.textContent = 'Send. We\'ll reach out'; });
      });

      // Year, reveal, lazy animations
      $('#yr').textContent = new Date().getFullYear();
      var revs = $$('.reveal');
      if ('IntersectionObserver' in window && !reduce) {
        var io = new IntersectionObserver(function (es) {
          es.forEach(function (en) { if (en.isIntersecting) { en.target.classList.add('in'); io.unobserve(en.target); } });
        }, { threshold: 0.12, rootMargin: '0px 0px -40px 0px' });
        revs.forEach(function (r) { io.observe(r); });
        var lv = new IntersectionObserver(function (es) {
          es.forEach(function (en) { en.target.classList.toggle('live', en.isIntersecting); });
        }, { threshold: 0.2 });
        var am = $('#aiMock'); if (am) lv.observe(am);
        var mk = $('.mock'); if (mk) lv.observe(mk);
      } else { revs.forEach(function (r) { r.classList.add('in'); }); }
    })();
  