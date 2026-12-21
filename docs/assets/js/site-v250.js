/* Opendive website — one small, dependency-free script. */
(function () {
  'use strict';

  /* Single source for the legal contact address. Replace the placeholder before launch. */
  var CONTACT_EMAIL = 'CONTACT_EMAIL';

  var doc = document;
  var root = doc.documentElement;

  function each(list, fn) {
    Array.prototype.forEach.call(list, fn);
  }

  function initContact() {
    each(doc.querySelectorAll('[data-contact-email]'), function (el) {
      el.textContent = CONTACT_EMAIL;
      if (el.tagName === 'A') el.setAttribute('href', 'mailto:' + CONTACT_EMAIL);
    });
  }

  function initHeader() {
    var header = doc.querySelector('[data-header]');
    var toggle = doc.querySelector('.menu-toggle');
    var sheet = doc.getElementById('nav-sheet');
    if (!header) return;

    var update = function () {
      header.classList.toggle('is-scrolled', (window.scrollY || window.pageYOffset || 0) > 8);
    };
    update();
    window.addEventListener('scroll', update, { passive: true });

    if (!toggle || !sheet) return;

    var openedBy = null;

    function focusable() {
      var all = header.querySelectorAll('a[href], button:not([disabled])');
      var out = [];
      each(all, function (el) {
        if (el.closest('[hidden]')) return;
        if (el.offsetParent === null) return;
        out.push(el);
      });
      return out;
    }

    function onKeydown(event) {
      if (event.key === 'Escape' || event.key === 'Esc') {
        event.preventDefault();
        close(true);
        return;
      }
      if (event.key !== 'Tab') return;
      var items = focusable();
      if (!items.length) return;
      var first = items[0];
      var last = items[items.length - 1];
      if (event.shiftKey && doc.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && doc.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }

    function open() {
      openedBy = doc.activeElement;
      sheet.hidden = false;
      toggle.setAttribute('aria-expanded', 'true');
      toggle.setAttribute('aria-label', 'Close menu');
      header.classList.add('is-open');
      doc.body.classList.add('menu-open');
      doc.addEventListener('keydown', onKeydown);
      var first = sheet.querySelector('a[href], button:not([disabled])');
      if (first) first.focus();
    }

    function close(restore) {
      if (sheet.hidden) return;
      sheet.hidden = true;
      toggle.setAttribute('aria-expanded', 'false');
      toggle.setAttribute('aria-label', 'Open menu');
      header.classList.remove('is-open');
      doc.body.classList.remove('menu-open');
      doc.removeEventListener('keydown', onKeydown);
      if (restore) {
        var target = openedBy && openedBy.focus ? openedBy : toggle;
        target.focus({ preventScroll: true });
      }
    }

    toggle.addEventListener('click', function () {
      if (toggle.getAttribute('aria-expanded') === 'true') close(true);
      else open();
    });

    sheet.addEventListener('click', function (event) {
      if (event.target.closest('a')) close(true);
    });

    window.addEventListener('resize', function () {
      if (window.innerWidth >= 900) close(false);
    });
  }

  function initCopy() {
    each(doc.querySelectorAll('[data-copy]'), function (button) {
      var label = button.querySelector('.copy-label');
      var timer = null;

      function mark(copied) {
        if (!copied) return;
        button.classList.add('is-copied');
        if (label) label.textContent = 'Copied';
        window.clearTimeout(timer);
        timer = window.setTimeout(function () {
          button.classList.remove('is-copied');
          if (label) label.textContent = 'Copy';
        }, 1600);
      }

      function fallback(text) {
        var area = doc.createElement('textarea');
        area.className = 'copy-area';
        area.value = text;
        area.setAttribute('readonly', '');
        area.setAttribute('aria-hidden', 'true');
        area.setAttribute('tabindex', '-1');
        doc.body.appendChild(area);
        area.select();
        area.setSelectionRange(0, area.value.length);
        var ok = false;
        try { ok = doc.execCommand('copy'); } catch (error) { ok = false; }
        doc.body.removeChild(area);
        mark(ok);
      }

      button.addEventListener('click', function () {
        var text = button.getAttribute('data-copy') || '';
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(text).then(function () {
            mark(true);
          }, function () {
            fallback(text);
          });
        } else {
          fallback(text);
        }
      });
    });
  }

  function initReveal() {
    var items = doc.querySelectorAll('[data-reveal]');
    if (!items.length) return;
    var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduce || !('IntersectionObserver' in window)) {
      each(items, function (el) { el.classList.add('is-in'); });
      return;
    }
    var observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add('is-in');
          observer.unobserve(entry.target);
        }
      });
    }, { rootMargin: '0px 0px -6% 0px', threshold: 0.08 });
    each(items, function (el) { observer.observe(el); });
  }

  function initStage() {
    var stage = doc.querySelector('[data-stage]');
    if (!stage || !('IntersectionObserver' in window)) return;
    var inView = true;
    function sync() {
      stage.classList.toggle('is-paused', !inView || doc.hidden);
    }
    var observer = new IntersectionObserver(function (entries) {
      inView = entries[0].isIntersecting;
      sync();
    }, { threshold: 0.12 });
    observer.observe(stage);
    doc.addEventListener('visibilitychange', sync);
  }

  function initDetails() {
    each(doc.querySelectorAll('details.faq-item, details.install-help'), function (details) {
      var summary = details.querySelector('summary');
      if (!summary) return;
      var timer = null;

      summary.addEventListener('click', function (event) {
        if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;

        if (details.classList.contains('is-closing')) {
          event.preventDefault();
          window.clearTimeout(timer);
          details.classList.remove('is-closing');
          return;
        }
        if (!details.open) return;

        event.preventDefault();
        details.classList.add('is-closing');
        window.clearTimeout(timer);
        timer = window.setTimeout(function () {
          details.open = false;
          details.classList.remove('is-closing');
        }, 230);
      });
    });
  }

  /* Keep anchor jumps exact while below-fold sections use content-visibility. */
  function initAnchors() {
    var sections = doc.querySelectorAll('.section');
    if (!sections.length) return;
    var header = doc.querySelector('[data-header]');
    var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    function targetFromHash(hash) {
      if (!hash || hash.length < 2) return null;
      var id;
      try { id = decodeURIComponent(hash.slice(1)); } catch (error) { id = hash.slice(1); }
      return doc.getElementById(id);
    }

    function revealFor(target) {
      var owner = target.closest ? target.closest('.section') : null;
      if (!owner) return;
      for (var i = 0; i < sections.length; i += 1) {
        sections[i].classList.add('is-laid-out');
        if (sections[i] === owner) break;
      }
    }

    function offsetTop() {
      return (header ? header.offsetHeight : 0) + 24;
    }

    function scrollToTarget(target, smooth) {
      if (!target) return;
      revealFor(target);
      var top = target.getBoundingClientRect().top + (window.scrollY || window.pageYOffset || 0) - offsetTop();
      var scrollBehavior = smooth && !reduce ? 'smooth' : 'instant';
      try {
        window.scrollTo({ top: Math.max(0, top), behavior: scrollBehavior });
      } catch (error) {
        window.scrollTo(0, Math.max(0, top));
      }
    }

    doc.addEventListener('click', function (event) {
      if (event.defaultPrevented || (event.button !== undefined && event.button !== 0) || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      var link = event.target.closest ? event.target.closest('a[href]') : null;
      if (!link || link.classList.contains('skip-link')) return;
      var href = link.getAttribute('href');
      if (!href || href.charAt(0) !== '#' || href.length < 2) return;
      var target = targetFromHash(href);
      if (!target) return;
      event.preventDefault();
      if (window.history && window.history.pushState) window.history.pushState(null, '', href);
      else window.location.hash = href;
      scrollToTarget(target, true);
    });

    var initial = targetFromHash(window.location.hash);
    if (initial) {
      revealFor(initial);
      var settle = function () {
        scrollToTarget(initial, false);
        if (doc.fonts && doc.fonts.ready && doc.fonts.ready.then) {
          var expected = window.scrollY;
          doc.fonts.ready.then(function () {
            if (Math.abs(window.scrollY - expected) < 2) scrollToTarget(initial, false);
          });
        }
      };
      if (window.requestAnimationFrame) {
        window.requestAnimationFrame(function () {
          window.requestAnimationFrame(settle);
        });
      } else {
        settle();
      }
    }

    window.addEventListener('hashchange', function () {
      var target = targetFromHash(window.location.hash);
      if (!target) return;
      revealFor(target);
      scrollToTarget(target, false);
    });
  }

  root.classList.add('js');
  try { initContact(); } catch (error) {}
  try { initHeader(); } catch (error) {}
  try { initCopy(); } catch (error) {}
  try { initReveal(); } catch (error) {}
  try { initStage(); } catch (error) {}
  try { initDetails(); } catch (error) {}
  try { initAnchors(); } catch (error) {}
}());
