/* Runs before first paint so intro styles never flash on a JS-enabled browser. */
(function () {
  'use strict';
  var root = document.documentElement, seen = false;
  root.classList.add('js');
  try {
    seen = !!window.sessionStorage.getItem('od-intro');
    if (!seen) window.sessionStorage.setItem('od-intro', '1');
  } catch (error) {}
  if (seen) root.classList.add('ready');
  window.setTimeout(function () { root.classList.add('ready'); }, 1500);
}());
