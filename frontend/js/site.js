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
    $$("[data-theme-toggle]").forEach(function (b) { b.setAttribute("aria-pressed", String(on)); });
  }
  function apply(t) { root.setAttribute("data-theme", t); paint(); }
  apply(current());
  if (mq && mq.addEventListener) mq.addEventListener("change", function () { if (!stored()) apply(current()); });
  document.addEventListener("click", function (e) {
    if (!(e.target.closest && e.target.closest("[data-theme-toggle]"))) return;
    var next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
    try { localStorage.setItem(KEY, next); } catch (err) { /* blocked storage: lasts for this page */ }
    apply(next);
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
    function set(open) { pop.hidden = !open; btn.setAttribute("aria-expanded", String(open)); if (!open) byHover = false; }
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
    var mock = $(".hero .mock"), pause = $("#mockPause"), play = $("#playSample");
    if (play) play.addEventListener("click", function () {
      var note = $("#sampleNote");
      note.classList.remove("play"); void note.offsetWidth; note.classList.add("play");
    });
    if (!mock || !pause) return;
    if (reduce) { pause.hidden = true; return; }
    var tabs = $$('.mock-tabs [role="tab"]', mock), stopped = false, held = false;
    function stop(on) { stopped = on; pause.setAttribute("aria-pressed", String(on)); }
    mock.addEventListener("pointerenter", function () { held = true; });
    mock.addEventListener("pointerleave", function () { held = false; });
    mock.addEventListener("click", function (e) {
      if (!e.isTrusted) return;              // ignore the automatic tab changes
      if (e.target.closest("#mockPause")) stop(!stopped);
      else stop(true);
    });
    mock.addEventListener("keydown", function () { stop(true); });
    setInterval(function () {
      if (stopped || held || document.hidden || window.scrollY > window.innerHeight) return;
      var i = tabs.findIndex(function (t) { return t.getAttribute("aria-selected") === "true"; });
      tabs[(i + 1) % tabs.length].click();
    }, 4500);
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
    function update() {
      var doctors = Math.max(1, Number(form.doctors.value) || 1), beds = Math.max(0, Number(form.beds.value) || 0);
      var type = PR.hospitalTypes.filter(function (h) {
        return h.maxDoctors && doctors <= h.maxDoctors && (h.maxBeds === undefined || beds <= h.maxBeds);
      })[0];
      var key = type ? type.key + ":" + form.ai.value : "enterprise";
      $$("[data-r]", box).forEach(function (r) { r.hidden = r.getAttribute("data-r") !== key; });
    }
    form.addEventListener("input", update);
    form.addEventListener("submit", function (e) { e.preventDefault(); });
    update();
  }

  // ---- FAQ page: filter the questions as you type (works in Hindi too)
  function faqSearch() {
    var box = $("[data-faq]");
    if (!box) return;
    var input = $("input", box), none = $(".sk-none span", box), items = $$(".faq details");
    input.addEventListener("input", function () {
      var q = input.value.trim().toLowerCase(), found = 0;
      items.forEach(function (d) {
        var on = d.textContent.toLowerCase().indexOf(q) > -1;
        d.hidden = !on;
        if (on) found++;
      });
      none.hidden = found > 0;
    });
  }

  // ---- What's coming: filter by role; on narrow screens bring the opened demo into view
  function roadmapFilter() {
    var box = $("[data-filter]"), list = $("#rmList"), stage = $("#rmStage");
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
    mobileMenu();
    homeScene();
    $$("[data-tabs]").forEach(tabs);
    yearToggle();
    planFinder();
    faqSearch();
    roadmapFilter();
    // the floating button steps aside while the demo form is on screen
    var float = $(".sk-float"), form = document.getElementById("contact");
    if (float && form && window.IntersectionObserver)
      new IntersectionObserver(function (es) { float.classList.toggle("off", es[0].isIntersecting); }).observe(form);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", ready); else ready();
})();