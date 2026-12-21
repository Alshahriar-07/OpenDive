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

  var stage = document.querySelector('.desktop-stage');
  if (stage && 'IntersectionObserver' in window) {
    var observer = new IntersectionObserver(function (entries) {
      stage.classList.toggle('paused', !entries[0].isIntersecting);
    }, { threshold: 0.15 });
    observer.observe(stage);
  }
}());
