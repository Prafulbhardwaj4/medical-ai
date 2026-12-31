/* ScribeKare public-page helpers. Loaded in <head>.
   Theme (no flash), clean in-page links, section hand-off, header, dropdowns, mobile menu. */
(function () {
  "use strict";
  var KEY = "sk_theme", GO = "sk_go";
  var root = document.documentElement;
  var mq = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  function $(s, r) { return (r || document).querySelector(s); }
  function $$(s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); }

  // ---- theme: runs immediately, before first paint
  function stored() { try { var v = localStorage.getItem(KEY); return v === "light" || v === "dark" ? v : null; } catch (e) { return null; } }
  function current() { return stored() || (mq && mq.matches ? "dark" : "light"); }
  function paint() {
    var on = root.getAttribute("data-theme") === "dark";
    $$("[data-theme-toggle]").forEach(function (b) { b.setAttribute(b.getAttribute("role") === "switch" ? "aria-checked" : "aria-pressed", String(on)); });
  }
  function apply(t) { root.setAttribute("data-theme", t); paint(); }
  var fadeTimer;
  function swap(t) {
    if (reduce) { apply(t); return; }
    if (document.startViewTransition) {
      root.classList.add("sk-vt");
      var done = function () { root.classList.remove("sk-vt"); };
      document.startViewTransition(function () { apply(t); }).finished.then(done, done);
      return;
    }
    root.classList.add("sk-fade");
    void root.offsetWidth;
    apply(t);
    clearTimeout(fadeTimer);
    fadeTimer = setTimeout(function () { root.classList.remove("sk-fade"); }, 350);
  }
  apply(current());
  if (mq && mq.addEventListener) mq.addEventListener("change", function () { if (!stored()) apply(current()); });
  document.addEventListener("click", function (e) {
    if (!(e.target.closest && e.target.closest("[data-theme-toggle]"))) return;
    var next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
    try { localStorage.setItem(KEY, next); } catch (err) { /* blocked storage: lasts for this page */ }
    swap(next);
  });

  // ---- clean in-page links
  function cleanUrl() {
    if (location.hash && window.history && history.replaceState) history.replaceState(null, "", location.pathname + location.search);
  }
  function goTo(target) {
    target.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "start" });
    if (!target.hasAttribute("tabindex")) target.setAttribute("tabindex", "-1");
    try { target.focus({ preventScroll: true }); } catch (e) { /* older browsers */ }
    cleanUrl();
  }
  document.addEventListener("click", function (e) {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    var a = e.target.closest && e.target.closest('a[href^="#"]');
    if (!a) return;
    var id;
    try { id = decodeURIComponent(a.getAttribute("href").slice(1)); } catch (err) { return; }
    var target = id && document.getElementById(id);
    if (!target) return;
    e.preventDefault();
    goTo(target);
  });

  // ---- hand-off from other pages
  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("a[data-go]");
    if (a) try { sessionStorage.setItem(GO, a.getAttribute("data-go")); } catch (err) { /* ignore */ }
  });
  function arrive() {
    var id = null;
    try { id = sessionStorage.getItem(GO); sessionStorage.removeItem(GO); } catch (e) { id = null; }
    if (!id && location.hash) { try { id = decodeURIComponent(location.hash.slice(1)); } catch (e) { id = null; } }
    cleanUrl();
    var target = id && document.getElementById(id);
    if (target) setTimeout(function () { goTo(target); }, 80);
  }

  // ---- dropdowns: click, hover and keyboard
  function dropdown(dd) {
    var btn = $("button", dd), pop = $(".sk-pop", dd), timer, byHover = false;
    function set(open) { pop.hidden = !open; if (open) pop.style.transformOrigin = (btn.offsetWidth / 2 - pop.offsetLeft) + "px top"; btn.setAttribute("aria-expanded", String(open)); if (!open) byHover = false; }
    btn.addEventListener("click", function () {
      if (byHover) { byHover = false; return; }   // already opened by the mouse: keep it open
      set(pop.hidden);
    });
    dd.addEventListener("pointerenter", function (e) { if (e.pointerType !== "mouse") return; clearTimeout(timer); if (pop.hidden) { set(true); byHover = true; } });
    dd.addEventListener("pointerleave", function (e) { if (e.pointerType === "mouse") timer = setTimeout(function () { set(false); }, 180); });
    dd.addEventListener("focusout", function (e) { if (e.relatedTarget && !dd.contains(e.relatedTarget)) set(false); });
    dd.addEventListener("keydown", function (e) {
      var items = $$("a", pop), i = items.indexOf(document.activeElement);
      if (e.key === "Escape" && !pop.hidden) { set(false); btn.focus(); }
      else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault(); set(true);
        var step = e.key === "ArrowDown" ? 1 : -1;
        items[i < 0 ? (step > 0 ? 0 : items.length - 1) : (i + step + items.length) % items.length].focus();
      }
    });
    document.addEventListener("click", function (e) { if (!dd.contains(e.target)) set(false); });
  }

  // ---- slide-in mobile menu
  function mobileMenu() {
    var btn = $("#menuBtn"), menu = $("#mnav");
    if (!btn || !menu) return;
    function set(open) {
      if (open) {
        menu.hidden = false;
        void menu.offsetWidth;            // lets the slide-in run
        menu.classList.add("open");
        $(".sk-x", menu).focus();
      } else {
        menu.classList.remove("open");
        menu.hidden = true;
      }
      btn.setAttribute("aria-expanded", String(open));
      root.classList.toggle("sk-lock", open);
    }
    btn.addEventListener("click", function () { set(true); });
    menu.addEventListener("click", function (e) {
      if (e.target.closest("[data-close]")) { set(false); btn.focus(); }
      else if (e.target.closest("a")) set(false);
    });
    menu.addEventListener("keydown", function (e) {
      if (e.key === "Escape") { set(false); btn.focus(); return; }
      if (e.key !== "Tab") return;
      var f = $$("a,button", $(".sk-panel", menu)), first = f[0], last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    });
    window.addEventListener("resize", function () { if (window.innerWidth >= 1240 && !menu.hidden) set(false); });
  }

  // ---- home: the hero preview moves through its tabs; the scribe sample plays on click
  function homeScene() {
    var mock = $(".hero .mock"), pause = $("#mockPause");
    if (!mock || !pause) return;
    var tabs = $$('.mock-tabs [role="tab"]', mock), bar = $(".sk-prog i", mock);
    var stopped = false, hover = false, seen = false, last = 0, done = 0, shown = 0;
    function reset(p) {
      $$("[data-before]", p).forEach(function (x) { x.hidden = false; });
      $$("[data-after]", p).forEach(function (x) { x.hidden = true; });
      $$("[data-demo]", p).forEach(function (x) { x.disabled = false; });
    }
    mock.addEventListener("click", function (e) {
      var b = e.target.closest("[data-demo]");
      if (b) {
        var p = b.closest(".app-panel");
        $$("[data-before]", p).forEach(function (x) { x.hidden = true; });
        $$("[data-after]", p).forEach(function (x) { x.hidden = false; });
        b.disabled = true;
      }
      if (!e.isTrusted) return;
      last = Date.now(); done = 0;
      if (e.target.closest("#mockPause")) { stopped = !stopped; pause.setAttribute("aria-pressed", String(stopped)); last = 0; }
    });
    ["keydown", "pointerdown"].forEach(function (t) { mock.addEventListener(t, function () { last = Date.now(); done = 0; }); });
    mock.addEventListener("pointerenter", function (e) { if (e.pointerType === "mouse") hover = true; });
    mock.addEventListener("pointerleave", function () { hover = false; });
    if (reduce || !window.IntersectionObserver) { $(".sk-auto", mock).hidden = true; }
    else new IntersectionObserver(function (es) { seen = es[0].isIntersecting; }, { threshold: 0.3 }).observe(mock);
    setInterval(function () {
      var i = tabs.findIndex(function (t) { return t.getAttribute("aria-selected") === "true"; });
      if (i !== shown) { shown = i; done = 0; reset(document.getElementById(tabs[i].getAttribute("aria-controls"))); }
      if (!reduce && seen && !stopped && !hover && !document.hidden && Date.now() - last > 5000) {
        done += 100;
        if (done >= 6000) { done = 0; tabs[(i + 1) % tabs.length].click(); }
      }
      bar.style.width = done / 60 + "%";
    }, 100);
  }

  // ---- solution pages: journey tabs, Year 1 / Year 2, plan finder
  function tabs(box) {
    var list = $$('[role="tab"]', box);
    function select(t) {
      list.forEach(function (x) {
        var on = x === t;
        x.setAttribute("aria-selected", String(on)); x.tabIndex = on ? 0 : -1;
        document.getElementById(x.getAttribute("aria-controls")).hidden = !on;
      });
    }
    select(list[0]);
    box.addEventListener("click", function (e) { var t = e.target.closest('[role="tab"]'); if (t) select(t); });
    box.addEventListener("keydown", function (e) {
      var i = list.indexOf(document.activeElement), n = list.length, next;
      if (i < 0) return;
      if (e.key === "ArrowRight" || e.key === "ArrowDown") next = list[(i + 1) % n];
      else if (e.key === "ArrowLeft" || e.key === "ArrowUp") next = list[(i - 1 + n) % n];
      else if (e.key === "Home") next = list[0];
      else if (e.key === "End") next = list[n - 1];
      if (next) { e.preventDefault(); select(next); next.focus(); }
    });
  }
  function yearToggle() {
    var buttons = $$("[data-year]");
    buttons.forEach(function (b) {
      b.addEventListener("click", function () {
        buttons.forEach(function (x) { x.setAttribute("aria-pressed", String(x === b)); });
        root.classList.toggle("sk-year2", b.getAttribute("data-year") === "2");
      });
    });
  }
  function planFinder() {
    var box = $("[data-finder]"), PR = window.PRICING;
    if (!box || !PR) return;
    var form = $("form", box);
    box.addEventListener("click", function (ev) {
      var s = ev.target.closest("[data-step]");
      if (!s) return;
      var f = s.parentNode.querySelector("input");
      f.value = Math.min(+f.max, Math.max(+f.min, (Number(f.value) || 0) + Number(s.getAttribute("data-step"))));
      update();
    });
    function update() {
      var doctors = Math.max(1, Number(form.doctors.value) || 1), beds = Math.max(0, Number(form.beds.value) || 0);
      var type = PR.hospitalTypes.filter(function (h) {
        return h.maxDoctors && doctors <= h.maxDoctors && (h.maxBeds === undefined || beds <= h.maxBeds);
      })[0];
      var key = type ? type.key + ":" + form.ai.value : "enterprise";
      $$("[data-r]", box).forEach(function (r) { r.hidden = r.getAttribute("data-r") !== key; });
      var kind = type ? type.key : "enterprise";
      $$("[data-who]", box).forEach(function (w) { w.hidden = w.getAttribute("data-who") !== kind; });
      $$("[data-pick]", box).forEach(function (c) { c.setAttribute("aria-pressed", String(c.getAttribute("data-pick") === kind)); });
    }
    $$("[data-pick]", box).forEach(function (c) {
      c.addEventListener("click", function () {
        form.doctors.value = c.getAttribute("data-d"); form.beds.value = c.getAttribute("data-b"); update();
      });
    });
    form.addEventListener("input", update);
    form.addEventListener("submit", function (e) { e.preventDefault(); });
    update();
  }

  // ---- FAQ page: filter the questions as you type (works in Hindi too)
  function faqSearch() {
    var box = $("[data-faq]");
    if (!box) return;
    var input = $("input", box), clear = $(".sk-clear", box), none = $(".sk-none span", box), items = $$(".faq details");
    function fold(x) { return x.normalize("NFC").toLowerCase(); }
    function run() {
      var q = fold(input.value.trim()), found = 0;
      items.forEach(function (d) {
        var s = d.querySelector("summary"), t = s.textContent.normalize("NFC");
        var at = q ? fold(t).indexOf(q) : -1, on = fold(d.textContent).indexOf(q) > -1;
        var line = document.createElement("span");
        d.hidden = !on;
        if (on) found++;
        if (at > -1) {
          var end = at + q.length;
          // keep Hindi vowel signs with their letter
          while (/[\u0900-\u0903\u093A-\u094F\u0951-\u0957\u0962\u0963]/.test(t.charAt(end))) end++;
          var m = document.createElement("mark");
          m.textContent = t.slice(at, end);
          line.append(t.slice(0, at), m, t.slice(end));
        } else line.textContent = t;
        // one child only: summary is a flex row, so loose text nodes would be spread apart
        s.textContent = "";
        s.append(line);
      });
      none.hidden = found > 0;
      clear.hidden = !input.value;
    }
    input.addEventListener("input", run);
    clear.addEventListener("click", function () { input.value = ""; run(); input.focus(); });
  }

  // ---- What's coming: filter by role; on narrow screens bring the opened demo into view
  function roadmapFilter() {
    var box = $("[data-filter]"), list = $("#rmList"), stage = $("#rmStage");
    if (box && !list) {
      box.addEventListener("click", function (e) {
        var b = e.target.closest("button");
        if (!b) return;
        var show = b.getAttribute("data-items").split(" ");
        $$("button", box).forEach(function (x) { x.setAttribute("aria-pressed", String(x === b)); });
        $$(".rv-item").forEach(function (n) {
          n.hidden = show.indexOf(n.getAttribute("data-i")) < 0;
          n.classList.add("in");
        });
        $$(".rv-phase").forEach(function (p) { p.hidden = !$(".rv-item:not([hidden])", p); });
      });
      return;
    }
    if (!box || !list || !stage) return;
    var buttons = $$("button", box);
    box.addEventListener("click", function (e) {
      var b = e.target.closest("button");
      if (!b) return;
      var show = b.getAttribute("data-items").split(" ");
      var items = $$(".rm-item", list);
      buttons.forEach(function (x) { x.setAttribute("aria-pressed", String(x === b)); });
      items.forEach(function (t, i) { t.hidden = show.indexOf(String(i)) < 0; });
      var open = items.filter(function (t) { return t.getAttribute("aria-selected") === "true"; })[0];
      if (open && open.hidden) items.filter(function (t) { return !t.hidden; })[0].click();
    });
    list.addEventListener("click", function (e) {
      if (!e.isTrusted || !e.target.closest(".rm-item")) return;
      if (stage.getBoundingClientRect().top > list.getBoundingClientRect().bottom - 1)
        stage.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "start" });
    });
  }

  // ---- accordions open and close smoothly
  document.addEventListener("click", function (e) {
    var s = e.target.closest && e.target.closest("summary"), d = s && s.parentNode;
    if (!d || d.tagName !== "DETAILS" || reduce || !d.animate) return;
    e.preventDefault();
    var from = d.offsetHeight, opening = !d.open || d._closing, to;
    if (d._a) { d._a.onfinish = null; d._a.cancel(); }
    d.open = opening;
    to = d.offsetHeight;
    d.open = true;
    d._closing = !opening;
    d.style.overflow = "hidden";
    d._a = d.animate({ height: [from + "px", to + "px"] }, { duration: 260, easing: "cubic-bezier(.2,.7,.2,1)" });
    d._a.onfinish = function () {
      if (d._closing) d.open = false;
      d._closing = false; d._a = null; d.style.overflow = "";
    };
  });

  // ---- hero: live queue, hold to confirm, drag tilt
  function hero() {
    var q = $("#skQueue"), btn = $(".sk-hold");
    if (q && !reduce && window.IntersectionObserver) {
      var rows = $$("li", q), box = q.parentNode, n = 1, seen = false;
      new IntersectionObserver(function (es) { seen = es[0].isIntersecting; }).observe(q);
      setInterval(function () {
        if (!seen || document.hidden) return;
        n = (n + 1) % rows.length;
        rows.forEach(function (li, i) {
          li.classList.toggle("now", i === n);
          $("b", li).textContent = i < n ? "Done" : i === n ? "In consultation" : "Waiting";
        });
        $("[data-wait]", box).textContent = rows.length - n - 1;
        $("[data-seen]", box).textContent = 12 + n;
      }, 3500);
    }
    $$(".sk-hold").forEach(function (btn) {
      var timer;
      var stop = function () {
        clearTimeout(timer); btn.classList.remove("holding");
        if (!btn.classList.contains("done")) $("span", btn).textContent = "Confirm note";
      };
      var start = function () {
        if (btn.classList.contains("done")) return;
        stop(); btn.classList.add("holding"); $("span", btn).textContent = "Keep holding…";
        timer = setTimeout(function () {
          stop(); btn.classList.add("done"); btn.setAttribute("aria-disabled", "true");
          $("span", btn).textContent = "Confirmed by doctor";
          btn.nextElementSibling.hidden = true;
          nextSteps(btn);
        }, 800);
      };
      var isKey = function (e) { return e.key === " " || e.key === "Enter"; };
      btn.addEventListener("pointerdown", function (e) { if (e.button === 0) start(); });
      ["pointerup", "pointerleave", "pointercancel", "blur"].forEach(function (t) { btn.addEventListener(t, stop); });
      btn.addEventListener("keydown", function (e) { if (isKey(e)) { e.preventDefault(); if (!e.repeat) start(); } });
      btn.addEventListener("keyup", function (e) { if (isKey(e)) stop(); });
      btn.addEventListener("contextmenu", function (e) { e.preventDefault(); });
    });
    var play = $("#playSample");
    if (play) play.addEventListener("click", function () {
      var card = play.closest(".sk-ai"), again = $(".sk-after button", card), ok = $(".sk-hold", card);
      if (again) { again.click(); play.focus(); }
      card.classList.remove("play"); void card.offsetWidth; card.classList.add("play");
      if (reduce) return;
      ok.disabled = true;
      clearTimeout(play.t); play.t = setTimeout(function () { ok.disabled = false; }, 3800);
    });
    if (reduce) return;
    $$("[data-tilt]").forEach(function (c) {
      var from, x = 0, y = 0, r = 0, lx, lt;
      function at(a, b, d) { return "translate(" + a + "px," + b + "px) rotate(" + d + "deg)"; }
      function clamp(v, m) { return Math.max(-m, Math.min(m, v)); }
      c.addEventListener("pointerdown", function (e) {
        if (e.button !== 0 || e.target.closest("button")) return;
        from = [e.clientX, e.clientY]; lx = e.clientX; lt = e.timeStamp;
        c.setPointerCapture(e.pointerId);
      });
      c.addEventListener("pointermove", function (e) {
        if (!from) return;
        x = clamp(e.clientX - from[0], 40); y = clamp(e.clientY - from[1], 24);
        r = clamp((e.clientX - lx) / Math.max(1, e.timeStamp - lt) * 8, 10);
        lx = e.clientX; lt = e.timeStamp;
        c.style.transform = at(x, y, r);
      });
      function release() {
        if (!from) return;
        from = null; c.style.transform = "";
        if (c.animate) c.animate([{ transform: at(x, y, r) }, { transform: at(-x / 5, 0, -r / 2) }, { transform: at(0, 0, r / 5) }, { transform: "none" }], { duration: 420, easing: "ease-out" });
        x = y = r = 0;
      }
      c.addEventListener("pointerup", release);
      c.addEventListener("pointercancel", release);
    });
  }

  // ---- "Book a demo" leans toward a mouse pointer, never on touch
  function magnet() {
    if (reduce || !window.matchMedia("(hover: hover) and (pointer: fine)").matches) return;
    $$(".sk-hero .hero-ctas .btn-primary").forEach(function (b) {
      b.addEventListener("pointermove", function (e) {
        var r = b.getBoundingClientRect();
        var x = (e.clientX - r.left - r.width / 2) / r.width, y = (e.clientY - r.top - r.height / 2) / r.height;
        b.style.translate = x * 12 + "px " + y * 8 + "px";
      });
      b.addEventListener("pointerleave", function () { b.style.translate = ""; });
    });
  }

  // ---- home: section dots on desktop
  function dots() {
    if (!$(".sk-hero") || !window.IntersectionObserver) return;
    var nav = document.createElement("nav"), links = [];
    nav.className = "sk-dots";
    $$("main section h2, section.contact h2").forEach(function (h) {
      var s = h.closest("section");
      if (!h.id) h.id = "sec-" + links.length;
      if (links.some(function (l) { return l.s === s; })) return;
      var a = document.createElement("a");
      a.href = "#" + h.id; a.setAttribute("aria-label", h.textContent.trim());
      nav.appendChild(a); links.push({ s: s, a: a });
    });
    document.body.appendChild(nav);
    var io = new IntersectionObserver(function (es) {
      es.forEach(function (e) {
        if (!e.isIntersecting) return;
        links.forEach(function (l) {
          if (l.s === e.target) l.a.setAttribute("aria-current", "true"); else l.a.removeAttribute("aria-current");
        });
      });
    }, { rootMargin: "-45% 0px -50% 0px" });
    links.forEach(function (l) { io.observe(l.s); });
  }

  // ---- solution pages: live hero board, tilt and glow on plan cards
  function solutionFx() {
    var board = $(".sk-board");
    if (board && window.IntersectionObserver)
      new IntersectionObserver(function (es) { board.classList.toggle("live", es[0].isIntersecting); }).observe(board);
    if (reduce || !window.matchMedia("(hover: hover) and (pointer: fine)").matches) return;
    $$(".sk-tier").forEach(function (c) {
      c.addEventListener("pointermove", function (e) {
        var r = c.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
        c.style.setProperty("--mx", x + "px"); c.style.setProperty("--my", y + "px");
        c.style.transform = "perspective(800px) rotateX(" + (.5 - y / r.height) * 4 + "deg) rotateY(" + (x / r.width - .5) * 4 + "deg)";
      });
      c.addEventListener("pointerleave", function () { c.style.transform = ""; });
    });
  }

  // ---- switches, language highlight, plan shimmer, count-up, card glow
  function extras() {
    document.addEventListener("click", function (e) {
      var t = e.target.closest("[data-theme-toggle], .sk-mode-switch");
      if (t) t.classList.add("sk-moved");
    });

    // Dictation / Consultation switch: highlights one of the two cards already on the page
    var modes = $$(".sk-mode");
    if (modes.length === 2) {
      var sw = document.createElement("button");
      sw.type = "button"; sw.className = "sk-mode-switch";
      sw.setAttribute("role", "switch"); sw.setAttribute("aria-checked", "false");
      sw.setAttribute("aria-label", "Consultation");
      sw.innerHTML = '<span>Dictation</span><i class="sk-switch" aria-hidden="true"></i><span>Consultation</span>';
      var pick = function () {
        var on = sw.getAttribute("aria-checked") === "true";
        modes.forEach(function (m, i) { m.classList.toggle("dim", i !== (on ? 1 : 0)); });
      };
      sw.addEventListener("click", function () {
        sw.setAttribute("aria-checked", String(sw.getAttribute("aria-checked") !== "true"));
        pick();
      });
      modes[0].parentNode.before(sw);
      pick();
    }

    var pop = $("#ddLang");
    if (pop) {
      var hl = document.createElement("i"), prev = null;
      hl.className = "sk-hl"; hl.setAttribute("aria-hidden", "true");
      pop.appendChild(hl);
      var glide = function (e) {
        var a = e.target.closest("a");
        if (!a) return;
        var y = a.offsetTop, h = a.offsetHeight;
        var at = function (top, s) { return "translateY(" + top + "px) scaleY(" + s + ")"; };
        hl.style.height = h + "px"; hl.style.opacity = 1; hl.style.transform = at(y, 1);
        if (prev !== null && prev !== y && !reduce && hl.animate)
          hl.animate([{ transform: at(prev, 1) }, { transform: at(Math.min(prev, y), (Math.abs(y - prev) + h) / h), offset: .45 }, { transform: at(y, 1) }], { duration: 300, easing: "ease-out" });
        prev = y;
      };
      pop.addEventListener("pointerover", glide);
      pop.addEventListener("focusin", glide);
    }

    if (window.IntersectionObserver && !reduce) {
      var io = new IntersectionObserver(function (es) {
        es.forEach(function (e) {
          if (!e.isIntersecting) return;
          var el = e.target;
          io.unobserve(el);
          el.classList.add("skel");
          setTimeout(function () { el.classList.remove("skel"); }, 600);
        });
      }, { threshold: .2 });
      $$(".plan, .sk-tier").forEach(function (el) { io.observe(el); });
    }

    document.addEventListener("pointermove", function (e) {
      if (e.pointerType !== "mouse") return;
      var c = e.target.closest(".card, .fc");
      if (!c) return;
      var r = c.getBoundingClientRect();
      c.style.setProperty("--mx", e.clientX - r.left + "px");
      c.style.setProperty("--my", e.clientY - r.top + "px");
    }, { passive: true });
  }

  // ---- what happens after "Confirm note" (sample only)
  function nextSteps(btn) {
    var box = document.createElement("div");
    box.className = "sk-after"; box.setAttribute("role", "status");
    box.innerHTML = "<ol><li>Prescription with QR created</li><li>Sent to pharmacy</li><li>Added to patient record</li></ol><button type='button'>Try again</button>";
    btn.nextElementSibling.after(box);
    $("button", box).addEventListener("click", function () {
      btn.classList.remove("done"); btn.removeAttribute("aria-disabled");
      $("span", btn).textContent = "Confirm note";
      btn.nextElementSibling.hidden = false;
      box.remove(); btn.focus();
    });
  }

  // ---- header menu: one pill glides to the item that is clicked, tapped or keyboard-activated
  function navPill() {
    var nav = $(".sk-nav");
    if (!nav) return;
    var p = document.createElement("i"), last = null;
    p.className = "sk-navpill"; p.setAttribute("aria-hidden", "true");
    nav.appendChild(p);
    var current = function () { return $('.sk-link[aria-current="page"], .sk-link.on', nav); };
    function at(x, w) { return "translateX(" + x + "px) scaleX(" + w / 100 + ")"; }
    function move(el) {
      if (!el || !el.offsetWidth) { p.style.opacity = 0; last = null; return; }
      var r = el.getBoundingClientRect(), x = r.left - nav.getBoundingClientRect().left, w = r.width;
      p.style.opacity = 1; p.style.transform = at(x, w);
      if (last && last[0] !== x && !reduce && p.animate) {
        var left = Math.min(last[0], x);
        p.animate([{ transform: at(last[0], last[1]) }, { transform: at(left, Math.max(last[0] + last[1], x + w) - left), offset: .45 }, { transform: at(x, w) }], { duration: 300, easing: "ease-out" });
      }
      last = [x, w];
    }
    nav.addEventListener("click", function (e) {
      var el = e.target.closest(".sk-nav > .sk-link, .sk-dd > .sk-link"), from = current();
      if (!el) return;
      if (!last && from) last = [from.getBoundingClientRect().left - nav.getBoundingClientRect().left, from.offsetWidth];
      move(el);
    });
    var hide = function () { p.style.opacity = 0; last = null; };
    var sol = $(".sk-dd > .sk-link", nav);
    // hide only when the Solutions menu really closes, not when it is re-marked closed
    if (sol) new MutationObserver(function (m) { if (m[0].oldValue === "true" && sol.getAttribute("aria-expanded") === "false") hide(); })
      .observe(sol, { attributes: true, attributeFilter: ["aria-expanded"], attributeOldValue: true });
    window.addEventListener("pageshow", function (e) { if (e.persisted) hide(); });
    window.addEventListener("resize", hide);
  }

  // ---- What's coming: tour controls around the preview
  function showcase() {
    var stage = $("#rmStage"), list = $("#rmList");
    if (!stage || !list) return;
    var bar = document.createElement("div"), anim = null, playing = false;
    bar.className = "sk-tour";
    bar.innerHTML = "<span class='sk-tour-tag'>Preview, not live yet</span><b></b><button type='button'>Previous</button><button type='button'>Play tour</button><button type='button'>Next</button><i></i>";
    stage.prepend(bar);
    var btns = $$("button", bar), count = $("b", bar), line = $("i", bar);
    function items() { return $$(".rm-item", list).filter(function (x) { return !x.hidden; }); }
    function index() { return items().findIndex(function (x) { return x.getAttribute("aria-selected") === "true"; }); }
    function show() { count.textContent = (index() + 1) + " / " + items().length; }
    function step(d) {
      var all = items();
      all[(index() + d + all.length) % all.length].click();
      if (playing) run();
    }
    function run() {
      if (anim) { anim.onfinish = null; anim.cancel(); }
      anim = line.animate([{ transform: "scaleX(0)" }, { transform: "scaleX(1)" }], { duration: 8000 });
      anim.onfinish = function () { step(1); };
    }
    function play(on) {
      playing = on;
      btns[1].textContent = on ? "Pause tour" : "Play tour";
      if (on) run(); else if (anim) { anim.onfinish = null; anim.cancel(); }
    }
    if (reduce || !line.animate) btns[1].hidden = true;
    btns[0].addEventListener("click", function () { step(-1); });
    btns[1].addEventListener("click", function () { play(!playing); });
    btns[2].addEventListener("click", function () { step(1); });
    stage.addEventListener("pointerdown", function (e) { if (playing && !bar.contains(e.target)) play(false); });
    stage.addEventListener("focusin", function (e) { if (playing && !bar.contains(e.target)) play(false); });
    bar.addEventListener("keydown", function (e) {
      if (e.key === "ArrowRight") step(1);
      if (e.key === "ArrowLeft") step(-1);
    });
    if (window.IntersectionObserver)
      new IntersectionObserver(function (es) { if (anim && playing) anim[es[0].isIntersecting ? "play" : "pause"](); }).observe(stage);
    new MutationObserver(show).observe(list, { subtree: true, attributes: true, attributeFilter: ["aria-selected", "hidden"] });
    show();
  }

  // ---- one pill slides behind the active tab; the front edge moves first
  function pill(box) {
    var p = document.createElement("i"), last;
    p.className = "sk-pill"; p.setAttribute("aria-hidden", "true");
    box.appendChild(p); box.classList.add("has-pill");
    function at(x, y, w) { return "translate(" + x + "px," + y + "px) scaleX(" + w / 100 + ")"; }
    function move() {
      var t = box.querySelector('[aria-selected="true"], [aria-pressed="true"]');
      if (!t || !t.offsetWidth) return;
      var x = t.offsetLeft, y = t.offsetTop, w = t.offsetWidth;
      p.style.height = t.offsetHeight + "px";
      p.style.transform = at(x, y, w);
      if (last && !reduce && p.animate && (last[0] !== x || last[1] !== y)) {
        var left = Math.min(last[0], x);
        p.animate([{ transform: at(last[0], last[1], last[2]) },
          { transform: at(left, y, Math.max(last[0] + last[2], x + w) - left), offset: .45 },
          { transform: at(x, y, w) }], { duration: 320, easing: "ease-out" });
      }
      last = [x, y, w];
    }
    new MutationObserver(move).observe(box, { subtree: true, attributes: true, attributeFilter: ["aria-selected", "aria-pressed"] });
    if (window.ResizeObserver) new ResizeObserver(move).observe(box);
    move();
  }

  // ---- the floating button stays out of the way of the hero buttons, the form and the footer
  function floatButton() {
    var float = $(".sk-float");
    if (!float) return;
    if (!window.IntersectionObserver) { float.classList.remove("off"); return; }
    var seen = new Set(), low = new Set();
    var watch = function (set, list, options) {
      var io = new IntersectionObserver(function (es) {
        es.forEach(function (e) { if (e.isIntersecting) set.add(e.target); else set.delete(e.target); });
        float.classList.toggle("off", seen.size + low.size > 0);
      }, options);
      list.forEach(function (el) { io.observe(el); });
      if (!list.length) float.classList.toggle("off", seen.size + low.size > 0);
    };
    watch(seen, $$(".sk-hero .hero-ctas, .sk-sol .hero-ctas, #contact, .ftr"));
    // phones: also step aside when a button or field passes under it
    if (window.matchMedia("(max-width: 600px)").matches)
      watch(low, $$("main .btn, main input, main select"), { rootMargin: "-85% 0px 0px 0px" });
  }

  function ready() {
    paint();
    if (document.getElementById("main") && document.getElementById("contact")) arrive();
    var hdr = $("#hdr");
    if (hdr) {
      var onScroll = function () { hdr.classList.toggle("scrolled", window.scrollY > 8); };
      window.addEventListener("scroll", onScroll, { passive: true });
      onScroll();
    }
    $$("[data-dd]").forEach(dropdown);
    hero();
    magnet();
    dots();
    solutionFx();
    extras();
    navPill();
    showcase();
    try {
      var lang = $('[aria-controls="ddLang"]');
      if (lang && !reduce && lang.animate && !localStorage.getItem("sk_pulse")) {
        lang.animate([{ transform: "scale(1)" }, { transform: "scale(1.08)" }, { transform: "scale(1)" }], { duration: 350, iterations: 2 });
        localStorage.setItem("sk_pulse", "1");
      }
    } catch (e) { /* blocked storage: no pulse */ }
    // plan pop-ups grow from the point that was clicked
    document.addEventListener("click", function (e) {
      var x = e.clientX, y = e.clientY;
      if (!x && !y) return;
      setTimeout(function () {
        var p = $(".pm-back:not([hidden]) .pm");
        if (p && !p.contains(e.target)) p.style.transformOrigin = (x - p.offsetLeft) + "px " + (y - p.offsetTop) + "px";
      }, 0);
    }, true);
    $$('.sk-steps[role="tablist"], .sk-years, .roles [role="tablist"]').forEach(pill);
    mobileMenu();
    homeScene();
    $$("[data-tabs]").forEach(tabs);
    yearToggle();
    planFinder();
    faqSearch();
    roadmapFilter();
    floatButton();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", ready); else ready();
})();