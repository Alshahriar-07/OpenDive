/* Opendive website â€” one small, dependency-free script. */
(function () {
	'use strict';

	/* Single source for the legal contact address. Replace the placeholder before launch. */
	var CONTACT_EMAIL = 'CONTACT_EMAIL';

	var doc = document;
	var root = doc.documentElement;

	function each(list, fn) {
		Array.prototype.forEach.call(list, fn);
	}

	function reduceMotion() {
		return !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
	}

	function initContact() {
		each(doc.querySelectorAll('[data-contact-email]'), function (el) {
			el.textContent = CONTACT_EMAIL;
			if (el.tagName === 'A') el.setAttribute('href', 'mailto:' + CONTACT_EMAIL);
		});
	}

	function initIntro() {
		each(doc.querySelectorAll('[data-i]'), function (el) {
			el.style.setProperty('--n', el.getAttribute('data-i'));
		});
		var ready = function () { root.classList.add('ready'); };
		var fonts = doc.fonts && doc.fonts.ready ? doc.fonts.ready : null;
		if (fonts && fonts.then) {
			fonts.then(function () {
				if (window.requestAnimationFrame) window.requestAnimationFrame(ready);
				else ready();
			});
		} else if (window.requestAnimationFrame) {
			window.requestAnimationFrame(ready);
		} else {
			ready();
		}
		window.setTimeout(ready, 1500);
	}

	function initHeader() {
		var toggle = doc.querySelector('.menu-toggle');
		var sheet = doc.getElementById('nav-sheet');
		if (!toggle || !sheet) return;

		var header = doc.querySelector('[data-header]');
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
			if (header) header.classList.add('is-open');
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
			if (header) header.classList.remove('is-open');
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

	function initScrollFX() {
		var bar = doc.getElementById('progress');
		var header = doc.querySelector('[data-header]');
		if (!bar && !header) return;
		var busy = false;

		function update() {
			var y = window.scrollY || window.pageYOffset || 0;
			if (bar) {
				var h = doc.documentElement;
				var max = Math.max(1, h.scrollHeight - window.innerHeight);
				bar.style.transform = 'scaleX(' + Math.min(1, Math.max(0, y / max)) + ')';
			}
			if (header) {
				header.classList.toggle('stuck', y > 8);
				header.classList.toggle('is-scrolled', y > 8);
			}
			busy = false;
		}

		function onScroll() {
			if (busy) return;
			busy = true;
			if (window.requestAnimationFrame) window.requestAnimationFrame(update);
			else update();
		}

		window.addEventListener('scroll', onScroll, { passive: true });
		window.addEventListener('resize', onScroll);
		update();
	}

	function initCopy() {
		each(doc.querySelectorAll('[data-copy]'), function (button) {
			var label = button.querySelector('.copy-label') || button.querySelector('span');
			var original = label ? label.textContent : 'Copy';
			var timer = null;

			function mark(copied) {
				if (!copied) return;
				button.classList.add('is-copied', 'ok');
				if (label) label.textContent = 'Copied';
				window.clearTimeout(timer);
				timer = window.setTimeout(function () {
					button.classList.remove('is-copied', 'ok');
					if (label) label.textContent = original;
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
				mark(true);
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
		var items = [];
		function add(el) {
			if (items.indexOf(el) === -1) items.push(el);
		}
		each(doc.querySelectorAll('.reveal'), add);
		each(doc.querySelectorAll('[data-stagger]'), function (parent) {
			each(parent.children, function (child, i) {
				child.classList.add('reveal');
				child.style.setProperty('--d', String(i));
				add(child);
			});
		});
		if (!items.length) return;

		if (reduceMotion() || !('IntersectionObserver' in window)) {
			each(items, function (el) { el.classList.add('in'); });
			return;
		}

		var io = new IntersectionObserver(function (entries) {
			entries.forEach(function (entry) {
				if (entry.isIntersecting) {
					entry.target.classList.add('in');
					io.unobserve(entry.target);
				}
			});
		}, { rootMargin: '0px 0px -10% 0px', threshold: 0.12 });
		each(items, function (el) { io.observe(el); });
	}

	function initCreatorImage() {
		var avatar = doc.getElementById('creator-avatar');
		var photo = doc.getElementById('creator-photo');
		if (!avatar || !photo) return;
		function failed() { avatar.classList.add('is-fallback'); }
		photo.addEventListener('error', failed);
		if (photo.complete && photo.naturalWidth === 0) failed();
	}

	function initTerm() {
		var tc = doc.getElementById('tcmd');
		var box = doc.querySelector('.term');
		if (!tc || !box || reduceMotion()) return;
		var full = tc.getAttribute('data-text') || tc.textContent;
		if (!('IntersectionObserver' in window)) return;
		tc.textContent = '';
		var started = false;
		var io = new IntersectionObserver(function (entries, observer) {
			if (!entries[0].isIntersecting || started) return;
			started = true;
			observer.disconnect();
			var i = 0;
			var tick = function () {
				i += 1;
				tc.textContent = full.slice(0, i);
				if (i < full.length) window.setTimeout(tick, 28 + Math.random() * 34);
			};
			window.setTimeout(tick, 900);
		}, { threshold: 0.6 });
		io.observe(box);
	}

	function initNavCurrent() {
		var links = Array.prototype.slice.call(doc.querySelectorAll('.nav-links a[href^="#"]'));
		if (!links.length || !('IntersectionObserver' in window)) return;
		var sections = [];
		each(links, function (link) {
			var id = link.getAttribute('href').slice(1);
			var sec = doc.getElementById(id);
			if (sec) sections.push(sec);
		});
		if (!sections.length) return;
		var io = new IntersectionObserver(function (entries) {
			entries.forEach(function (entry) {
				if (!entry.isIntersecting) return;
				each(links, function (link) {
					if (link.getAttribute('href') === '#' + entry.target.id) link.setAttribute('aria-current', 'true');
					else link.removeAttribute('aria-current');
				});
			});
		}, { rootMargin: '-45% 0px -50% 0px' });
		each(sections, function (sec) { io.observe(sec); });
	}

		function initThumbs() {
			each(doc.querySelectorAll('img[data-thumb]'), function (img) {
				function failed() {
					var thumb = img.closest('.yt-thumb, .yt-sthumb, .yt-player');
					if (thumb) thumb.classList.add('thumb-failed');
				}
				img.addEventListener('error', failed);
				if (img.complete && img.naturalWidth === 0) failed();
			});
		}

		function initDemo() {
			var demo = doc.getElementById('demo');
			if (!demo) return;
			function $(id) { return doc.getElementById(id); }
			var desk = $('desk'), isl = $('isl'), cur = $('cur'), pause = $('demo-pause');
			if (!desk || !isl || !cur) return;

			var token = 0, running = false, manualPause = false, visible = false;

			function sleep(ms, t) {
				return new Promise(function (resolve, reject) {
					window.setTimeout(function () { if (t === token) resolve(); else reject('stop'); }, ms);
				});
			}

			function island(state, title, step) {
				isl.setAttribute('data-s', state);
				if (title) {
					var it = $('it'), is = $('is');
					if (it) it.textContent = title;
					if (is) is.textContent = step;
				}
			}

			function setStep(n, title) {
				island('work', title, 'Step ' + n + ' of 7');
				var ring = $('iring');
				if (ring) ring.style.setProperty('--p', String(Math.round(n / 7 * 100)));
			}

			async function type(el, txt, t, sp) {
				if (!el) return;
				el.textContent = '';
				el.classList.add('typing');
				for (var i = 0; i < txt.length; i += 1) {
					el.textContent += txt.charAt(i);
					await sleep(sp, t);
				}
				el.classList.remove('typing');
			}

			function move(el, dx, dy) {
				if (!el) return;
				dx = dx || 0;
				dy = dy || 0;
				var d = desk.getBoundingClientRect();
				var r = el.getBoundingClientRect();
				cur.style.transform = 'translate(' + (r.left - d.left + r.width / 2 + dx) + 'px,' + (r.top - d.top + r.height / 2 + dy) + 'px)';
			}

			async function tap(t) {
				cur.classList.add('tap');
				await sleep(160, t);
				cur.classList.remove('tap');
			}

			var fields = ['url', 'mto', 'msub', 'mbody'];

			function reset() {
			each(['wb', 'wf', 'wm'], function (id) { var el = $(id); if (el) el.classList.remove('on', 'results', 'is-watch', 'sent', 'in-folder', 'min'); });
			var player = $('player'), url = $('url'), toast = $('toast'), cmd = $('cmd'), ring = $('iring');
			if (player) player.classList.remove('play');
			if (url) { url.textContent = 'youtube.com/results?search_query=windows+11+tips'; url.classList.remove('sel'); }
			if (toast) toast.classList.remove('on');
			if (cmd) cmd.classList.remove('on');
			if (ring) ring.style.setProperty('--p', '0');
			each(['tb', 'te', 'tm', 'exfolder'], function (id) { var el = $(id); if (el) el.classList.remove('run', 'active', 'hover', 'selected'); });
			each(fields, function (id) {
				var el = $(id);
				if (el) { el.textContent = ''; el.classList.remove('typing', 'sel'); }
			});
			var excount = $('excount'); if (excount) excount.textContent = '3 items';
			cur.classList.remove('on', 'tap');
			island('idle');
			var d = desk.getBoundingClientRect();
			cur.style.transform = 'translate(' + (d.width * 0.8) + 'px,' + (d.height * 0.9) + 'px)';
		}

		function showFinal() {
			reset();
			var wb = $('wb'), wf = $('wf'), wm = $('wm'), player = $('player'), url = $('url');
			if (wb) wb.classList.add('on', 'is-watch');
			if (wf) wf.classList.add('on', 'in-folder', 'min');
			if (wm) wm.classList.add('on', 'sent');
			if (player) player.classList.add('play');
			if (url) url.textContent = 'youtube.com/watch?v=sLOjYaYUaQc';
			var ptime = $('ptime'); if (ptime) ptime.textContent = '3:58 / 11:22';
			var mto = $('mto'), msub = $('msub'), mbody = $('mbody');
			if (mto) mto.textContent = 'sam@example.com';
			if (msub) msub.textContent = 'Windows 11 tips video';
			if (mbody) mbody.textContent = 'Hi Sam, here is the video: youtube.com/watch?v=sLOjYaYUaQc';
			each(['tb', 'te', 'tm'], function (id) { var el = $(id); if (el) el.classList.add('run', 'active'); });
			island('done');
			var ring = $('iring'); if (ring) ring.style.setProperty('--p', '100');
		}

		async function play(t) {
			reset();
			await sleep(900, t);
			island('listen');
			var cmd = $('cmd'); if (cmd) cmd.classList.add('on');
			await sleep(1500, t);
			if (cmd) cmd.classList.remove('on');

			// 1. Opening the browser
			setStep(1, 'Opening the browser');
			cur.classList.add('on');
			move($('tb'));
			await sleep(850, t);
			await tap(t);
			var wb = $('wb'), tb = $('tb');
			if (wb) wb.classList.add('on');
			if (tb) tb.classList.add('run', 'active');
			await sleep(650, t);

			// 2. Searching YouTube
			setStep(2, 'Searching YouTube');
			move($('url'));
			await sleep(650, t);
			await tap(t);
			var url = $('url');
			if (url) {
				url.textContent = '';
				await type(url, 'youtube.com/results?search_query=windows+11+tips', t, 28);
			}
			if (wb) wb.classList.add('results');
			var btitle = $('btitle'); if (btitle) btitle.textContent = 'Windows 11 tips â€” YouTube';
			await sleep(900, t);

			// 3. Playing the video
			setStep(3, 'Playing the video');
			move($('resfirst'));
			await sleep(650, t);
			await tap(t);
			if (wb) wb.classList.remove('results'); wb.classList.add('is-watch');
			if (url) url.textContent = 'youtube.com/watch?v=sLOjYaYUaQc';
			if (btitle) btitle.textContent = 'Windows 11 Tips & Tricks - YouTube';
			await sleep(550, t);
			move($('player'));
			await sleep(650, t);
			await tap(t);
			var player = $('player'), ptime = $('ptime');
			if (player) player.classList.add('play');
			if (ptime) ptime.textContent = '3:58 / 11:22';
			await sleep(1500, t);

			// 4. Copying the link
			setStep(4, 'Copying the link');
			move($('bar'), 20, 0);
			await sleep(650, t);
			await tap(t);
			var bar = $('bar'); if (bar) bar.classList.add('sel');
			var toast = $('toast'); if (toast) toast.classList.add('on');
			await sleep(850, t);
			if (toast) toast.classList.remove('on');
			await sleep(350, t);

			// 5. Saving the link in Documents
			setStep(5, 'Saving it in Documents');
			move($('te'));
			await sleep(650, t);
			await tap(t);
			var wf = $('wf'), te = $('te');
			if (wf) wf.classList.add('on');
			if (te) te.classList.add('run', 'active');
			await sleep(700, t);
			var exfolder = $('exfolder');
			move(exfolder);
			await sleep(450, t);
			if (exfolder) exfolder.classList.add('hover');
			await tap(t);
			if (wf) wf.classList.add('in-folder');
			if (exfolder) exfolder.classList.remove('hover'); exfolder.classList.add('selected');
			var excount = $('excount'); if (excount) excount.textContent = '3 items';
			await sleep(900, t);

			// 6. Writing the email
			setStep(6, 'Writing the email');
			move($('tm'));
			await sleep(650, t);
			await tap(t);
			var wm = $('wm'), tm = $('tm');
			if (wf) wf.classList.add('min');
			if (wm) wm.classList.add('on');
			if (tm) tm.classList.add('run', 'active');
			await sleep(650, t);
			move($('mto')); await sleep(350, t);
			await type($('mto'), 'sam@example.com', t, 38);
			move($('msub')); await sleep(350, t);
			await type($('msub'), 'Windows 11 tips video', t, 34);
			move($('mbody')); await sleep(350, t);
			await type($('mbody'), 'Hi Sam, here is the video: youtube.com/watch?v=sLOjYaYUaQc', t, 24);

			// 7. Sending the email
			setStep(7, 'Sending the email');
			move($('send')); await sleep(700, t);
			await tap(t);
			if (wm) wm.classList.add('sent');
			island('done');
			var ring = $('iring'); if (ring) ring.style.setProperty('--p', '100');
			await sleep(3000, t);
		}

		function start() {
			if (running) return;
			running = true;
			var t = ++token;
			(async function () {
				try { while (true) await play(t); }
				catch (error) {}
				finally { if (t === token) running = false; }
			})();
		}

		function stop() {
			running = false;
			token += 1;
		}

		function sync() {
			if (visible && !manualPause && !doc.hidden) start();
			else stop();
		}

		if (reduceMotion()) {
			showFinal();
			return;
		}

		if ('IntersectionObserver' in window) {
			var io = new IntersectionObserver(function (entries) {
				visible = entries[0].isIntersecting;
				sync();
			}, { threshold: 0.12 });
			io.observe(demo);
		} else {
			visible = true;
			sync();
		}
		doc.addEventListener('visibilitychange', sync);

		if (pause) {
			pause.addEventListener('click', function () {
				var on = pause.getAttribute('aria-pressed') === 'true';
				pause.setAttribute('aria-pressed', String(!on));
				pause.textContent = on ? 'Pause demo' : 'Play demo';
				pause.setAttribute('aria-label', on ? 'Pause demo animation' : 'Play demo animation');
				manualPause = !on;
				sync();
			});
		}
		}

	function initDetails() {
		each(doc.querySelectorAll('details.faq-item'), function (details) {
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
		var reduce = reduceMotion();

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

	try { initIntro(); } catch (error) {}
	try { initContact(); } catch (error) {}
	try { initHeader(); } catch (error) {}
	try { initScrollFX(); } catch (error) {}
	try { initCopy(); } catch (error) {}
	try { initReveal(); } catch (error) {}
	try { initTerm(); } catch (error) {}
	try { initCreatorImage(); } catch (error) {}
	try { initNavCurrent(); } catch (error) {}
	try { initThumbs(); } catch (error) {}
	try { initDemo(); } catch (error) {}
	try { initDetails(); } catch (error) {}
	try { initAnchors(); } catch (error) {}
}());
