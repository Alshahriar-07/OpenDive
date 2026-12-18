/* Opendive site interactions. No dependencies. Scroll scenes run on requestAnimationFrame (60 fps)
   and switch to a static layout when the visitor prefers reduced motion. */
(function () {
  'use strict';
  var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var clamp = function (v, a, b) { return Math.min(b, Math.max(a, v)); };
  var seg = function (p, a, b) { return clamp((p - a) / (b - a), 0, 1); };
  var lerp = function (a, b, t) { return a + (b - a) * t; };
  var easeIO = function (t) { return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; };

  /* Header and mobile menu */
  var header = $('[data-header]');
  if (header) {
    var onScroll = function () { header.classList.toggle('is-scrolled', window.scrollY > 8); };
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    var toggle = $('[data-menu-toggle]');
    var setNav = function (open) {
      header.classList.toggle('nav-open', open);
      if (toggle) {
        toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
        toggle.setAttribute('aria-label', open ? 'Close menu' : 'Open menu');
      }
    };
    if (toggle) toggle.addEventListener('click', function () { setNav(!header.classList.contains('nav-open')); });
    header.addEventListener('click', function (e) { if (e.target.closest('.mobile-nav a')) setNav(false); });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape') setNav(false); });
    window.addEventListener('resize', function () { if (window.innerWidth > 960) setNav(false); });
  }

  /* Dynamic Island: a pill that morphs between app states */
  var GL = {
    listening: '<svg viewBox="0 0 24 24" class="g-bars" fill="currentColor"><rect x="2.5" y="5" width="3.4" height="14" rx="1.7"/><rect x="7.7" y="3" width="3.4" height="18" rx="1.7"/><rect x="12.9" y="6" width="3.4" height="12" rx="1.7"/><rect x="18.1" y="8" width="3.4" height="8" rx="1.7"/></svg>',
    thinking: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"><circle cx="12" cy="12" r="9" opacity=".25"/><path class="g-spin" d="M12 3a9 9 0 0 1 9 9"/></svg>',
    working: '<svg viewBox="0 0 24 24" fill="currentColor"><path class="g-move" d="M4.037 4.688a.495.495 0 0 1 .651-.651l16 6.5a.5.5 0 0 1-.063.947l-6.124 1.58a2 2 0 0 0-1.438 1.435l-1.579 6.126a.5.5 0 0 1-.947.063z"/></svg>',
    approval: '<svg viewBox="0 0 24 24" fill="currentColor"><rect x="5.5" y="4" width="4.5" height="16" rx="1.6"/><rect x="14" y="4" width="4.5" height="16" rx="1.6"/></svg>',
    done: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path class="g-check" d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
    error: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M12 7.5v5.5"/><path d="M12 16.6h.01"/></svg>'
  };
  var LB = {
    listening: 'Listening', thinking: 'Reading your screen', working: 'Working on your screen',
    approval: 'Waiting for your approval', done: 'Done', error: 'Needs your attention'
  };
  function makeIsland(el) {
    el.innerHTML = '<span class="glyph"></span><span class="lbl"></span>';
    var g = el.firstChild, l = el.lastChild, cur = null;
    return {
      set: function (state) {
        if (state === cur) return;
        var first = cur === null;
        cur = state;
        g.innerHTML = GL[state];
        l.textContent = LB[state];
        var prev = el.offsetWidth;
        el.style.width = 'auto';
        var next = el.offsetWidth;
        if (first || reduce) { el.style.width = next + 'px'; return; }
        el.style.width = prev + 'px';
        void el.offsetWidth;
        el.style.width = next + 'px';
      }
    };
  }
  var islands = {};
  $$('[data-island]').forEach(function (el) {
    islands[el.getAttribute('data-cycle')] = makeIsland(el);
  });
  var ORDER = ['listening', 'thinking', 'working', 'approval', 'done'];
  function cycle(isl, onStep) {
    var i = 0;
    isl.set(ORDER[0]);
    if (reduce) return { stop: function () {} };
    var id = window.setInterval(function () {
      i = (i + 1) % ORDER.length;
      isl.set(ORDER[i]);
      if (onStep) onStep(ORDER[i]);
    }, 2400);
    return { stop: function () { window.clearInterval(id); } };
  }
  if (islands.hero) cycle(islands.hero);

  /* Island demo with buttons */
  var stateBox = $('[data-island-states]');
  if (stateBox && islands.demo) {
    var sbtn = $$('button', stateBox);
    var mark = function (s) { sbtn.forEach(function (b) { b.setAttribute('aria-selected', b.getAttribute('data-state') === s ? 'true' : 'false'); }); };
    var auto = cycle(islands.demo, mark);
    sbtn.forEach(function (b) {
      b.addEventListener('click', function () {
        auto.stop();
        var s = b.getAttribute('data-state');
        islands.demo.set(s);
        mark(s);
      });
    });
  }

  /* Hero screenshot flattens as it scrolls into view */
  var frame = $('[data-frame]');
  if (frame && !reduce) {
    var ticking = false;
    var rise = function () {
      ticking = false;
      var r = frame.getBoundingClientRect();
      var t = clamp((window.innerHeight - r.top) / (window.innerHeight * 0.8), 0, 1);
      var e = 1 - Math.pow(1 - t, 3);
      frame.style.setProperty('--rx', ((1 - e) * 16).toFixed(2) + 'deg');
      frame.style.setProperty('--sc', (0.9 + 0.1 * e).toFixed(4));
    };
    window.addEventListener('scroll', function () { if (!ticking) { ticking = true; requestAnimationFrame(rise); } }, { passive: true });
    window.addEventListener('resize', rise);
    rise();
  }

  /* Pinned scene: scroll drives a simulated Windows desktop */
  var scene = $('[data-scene]');
  if (scene) {
    var desk = $('[data-desk]', scene), deskIn = $('[data-desk-in]', scene);
    var capEls = $$('.cap', scene), barEls = $$('.prog i', scene);
    var rows = $$('[data-row]', scene), sts = $$('[data-st]', scene), paid = $$('[data-paid]', scene);
    var empty = $('[data-empty]', scene), bks = $$('[data-bk]', scene);
    var scan = $('[data-scan]', scene), dim = $('[data-dim]', scene), dlg = $('[data-dlg]', scene);
    var bubble = $('[data-bubble]', scene), cursor = $('[data-cur]', scene), btn = $('[data-btn]', scene);
    var sIsl = islands.scene;
    var TEXT = 'Move this week’s invoices to the Paid folder.';
    var W = [[0, 820, 520], [0.3, 820, 520], [0.42, 98, 226], [0.48, 98, 278], [0.54, 98, 330], [0.6, 98, 382], [0.68, 541, 140], [0.84, 566, 324], [0.95, 700, 470]];
    var CLICKS = [[0.42, 98, 226], [0.48, 98, 278], [0.54, 98, 330], [0.6, 98, 382], [0.68, 541, 140], [0.84, 566, 324]];
    var rips = CLICKS.map(function (c) {
      var d = document.createElement('div');
      d.className = 'rip';
      d.style.left = c[1] + 'px';
      d.style.top = c[2] + 'px';
      deskIn.appendChild(d);
      return d;
    });
    var RANGES = [[0, 0.2], [0.2, 0.38], [0.38, 0.7], [0.7, 0.88], [0.88, 1]];
    var lastCap = -1, lastState = '', lastText = null;

    var fit = function () {
      var w = Math.min(960, window.innerWidth - 24);
      var capsH = $('.caps', scene).offsetHeight;
      var availH = window.innerHeight - 52 - capsH - 28 * 2 - 6 - 28;
      var s = Math.max(0.3, Math.min(w / 960, availH / 600));
      if (scene.classList.contains('is-static')) s = w / 960;
      deskIn.style.transform = 'scale(' + s + ')';
      desk.style.width = (960 * s) + 'px';
      desk.style.height = (600 * s) + 'px';
    };

    var render = function (p) {
      /* captions and progress */
      var ci = 0;
      for (var i = 0; i < RANGES.length; i++) if (p >= RANGES[i][0]) ci = i;
      if (ci !== lastCap) {
        lastCap = ci;
        capEls.forEach(function (c, k) { c.classList.toggle('on', k === ci); });
      }
      barEls.forEach(function (b, k) { b.style.width = (seg(p, RANGES[k][0], RANGES[k][1]) * 100).toFixed(1) + '%'; });

      /* island state */
      var st = p < 0.2 ? 'listening' : p < 0.38 ? 'thinking' : p < 0.7 ? 'working' : p < 0.85 ? 'approval' : p < 0.9 ? 'working' : 'done';
      if (st !== lastState) { lastState = st; if (sIsl) sIsl.set(st); }

      /* transcript */
      var n = Math.floor(seg(p, 0.03, 0.17) * TEXT.length);
      var txt = TEXT.slice(0, n);
      if (txt !== lastText) { lastText = txt; bubble.textContent = txt || '\u00a0'; }
      bubble.style.opacity = (seg(p, 0.01, 0.03) * (1 - seg(p, 0.19, 0.23))).toFixed(3);

      /* scan band and brackets */
      scan.style.transform = 'translateY(' + lerp(-90, 600, seg(p, 0.2, 0.36)).toFixed(1) + 'px)';
      scan.style.opacity = (seg(p, 0.2, 0.215) * (1 - seg(p, 0.35, 0.37))).toFixed(3);
      bks.forEach(function (b, k) {
        b.style.opacity = (seg(p, 0.22 + k * 0.03, 0.25 + k * 0.03) * (1 - seg(p, 0.4, 0.44))).toFixed(3);
      });

      /* cursor along waypoints */
      var x = W[0][1], y = W[0][2];
      for (var j = 0; j < W.length - 1; j++) {
        if (p >= W[j][0] && p < W[j + 1][0]) {
          var u = easeIO((p - W[j][0]) / (W[j + 1][0] - W[j][0]));
          var dx = W[j + 1][1] - W[j][1], dy = W[j + 1][2] - W[j][2];
          var dist = Math.sqrt(dx * dx + dy * dy) || 1;
          var off = dist > 200 ? Math.sin(Math.PI * u) * dist * 0.12 : 0;
          x = W[j][1] + dx * u + (-dy / dist) * off;
          y = W[j][2] + dy * u + (dx / dist) * off;
          break;
        }
      }
      if (p >= W[W.length - 1][0]) { x = W[W.length - 1][1]; y = W[W.length - 1][2]; }
      var press = 1;
      CLICKS.forEach(function (c, k) {
        var dt = p - c[0];
        if (dt > -0.008 && dt < 0.012) press = 0.82;
        var rp = rips[k];
        if (dt >= 0 && dt < 0.035) {
          var kk = dt / 0.035;
          rp.style.opacity = (1 - kk).toFixed(3);
          rp.style.transform = 'scale(' + (0.4 + 1.4 * kk).toFixed(3) + ')';
        } else rp.style.opacity = 0;
      });
      cursor.style.opacity = seg(p, 0.28, 0.33).toFixed(3);
      cursor.style.transform = 'translate(' + (x - 5).toFixed(1) + 'px,' + (y - 5).toFixed(1) + 'px) scale(' + press + ')';

      /* rows, button, dialog */
      rows.forEach(function (r, k) {
        r.classList.toggle('sel', p >= CLICKS[k][0]);
        var done = p >= 0.88 + k * 0.012;
        r.classList.toggle('gone', done);
        var s = done ? 'Paid' : 'Unpaid';
        if (sts[k].textContent !== s) sts[k].textContent = s;
      });
      btn.classList.toggle('press', p >= 0.67 && p < 0.71);
      var v = seg(p, 0.7, 0.735) * (1 - seg(p, 0.845, 0.875));
      dlg.style.opacity = v.toFixed(3);
      dlg.style.transform = 'translateY(' + ((1 - v) * 14).toFixed(1) + 'px) scale(' + (0.96 + 0.04 * v).toFixed(3) + ')';
      dim.style.opacity = v.toFixed(3);

      /* files arrive in the Paid folder */
      paid.forEach(function (d, k) {
        var m = seg(p, 0.88 + k * 0.012, 0.93 + k * 0.012);
        d.style.opacity = m.toFixed(3);
        d.style.transform = 'translateX(' + (-30 * (1 - m)).toFixed(1) + 'px)';
      });
      empty.style.opacity = (1 - seg(p, 0.88, 0.9)).toFixed(3);
    };

    if (reduce) {
      scene.classList.add('is-static');
      fit();
      render(1);
      window.addEventListener('resize', fit);
    } else {
      var target = 0, now = 0, active = true, running = false;
      var calc = function () {
        var r = scene.getBoundingClientRect();
        var total = scene.offsetHeight - window.innerHeight;
        target = clamp(-r.top / total, 0, 1);
      };
      var loop = function () {
        running = true;
        calc();
        var d = target - now;
        if (Math.abs(d) < 0.0004) now = target; else now += d * 0.14;
        render(now);
        if (active || now !== target) requestAnimationFrame(loop); else running = false;
      };
      new IntersectionObserver(function (en) {
        active = en[0].isIntersecting;
        if (active && !running) requestAnimationFrame(loop);
      }, { rootMargin: '120px 0px' }).observe(scene);
      window.addEventListener('resize', function () { fit(); });
      fit();
      render(0);
      requestAnimationFrame(loop);
    }
  }

  /* Screenshot showcase */
  var showcase = $('[data-showcase]');
  if (showcase && !showcase.hasAttribute('data-modes')) {
    var tabs = $$('[data-shot-tab]', showcase), screen = $('[data-shot-screen]', showcase);
    var image = $('[data-shot-image]', showcase), title = $('[data-shot-title]', showcase), desc = $('[data-shot-desc]', showcase);
    var current = 0, timer = null;
    var pick = function (index, focus) {
      if (index < 0) index = tabs.length - 1;
      if (index >= tabs.length) index = 0;
      var tab = tabs[index];
      current = index;
      tabs.forEach(function (t, i) {
        t.setAttribute('aria-selected', i === index ? 'true' : 'false');
        t.setAttribute('tabindex', i === index ? '0' : '-1');
      });
      if (focus) tab.focus();
      var apply = function () {
        image.setAttribute('src', tab.getAttribute('data-src'));
        image.setAttribute('alt', tab.getAttribute('data-alt') || '');
        title.textContent = tab.getAttribute('data-title') || '';
        desc.textContent = tab.getAttribute('data-desc') || '';
      };
      if (reduce) { apply(); return; }
      window.clearTimeout(timer);
      screen.classList.add('is-switching');
      timer = window.setTimeout(function () {
        apply();
        var done = function () { screen.classList.remove('is-switching'); };
        if (image.complete) done(); else { image.addEventListener('load', done, { once: true }); window.setTimeout(done, 900); }
      }, 160);
    };
    tabs.forEach(function (tab, i) {
      tab.addEventListener('click', function () { pick(i); });
      tab.addEventListener('keydown', function (e) {
        var nx = null;
        if (e.key === 'ArrowRight' || e.key === 'ArrowDown') nx = i + 1;
        else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') nx = i - 1;
        else if (e.key === 'Home') nx = 0;
        else if (e.key === 'End') nx = tabs.length - 1;
        if (nx !== null) { e.preventDefault(); pick(nx, true); }
      });
    });
    tabs.forEach(function (t) { var im = new Image(); im.src = t.getAttribute('data-src'); });
  }

  /* Control modes */
  var modes = $('[data-modes]');
  if (modes) {
    var mb = $$('[data-mode]', modes), mh = $('[data-mode-h]', modes), mp = $('[data-mode-p]', modes), mt = $('[data-mode-t]', modes);
    mb.forEach(function (b) {
      b.addEventListener('click', function () {
        mb.forEach(function (o) { o.setAttribute('aria-selected', o === b ? 'true' : 'false'); o.setAttribute('tabindex', o === b ? '0' : '-1'); });
        mh.textContent = b.getAttribute('data-h');
        mp.textContent = b.getAttribute('data-p');
        mt.textContent = b.getAttribute('data-t');
        if (!reduce && mh.parentNode.animate) {
          mh.parentNode.animate([{ opacity: 0, transform: 'translateY(8px)' }, { opacity: 1, transform: 'none' }], { duration: 320, easing: 'cubic-bezier(0.22,0.84,0.26,1)' });
        }
      });
    });
  }

  /* Voice wave */
  var cv = $('[data-wave]');
  if (cv && cv.getContext) {
    var ctx = cv.getContext('2d'), vis = false, t0 = performance.now();
    var size = function () {
      var d = Math.min(window.devicePixelRatio || 1, 2);
      cv.width = cv.clientWidth * d;
      cv.height = cv.clientHeight * d;
      ctx.setTransform(d, 0, 0, d, 0, 0);
    };
    var draw = function (ts) {
      var t = (ts - t0) / 1000, w = cv.clientWidth, h = cv.clientHeight;
      ctx.clearRect(0, 0, w, h);
      var n = Math.max(12, Math.floor(w / 15)), gap = w / n;
      var env = 0.6 + 0.4 * Math.sin(t * 1.1) * Math.sin(t * 0.37 + 1);
      ctx.lineCap = 'round';
      ctx.lineWidth = Math.min(8, gap * 0.5);
      for (var i = 0; i < n; i++) {
        var c = (i / (n - 1) - 0.5) * 2;
        var shape = Math.exp(-c * c * 1.5);
        var v = Math.abs(Math.sin(i * 0.42 + t * 3.1) * Math.cos(i * 0.17 - t * 1.7));
        var bh = Math.max(6, (0.12 + 0.88 * v) * shape * env * h * 0.92);
        ctx.strokeStyle = 'hsl(226 100% ' + (58 + 28 * shape).toFixed(0) + '%)';
        ctx.beginPath();
        ctx.moveTo(gap * (i + 0.5), h / 2 - bh / 2);
        ctx.lineTo(gap * (i + 0.5), h / 2 + bh / 2);
        ctx.stroke();
      }
    };
    var wl = function (ts) { if (!vis) return; draw(ts); requestAnimationFrame(wl); };
    size();
    window.addEventListener('resize', function () { size(); if (reduce) draw(0); });
    if (reduce) draw(2);
    else new IntersectionObserver(function (en) {
      vis = en[0].isIntersecting;
      if (vis) requestAnimationFrame(wl);
    }).observe(cv);
  }

  /* Provider failover loop */
  var chain = $('[data-chain]');
  if (chain && !reduce) {
    var nodes = $$('[data-node]', chain), pkt = $('[data-pkt]', chain), timers = [];
    var setNode = function (i, cls, text) {
      nodes[i].classList.toggle('run', cls === 'run');
      nodes[i].classList.toggle('bad', cls === 'bad');
      nodes[i].lastChild.textContent = text;
    };
    var send = function (forward) {
      var lnk = pkt.parentNode, far = lnk.offsetWidth - 15;
      pkt.style.transition = 'none';
      pkt.style.left = (forward ? 0 : far) + 'px';
      pkt.style.opacity = 1;
      void pkt.offsetWidth;
      pkt.style.transition = '';
      pkt.style.left = (forward ? far : 0) + 'px';
      timers.push(setTimeout(function () { pkt.style.opacity = 0; }, 1000));
    };
    var seq = [
      [0, function () { setNode(0, 'run', 'Primary, running'); setNode(1, '', 'Fallback, ready'); }],
      [2200, function () { setNode(0, 'bad', 'Quota reached'); send(true); }],
      [3400, function () { setNode(1, 'run', 'Fallback, running'); }],
      [6200, function () { setNode(0, 'bad', 'Cooldown, 60 s'); }],
      [8600, function () { setNode(0, 'bad', 'Healthy again'); send(false); }],
      [9800, function () { setNode(0, 'run', 'Primary, running'); setNode(1, '', 'Fallback, ready'); }],
      [12500, function () { start(); }]
    ];
    var stop = function () { timers.forEach(clearTimeout); timers = []; };
    var start = function () { stop(); seq.forEach(function (s) { timers.push(setTimeout(s[1], s[0])); }); };
    new IntersectionObserver(function (en) { if (en[0].isIntersecting) start(); else stop(); }).observe(chain);
  }
})();


/* ===== v2 effects: reveal, split headings, progress, parallax glows, spotlight, marquee ===== */
(function () {
  'use strict';
  var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var $$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  var clamp = function (v, a, b) { return Math.min(b, Math.max(a, v)); };

  /* back to top (works with or without motion) */
  $$('[data-top]').forEach(function (b) { b.addEventListener('click', function () { window.scrollTo({ top: 0, behavior: reduce ? 'auto' : 'smooth' }); }); });
  if (reduce) return;
  var root = document.documentElement;
  root.classList.add('fx');

  /* provider logos become an endless marquee */
  var logos = document.querySelector('.logos');
  if (logos) {
    var items = $$('.logo', logos);
    var track = document.createElement('div');
    track.className = 'track';
    items.forEach(function (n) { track.appendChild(n); });
    items.forEach(function (n) { var c = n.cloneNode(true); c.setAttribute('aria-hidden', 'true'); track.appendChild(c); });
    logos.classList.add('marquee');
    logos.appendChild(track);
  }

  /* split big headings into masked words */
  $$('.hero h1, .sec h2, .article h1').forEach(function (h) {
    var words = h.textContent.trim().split(/\s+/);
    h.setAttribute('aria-label', h.textContent.trim());
    h.innerHTML = words.map(function (w, i) { return '<span class="w" aria-hidden="true"><span style="--i:' + i + '">' + w + '</span></span>'; }).join(' ');
    h.classList.add('split');
  });

  /* mark elements for reveal, with a small stagger inside each group */
  var groups = ['.hero .lede', '.hero .cta-row', '.hero .fine', '.sec .lede', '.sec .small-lead', '.seg', '.mode-panel', '.shot', '.shot-cap',
    '.wave', '.chain', '.logos', '.stack p', '.two .panel', '.facts > div', '.trio > div', '.dl', '.links-row', '.sub', 'details.hash',
    '.faq-list details', '.steps li', '.req p', '.keys', '.sec .cta-row', '.article h2', '.article p', '.verdict', '.table', '.cta'];
  var seen = [];
  groups.forEach(function (sel) {
    $$(sel).forEach(function (el, i) {
      if (seen.indexOf(el) > -1 || el.closest('.scene')) return;
      seen.push(el);
      el.setAttribute('data-reveal', sel === '.shot' || sel === '.chain' ? 'scale' : '');
      el.style.setProperty('--d', Math.min(i % 4, 3) * 0.09 + 's');
    });
  });
  var io = new IntersectionObserver(function (en) {
    en.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); } });
  }, { threshold: 0.14, rootMargin: '0px 0px -6% 0px' });
  $$('[data-reveal], .split').forEach(function (el) { if (!el.matches('.hero h1')) io.observe(el); });
  var h1 = document.querySelector('.hero h1');
  if (h1) window.setTimeout(function () { h1.classList.add('in'); }, 120);

  /* spotlight cards */
  $$('.panel, .dl, .faq-list details, .mode-panel, .trio > div, .facts > div').forEach(function (c) {
    c.classList.add('spot');
    c.addEventListener('pointermove', function (e) {
      var r = c.getBoundingClientRect();
      c.style.setProperty('--mx', (e.clientX - r.left) + 'px');
      c.style.setProperty('--my', (e.clientY - r.top) + 'px');
    });
  });

  /* progress bar, hide-on-scroll header, parallax glows, hero fade */
  var bar = document.createElement('div');
  bar.className = 'progress';
  document.body.appendChild(bar);
  var header = document.querySelector('[data-header]');
  var glowHosts = $$('.hero, #voice, #providers, #technology, #download');
  var heroBox = document.querySelector('.hero > .box');
  var lastY = window.scrollY, ticking = false;
  function frame() {
    ticking = false;
    var y = window.scrollY, max = document.documentElement.scrollHeight - window.innerHeight;
    bar.style.setProperty('--p', max > 0 ? clamp(y / max, 0, 1).toFixed(4) : 0);
    if (header) {
      var down = y > lastY + 4, up = y < lastY - 4;
      if (y < 160 || up) header.classList.remove('is-hidden');
      else if (down) header.classList.add('is-hidden');
    }
    lastY = y;
    var vh = window.innerHeight;
    glowHosts.forEach(function (s) {
      var r = s.getBoundingClientRect();
      if (r.bottom < -200 || r.top > vh + 200) return;
      s.style.setProperty('--py', ((r.top + r.height / 2 - vh / 2) * -0.16).toFixed(1) + 'px');
    });
    if (heroBox) {
      var t = clamp(y / (vh * 0.7), 0, 1);
      heroBox.style.opacity = (1 - t * 0.7).toFixed(3);
      heroBox.style.transform = 'translateY(' + (-t * 46).toFixed(1) + 'px) scale(' + (1 - t * 0.03).toFixed(4) + ')';
    }
  }
  window.addEventListener('scroll', function () { if (!ticking) { ticking = true; requestAnimationFrame(frame); } }, { passive: true });
  window.addEventListener('resize', frame);
  frame();
})();
