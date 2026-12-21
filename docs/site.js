(function () {
  'use strict';

  var header = document.querySelector('[data-header]');
  var toggle = document.querySelector('.menu-toggle');
  var mobileNav = document.querySelector('.mobile-nav');

  if (toggle && header && mobileNav) {
    toggle.addEventListener('click', function () {
      var open = mobileNav.classList.toggle('open');
      toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
      toggle.setAttribute('aria-label', open ? 'Close menu' : 'Open menu');
    });

    mobileNav.addEventListener('click', function (event) {
      if (event.target.closest('a')) {
        mobileNav.classList.remove('open');
        toggle.setAttribute('aria-expanded', 'false');
        toggle.setAttribute('aria-label', 'Open menu');
      }
    });

    window.addEventListener('resize', function () {
      if (window.innerWidth > 900) {
        mobileNav.classList.remove('open');
        toggle.setAttribute('aria-expanded', 'false');
      }
    });
  }

  function fallbackCopy(text, button) {
    var area = document.createElement('textarea');
    area.value = text;
    area.setAttribute('readonly', '');
    area.style.position = 'fixed';
    area.style.left = '-9999px';
    document.body.appendChild(area);
    area.select();
    try { document.execCommand('copy'); markCopied(button); } catch (error) {}
    document.body.removeChild(area);
  }

  function markCopied(button) {
    var label = button.textContent;
    button.textContent = 'Copied';
    window.setTimeout(function () { button.textContent = label; }, 1600);
  }

  document.querySelectorAll('[data-copy]').forEach(function (button) {
    button.addEventListener('click', function () {
      var text = button.getAttribute('data-copy') || '';
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(function () { markCopied(button); }, function () { fallbackCopy(text, button); });
      } else {
        fallbackCopy(text, button);
      }
    });
  });

  var stage = document.querySelector('.desktop-stage');
  if (stage && 'IntersectionObserver' in window) {
    var observer = new IntersectionObserver(function (entries) {
      stage.classList.toggle('paused', !entries[0].isIntersecting);
    }, { threshold: 0.15 });
    observer.observe(stage);
  }
}());
