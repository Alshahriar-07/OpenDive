/* ==========================================================================
   OpenDive — shared site interactions + interactive product stage
   No dependencies. Transform/opacity motion. Respects prefers-reduced-motion.
   ========================================================================== */
(function () {
  'use strict';

  var reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var $ = function (sel, root) { return (root || document).querySelector(sel); };
  var $$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };

  /* Header scroll state ---------------------------------------------------- */
  var header = $('[data-header]');
  if (header) {
    var onScroll = function () {
      header.classList.toggle('is-scrolled', window.scrollY > 8);
    };
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
  }

  /* Mobile navigation ------------------------------------------------------ */
  var menuToggle = $('[data-menu-toggle]');
  var mobileNav = $('[data-mobile-nav]');
  if (menuToggle && header) {
    var setNav = function (open) {
      header.classList.toggle('nav-open', open);
      menuToggle.setAttribute('aria-expanded', open ? 'true' : 'false');
      menuToggle.setAttribute('aria-label', open ? 'Close menu' : 'Open menu');
    };
    var closeNav = function () { setNav(false); };
    menuToggle.addEventListener('click', function () {
      setNav(!header.classList.contains('nav-open'));
    });
    if (mobileNav) {
      mobileNav.addEventListener('click', function (e) {
        if (e.target.closest('a')) closeNav();
      });
    }
    document.addEventListener('click', function (e) {
      if (header.classList.contains('nav-open') && !header.contains(e.target)) closeNav();
    });
    window.addEventListener('resize', function () {
      if (window.innerWidth > 960) closeNav();
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && header.classList.contains('nav-open')) closeNav();
    });
  }

  /* Scroll reveals --------------------------------------------------------- */
  var revealEls = $$('[data-reveal]');
  if (revealEls.length && 'IntersectionObserver' in window && !reduceMotion) {
    document.documentElement.classList.add('reveal-ready');
    var revealObserver = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add('is-visible');
          revealObserver.unobserve(entry.target);
        }
      });
    }, { rootMargin: '0px 0px -8% 0px', threshold: 0.08 });
    revealEls.forEach(function (el) { revealObserver.observe(el); });
  }

  /* Generic tabs (modes, providers, install) ------------------------------- */
  function initTabs(rootSel, tabAttr, panelAttr, onChange) {
    $$(rootSel).forEach(function (root) {
      var tabs = $$('[' + tabAttr + ']', root);
      var scope = root.closest('.mode-layout, .models-layout') || root;
      var panels = $$('[' + panelAttr + ']', scope);
      if (!tabs.length) return;
      var activate = function (value, focus) {
        tabs.forEach(function (tab) {
          var active = tab.getAttribute(tabAttr) === value;
          tab.classList.toggle('is-active', active);
          tab.setAttribute('aria-selected', active ? 'true' : 'false');
          tab.setAttribute('tabindex', active ? '0' : '-1');
          if (active && focus) tab.focus();
        });
        panels.forEach(function (panel) {
          var active = panel.getAttribute(panelAttr) === value;
          panel.classList.toggle('is-active', active);
          if (active) panel.removeAttribute('hidden');
          else panel.setAttribute('hidden', '');
        });
        if (onChange) onChange(value);
      };
      tabs.forEach(function (tab, index) {
        tab.addEventListener('click', function () { activate(tab.getAttribute(tabAttr), false); });
        tab.addEventListener('keydown', function (e) {
          var next = null;
          if (e.key === 'ArrowRight' || e.key === 'ArrowDown') next = (index + 1) % tabs.length;
          else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') next = (index - 1 + tabs.length) % tabs.length;
          else if (e.key === 'Home') next = 0;
          else if (e.key === 'End') next = tabs.length - 1;
          if (next !== null) {
            e.preventDefault();
            activate(tabs[next].getAttribute(tabAttr), true);
          }
        });
      });
    });
  }
  initTabs('[data-mode-tabs]', 'data-mode-tab', 'data-mode-panel');
  initTabs('[data-provider-tabs]', 'data-provider-tab', 'data-provider-panel');
  initTabs('[data-install-tabs]', 'data-install-tab', 'data-install-panel');

  /* Copy buttons ----------------------------------------------------------- */
  $$('[data-copy-target]').forEach(function (btn) {
    var label = btn.textContent;
    var timer = null;
    btn.addEventListener('click', function () {
      var target = document.getElementById(btn.getAttribute('data-copy-target'));
      if (!target) return;
      var text = target.innerText.replace(/\s+$/g, '');
      var done = function () {
        btn.textContent = 'Copied';
        btn.classList.add('is-copied');
        clearTimeout(timer);
        timer = setTimeout(function () {
          btn.textContent = label;
          btn.classList.remove('is-copied');
        }, 1800);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done, function () { fallbackCopy(text, done); });
      } else {
        fallbackCopy(text, done);
      }
    });
  });
  function fallbackCopy(text, done) {
    var area = document.createElement('textarea');
    area.value = text;
    area.setAttribute('readonly', '');
    area.style.position = 'fixed';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    try { document.execCommand('copy'); done(); } catch (err) { /* no-op */ }
    document.body.removeChild(area);
  }

  /* Interactive product stage ---------------------------------------------- */
  var stage = $('[data-demo]');
  if (stage) initDemo(stage);

  function initDemo(stage) {
    var viewport = $('[data-viewport]', stage);
    var companion = $('[data-companion]', stage);
    var pointer = $('[data-agent-pointer]', stage);
    var guideMark = $('[data-guide-mark]', stage);
    var guideLabel = $('[data-guide-label]', stage);
    var confirmPill = $('[data-confirm]', stage);
    var confirmTitle = $('[data-confirm-title]', stage);
    var confirmDetail = $('[data-confirm-detail]', stage);
    var confirmSend = $('[data-confirm-send]', stage);
    var confirmCancel = $('[data-confirm-cancel]', stage);
    var timerBar = $('.confirm-timer i', stage);
    var banner = $('[data-stage-banner]', stage);
    var composerText = $('[data-composer-text]', stage);
    var preview = $('[data-attachment-preview]', stage);
    var sentReply = $('[data-sent-reply]', stage);
    var sentText = $('[data-sent-text]', stage);
    var recent = $('[data-od-recent]', stage);
    var recentText = $('.od-recent-empty', recent);
    var answerBox = $('[data-od-answer]', stage);
    var answerText = $('[data-od-answer-text]', stage);
    var nowBox = $('[data-od-now]', stage);
    var stepsBox = $('[data-od-steps]', stage);
    var stepCount = $('[data-od-step-count]', stage);
    var readout = $('[data-readout]', stage);
    var statusEl = $('[data-od-status]', stage);
    var askEl = $('[data-od-ask]', stage);
    var modeNote = $('[data-od-mode-note]', stage);
    var footLeft = $('[data-od-foot-left]', stage);
    var segs = $$('[data-seg]', stage);
    var modeHint = $('[data-stage-mode-hint]', stage);
    var live = $('[data-demo-live]');

    var taskTabs = $$('button[data-task]', stage.closest('.stage-wrap') || document);
    var modeBtns = $$('button[data-mode]', stage.closest('.stage-wrap') || document);
    var replayBtn = $('[data-demo-replay]', stage.closest('.stage-wrap') || document);

    var MODES = {
      'dry-run': {
        label: 'Dry-run', status: 'Working', note: 'Plans the input and shows where it would go. Nothing is clicked or typed.',
        hint: 'Dry-run: plans only, nothing is posted'
      },
      background: {
        label: 'Background', status: 'Working', note: 'Acts in your apps while you keep working. Your pointer stays put.',
        hint: 'Background: pointer stays with you'
      },
      drive: {
        label: 'Drive', status: 'Working', note: 'Uses your real pointer and keyboard. Touch the mouse to take over.',
        hint: 'Drive: uses your real mouse and keyboard'
      },
      guide: {
        label: 'Guide', status: 'Guide', note: 'Explains and points. You keep the mouse; it never clicks or types.',
        hint: 'Guide: points and explains, you stay in control'
      }
    };

    var TASKS = {
      reply: {
        ask: 'Reply to Maya and send the launch review.',
        steps: [
          { title: 'Click Reply', cmd: 'click "Reply"', target: 'reply-trigger', kind: 'reply' },
          { title: 'Write the reply', cmd: 'type "Thanks Maya — reviewed. Ship it."', target: 'composer', kind: 'type' },
          { title: 'Send the message', cmd: 'click "Send"', target: 'send', kind: 'send' }
        ],
        replyText: 'Thanks Maya — the attachment looks right. Ship it for the 18th.',
        confirmTitle: 'Send this message?',
        confirmDetail: 'OpenDive will send 1 reply to Maya Chen.',
        completeBanner: 'Sent. The safety gate asked before anything left.',
        recent: 'Sent 1 reply to Maya Chen.',
        dryRecent: 'Planned 3 steps for the reply. Nothing was clicked or typed.',
        cancelRecent: 'Canceled before sending. No message was sent.',
        guideTarget: 'reply-trigger',
        guideLabel: 'Reply',
        guideAnswer: 'Open Maya’s message and choose Reply. Write your confirmation in the composer, then press Send. OpenDive always asks before it sends a message.'
      },
      attachment: {
        ask: 'Open the attachment from Maya.',
        steps: [
          { title: 'Find the attachment', cmd: 'click "launch-review.pdf"', target: 'attachment', kind: 'attachment' },
          { title: 'Open the preview', cmd: 'click "Open"', target: 'attachment', kind: 'preview' }
        ],
        completeBanner: 'Preview opened. Nothing was changed.',
        recent: 'Opened launch-review.pdf in preview.',
        dryRecent: 'Planned 2 steps to open launch-review.pdf. Nothing was clicked.',
        cancelRecent: 'Stopped before opening the attachment.',
        guideTarget: 'attachment',
        guideLabel: 'Attachment',
        guideAnswer: 'Maya attached launch-review.pdf (2 pages, 184 KB). Choose Open on the attachment card to preview it. It is safe to open; nothing is edited or sent.'
      },
      summary: {
        ask: 'Summarize this thread.',
        steps: [
          { title: 'Read the open thread', cmd: 'observe "Launch review — final copy"', target: 'thread', kind: 'read' }
        ],
        answer: 'Maya moved the launch to 18 December and tightened the opening. She wants you to check launch-review.pdf (2 pages) before it goes to the team. Nothing has been sent yet.',
        completeBanner: 'Answer ready in the popover. Nothing was changed.',
        recent: 'Summarized 2 messages. No changes made.',
        dryRecent: 'Planned 1 read step. Nothing was clicked or typed.',
        cancelRecent: 'Stopped before the summary was ready.',
        guideTarget: 'thread',
        guideLabel: 'Thread',
        guideAnswer: 'Maya moved the launch to 18 December and tightened the opening. Read her message, then open launch-review.pdf to check the two pages before sending it to the team.'
      }
    };

    var state = {
      task: stage.getAttribute('data-task') || 'reply',
      mode: stage.getAttribute('data-mode') || 'background',
      runId: 0,
      status: 'idle',
      timers: [],
      confirmTimer: null,
      lastEsc: 0,
      escHintTimer: null,
      currentTarget: null,
      autoplayed: false
    };

    /* Helpers -------------------------------------------------------------- */
    function labelForMode(mode) { return (MODES[mode] || MODES.background).label; }

    function later(fn, ms, runId) {
      var id = setTimeout(function () {
        if (runId === undefined || runId === state.runId) fn();
      }, reduceMotion ? Math.min(ms, 40) : ms);
      state.timers.push(id);
      return id;
    }

    function clearRunTimers() {
      state.timers.forEach(clearTimeout);
      state.timers = [];
      clearTimeout(state.confirmTimer);
      state.confirmTimer = null;
    }

    function setBanner(text) {
      if (!text) {
        banner.hidden = true;
        banner.textContent = '';
        return;
      }
      banner.textContent = text;
      banner.hidden = false;
    }

    function announce(text) {
      if (live) {
        live.textContent = '';
        setTimeout(function () { live.textContent = text; }, 30);
      }
    }

    function setStatus(text, statusText) {
      if (statusEl && statusText) statusEl.textContent = statusText;
      if (footLeft && text) footLeft.textContent = text;
    }

    function targetEl(name) {
      var el = null;
      if (name === 'composer') {
        el = stage.getAttribute('data-composer') === 'open' ? $('[data-target="composer"]', stage) : null;
        if (!el) el = $('[data-reply-trigger]', stage);
      } else if (name === 'reply-trigger') {
        el = $('[data-reply-trigger]', stage);
        if (el && stage.getAttribute('data-composer') === 'open') el = $('[data-target="composer"]', stage);
      } else if (name === 'send') {
        el = stage.getAttribute('data-composer') === 'open' ? $('[data-target="send"]', stage) : $('[data-reply-trigger]', stage);
      } else if (name === 'attachment') {
        el = $('[data-target="attachment"]', stage);
      } else if (name === 'thread') {
        el = $('[data-target="thread"]', stage);
      }
      if (!el || !el.getClientRects().length) el = $('[data-target="thread"]', stage) || viewport;
      return el;
    }

    function clearHighlights() {
      $$('.is-target, .is-guide-target', stage).forEach(function (el) {
        el.classList.remove('is-target', 'is-guide-target');
      });
    }

    function placeAt(name, opts) {
      opts = opts || {};
      var el = targetEl(name);
      var vp = viewport.getBoundingClientRect();
      var r = el.getBoundingClientRect();
      var x = r.left - vp.left;
      var y = r.top - vp.top;
      var w = r.width;
      var h = r.height;
      state.currentTarget = name;
      var maxX = Math.max(8, vp.width - 54);
      var maxY = Math.max(8, vp.height - 54);

      var cx = Math.min(maxX, Math.max(8, x + Math.min(w * 0.72, w - 20)));
      var cy = Math.min(maxY, Math.max(8, y - 40));
      if (y < 46) cy = Math.min(maxY, y + Math.min(h, 60) + 8);
      if (state.mode === 'guide') {
        cx = Math.min(maxX, Math.max(8, x + w + 8));
        cy = Math.min(maxY, Math.max(8, y - 26));
      }
      companion.style.setProperty('--cx', Math.round(cx) + 'px');
      companion.style.setProperty('--cy', Math.round(cy) + 'px');

      if (state.mode === 'drive') {
        var px = Math.max(4, Math.min(vp.width - 28, x + w / 2 - 9));
        var py = Math.max(4, Math.min(vp.height - 28, y + h / 2 - 6));
        pointer.style.setProperty('--px', Math.round(px) + 'px');
        pointer.style.setProperty('--py', Math.round(py) + 'px');
        pointer.style.opacity = '1';
      } else {
        pointer.style.opacity = '0';
      }

      if (state.mode === 'guide' && opts.guideLabel) {
        guideLabel.textContent = opts.guideLabel;
        var gx = Math.max(10, Math.min(vp.width - 170, x + w / 2 - 36));
        var gy = y > 50 ? y - 40 : Math.min(vp.height - 42, y + h + 12);
        guideMark.style.setProperty('--gx', Math.round(gx) + 'px');
        guideMark.style.setProperty('--gy', Math.round(gy) + 'px');
        guideMark.hidden = false;
      }
    }

    function clearOverlay() {
      clearHighlights();
      guideMark.hidden = true;
      pointer.style.opacity = '0';
      state.currentTarget = null;
      companion.style.removeProperty('--cx');
      companion.style.removeProperty('--cy');
    }

    function resetApp() {
      stage.removeAttribute('data-composer');
      stage.removeAttribute('data-state');
      $$('.is-target, .is-guide-target', stage).forEach(function (el) {
        el.classList.remove('is-target', 'is-guide-target');
      });
      preview.hidden = true;
      preview.classList.remove('is-open');
      sentReply.hidden = true;
      sentText.textContent = '';
      confirmPill.hidden = true;
      composerText.innerHTML = '<span class="composer-placeholder" data-composer-placeholder>Choose Reply, or ask OpenDive to write it for you.</span>';
      answerBox.hidden = true;
      answerText.textContent = '';
      nowBox.hidden = true;
      stepsBox.innerHTML = '';
      recent.hidden = false;
      recentText.textContent = 'Nothing running. Your apps are yours.';
      setBanner('');
      clearOverlay();
    }

    function renderStepStates(steps, activeIndex, mode) {
      var nodes = $$('.od-step', stepsBox);
      nodes.forEach(function (node, i) {
        node.classList.remove('is-todo', 'is-active', 'is-done', 'is-wait');
        var st = 'is-todo';
        if (i < activeIndex) st = 'is-done';
        else if (i === activeIndex) st = (node.dataset.kind === 'send' && mode !== 'dry-run' && stage.getAttribute('data-state') === 'waiting') ? 'is-wait' : 'is-active';
        node.classList.add(st);
      });
      stepCount.textContent = (Math.min(activeIndex + 1, steps.length)) + ' / ' + steps.length;
    }

    function setStepDone(i) {
      var node = $$('.od-step', stepsBox)[i];
      if (node) {
        node.classList.remove('is-todo', 'is-active', 'is-wait');
        node.classList.add('is-done');
      }
    }

    function renderSteps(task) {
      stepsBox.innerHTML = '';
      task.steps.forEach(function (step) {
        var row = document.createElement('div');
        row.className = 'od-step is-todo';
        row.dataset.kind = step.kind;
        row.innerHTML = '<span class="od-glyph" aria-hidden="true"></span>' +
          '<span class="od-step-copy"><span class="od-step-title"></span><span class="od-step-cmd"></span></span>';
        $('.od-step-title', row).textContent = step.title;
        $('.od-step-cmd', row).textContent = step.cmd;
        stepsBox.appendChild(row);
      });
    }

    function setSegments() {
      segs.forEach(function (seg) {
        seg.classList.toggle('is-active', seg.getAttribute('data-seg') === state.mode);
      });
    }

    function syncControls() {
      taskTabs.forEach(function (btn) {
        var active = btn.getAttribute('data-task') === state.task;
        btn.classList.toggle('is-active', active);
        btn.setAttribute('aria-pressed', active ? 'true' : 'false');
      });
      modeBtns.forEach(function (btn) {
        var active = btn.getAttribute('data-mode') === state.mode;
        btn.classList.toggle('is-active', active);
        btn.setAttribute('aria-pressed', active ? 'true' : 'false');
      });
    }

    function typeText(el, text, runId, done) {
      if (reduceMotion) {
        el.textContent = text;
        done();
        return;
      }
      var i = 0;
      (function tick() {
        if (runId !== state.runId) return;
        i += 1;
        el.textContent = text.slice(0, i);
        if (i < text.length) later(tick, text.charAt(i - 1) === ' ' ? 26 : 17, runId);
        else done();
      })();
    }

    /* Run loop ------------------------------------------------------------- */
    function start(nextTask, nextMode) {
      if (nextTask) state.task = nextTask;
      if (nextMode) state.mode = nextMode;
      state.runId += 1;
      var runId = state.runId;
      clearRunTimers();
      resetApp();
      syncControls();
      setSegments();

      var task = TASKS[state.task];
      var mode = state.mode;
      var modeInfo = MODES[mode];
      stage.setAttribute('data-task', state.task);
      stage.setAttribute('data-mode', mode);
      stage.setAttribute('data-state', 'running');
      state.status = 'running';

      readout.textContent = modeInfo.label;
      modeNote.textContent = modeInfo.note;
      if (modeHint) modeHint.textContent = modeInfo.hint;
      askEl.textContent = task.ask;
      askEl.classList.add('is-filled');
      setStatus('Working', modeInfo.status);
      announce('OpenDive preview started: ' + task.ask + ' In ' + modeInfo.label + ' mode.');

      /* Guide never acts: explain and point. */
      if (mode === 'guide') {
        var gTarget = targetEl(task.guideTarget);
        gTarget.classList.add('is-guide-target');
        later(function () {
          if (runId !== state.runId) return;
          placeAt(task.guideTarget, { guideLabel: task.guideLabel });
          setStatus('Guide', 'Guide');
        }, reduceMotion ? 0 : 60, runId);
        later(function () {
          if (runId !== state.runId) return;
          answerText.textContent = task.guideAnswer;
          answerBox.hidden = false;
          recent.hidden = true;
          setStatus('Explained. You keep the mouse.', 'Guide');
          setBanner('Guide only points and explains. Nothing was clicked or typed.');
          stage.setAttribute('data-state', 'done');
          state.status = 'done';
          announce('Guide finished. ' + task.guideAnswer);
        }, reduceMotion ? 60 : 620, runId);
        return;
      }

      /* Dry-run plans and shows the target without posting input. */
      if (mode === 'dry-run') {
        renderSteps(task);
        nowBox.hidden = false;
        recent.hidden = true;
        var di = 0;
        var dryNext = function () {
          if (runId !== state.runId) return;
          if (di >= task.steps.length) {
            $$('.od-step', stepsBox).forEach(function (n) {
              n.classList.remove('is-todo', 'is-active', 'is-wait');
              n.classList.add('is-done');
            });
            stepCount.textContent = task.steps.length + ' / ' + task.steps.length;
            setStatus('Dry-run finished. Nothing was clicked or typed.', 'Ready');
            awaitBanner(task.dryRecent, 'Dry-run: ' + task.steps.length + ' steps planned. Nothing was clicked or typed.', 'dry-run');
            return;
          }
          var step = task.steps[di];
          renderStepStates(task.steps, di, mode);
          clearHighlights();
          targetEl(step.target).classList.add('is-target');
          placeAt(step.target);
          later(function () {
            if (runId !== state.runId) return;
            di += 1;
            dryNext();
          }, 820, runId);
        };
        later(dryNext, 260, runId);
        return;
      }

      /* Background and Drive actually act in the simulated app. */
      renderSteps(task);
      nowBox.hidden = false;
      recent.hidden = true;
      var idx = 0;

      var nextStep = function () {
        if (runId !== state.runId) return;
        if (idx >= task.steps.length) {
          finishActing(runId);
          return;
        }
        var step = task.steps[idx];
        stage.setAttribute('data-state', 'running');
        renderStepStates(task.steps, idx, mode);
        clearHighlights();
        var el = targetEl(step.target);
        el.classList.add('is-target');
        placeAt(step.target);
        setStatus('Working', 'Working');

        later(function () {
          if (runId !== state.runId) return;
          if (mode === 'drive') {
            pointer.classList.add('is-clicking');
            later(function () { pointer.classList.remove('is-clicking'); }, 160, runId);
          }

          if (step.kind === 'reply') {
            stage.setAttribute('data-composer', 'open');
            later(function () {
              if (runId !== state.runId) return;
              setStepDone(idx);
              idx += 1;
              nextStep();
            }, 520, runId);
          } else if (step.kind === 'type') {
            composerText.innerHTML = '';
            placeAt('composer');
            typeText(composerText, task.replyText, runId, function () {
              if (runId !== state.runId) return;
              later(function () {
                if (runId !== state.runId) return;
                setStepDone(idx);
                idx += 1;
                nextStep();
              }, 380, runId);
            });
          } else if (step.kind === 'attachment') {
            later(function () {
              if (runId !== state.runId) return;
              setStepDone(idx);
              idx += 1;
              nextStep();
            }, 420, runId);
          } else if (step.kind === 'preview') {
            preview.hidden = false;
            requestAnimationFrame(function () { preview.classList.add('is-open'); });
            later(function () {
              if (runId !== state.runId) return;
              setStepDone(idx);
              idx += 1;
              finishActing(runId);
            }, 700, runId);
          } else if (step.kind === 'read') {
            later(function () {
              if (runId !== state.runId) return;
              setStepDone(idx);
              idx += 1;
              finishActing(runId);
            }, 760, runId);
          } else if (step.kind === 'send') {
            openConfirmation(runId, idx);
          }
        }, 300, runId);
      };

      var finishActing = function (id) {
        if (id !== state.runId) return;
        var t = TASKS[state.task];
        if (t.answer) {
          answerText.textContent = t.answer;
          answerBox.hidden = false;
        }
        setStepDone(task.steps.length - 1);
        stepCount.textContent = task.steps.length + ' / ' + task.steps.length;
        clearHighlights();
        nowBox.hidden = true;
        recent.hidden = false;
        recentText.textContent = t.recent;
        setStatus(t.recent, 'Ready');
        setBanner(t.completeBanner);
        stage.setAttribute('data-state', 'done');
        state.status = 'done';
        announce(t.recent);
      };

      later(nextStep, 260, runId);
    }

    function awaitBanner(recentMsg, bannerText, kind) {
      recent.hidden = false;
      recentText.textContent = recentMsg;
      setBanner(bannerText);
      stage.setAttribute('data-state', 'done');
      state.status = 'done';
      announce(bannerText);
    }

    /* Confirmation gate ---------------------------------------------------- */
    function openConfirmation(runId, stepIndex) {
      var task = TASKS[state.task];
      stage.setAttribute('data-state', 'waiting');
      state.status = 'waiting';
      setStatus('Waiting for you', 'Waiting for you');
      confirmTitle.textContent = task.confirmTitle;
      confirmDetail.textContent = task.confirmDetail;
      confirmPill.hidden = false;
      if (timerBar) {
        timerBar.style.animation = 'none';
        void timerBar.offsetWidth;
        timerBar.style.animation = '';
      }
      renderStepStates(task.steps, stepIndex, state.mode);
      announce(task.confirmTitle + ' ' + task.confirmDetail + ' Choose Send now or Cancel.');
      try { confirmSend.focus({ preventScroll: true }); } catch (err) { confirmSend.focus(); }

      clearTimeout(state.confirmTimer);
      state.confirmTimer = setTimeout(function () {
        if (runId === state.runId && state.status === 'waiting') {
          cancelConfirmation(runId, 'Confirmation timed out. Nothing was sent.');
        }
      }, reduceMotion ? 12000 : 10000);
    }

    function cancelConfirmation(runId, bannerText) {
      if (runId !== state.runId) return;
      clearTimeout(state.confirmTimer);
      confirmPill.hidden = true;
      clearHighlights();
      var task = TASKS[state.task];
      nowBox.hidden = true;
      recent.hidden = false;
      recentText.textContent = task.cancelRecent;
      setStatus('Nothing sent.', 'Ready');
      setBanner(bannerText || 'Canceled. Nothing was sent.');
      stage.setAttribute('data-state', 'stopped');
      state.status = 'stopped';
      if (task.answer) { /* no-op */ }
      announce(bannerText || 'Canceled. Nothing was sent.');
    }

    function confirmSendNow() {
      if (state.status !== 'waiting') return;
      var runId = state.runId;
      var task = TASKS[state.task];
      clearTimeout(state.confirmTimer);
      confirmPill.hidden = true;
      clearHighlights();
      if (state.mode === 'drive') {
        pointer.classList.add('is-clicking');
        setTimeout(function () { pointer.classList.remove('is-clicking'); }, 160);
      }
      $$('.od-step', stepsBox).forEach(function (n) {
        n.classList.remove('is-todo', 'is-active', 'is-wait');
        n.classList.add('is-done');
      });
      stepCount.textContent = task.steps.length + ' / ' + task.steps.length;
      stage.removeAttribute('data-composer');
      sentText.textContent = task.replyText;
      sentReply.hidden = false;
      nowBox.hidden = true;
      recent.hidden = false;
      recentText.textContent = task.recent;
      setStatus('Sent.', 'Ready');
      setBanner('Sent after you confirmed. In the real app, the safety gate asked first.');
      stage.setAttribute('data-state', 'done');
      state.status = 'done';
      announce('Message sent after confirmation.');
    }

    function stopAll(reason) {
      state.runId += 1;
      clearRunTimers();
      if (confirmPill) confirmPill.hidden = true;
      clearHighlights();
      nowBox.hidden = true;
      recent.hidden = false;
      recentText.textContent = 'Stopped. Nothing more will happen.';
      setStatus('Stopped.', 'Ready');
      setBanner(reason || 'Stopped. Esc was pressed twice.');
      stage.setAttribute('data-state', 'stopped');
      state.status = 'stopped';
      announce('OpenDive stopped.');
    }

    function stopFromConfirmation() {
      state.runId += 1;
      clearRunTimers();
      confirmPill.hidden = true;
      clearHighlights();
      var task = TASKS[state.task];
      nowBox.hidden = true;
      recent.hidden = false;
      recentText.textContent = task.cancelRecent;
      setStatus('Stopped. Nothing was sent.', 'Ready');
      setBanner('Stopped. Pressing Esc twice cancels the run and releases held keys.');
      stage.setAttribute('data-state', 'stopped');
      state.status = 'stopped';
      announce('OpenDive stopped with Esc.');
    }

    /* Controls ------------------------------------------------------------- */
    taskTabs.forEach(function (btn) {
      btn.addEventListener('click', function () {
        state.autoplayed = true;
        start(btn.getAttribute('data-task'), state.mode);
      });
    });
    modeBtns.forEach(function (btn) {
      btn.addEventListener('click', function () {
        state.autoplayed = true;
        start(state.task, btn.getAttribute('data-mode'));
      });
    });
    if (replayBtn) {
      replayBtn.addEventListener('click', function () {
        state.autoplayed = true;
        start(state.task, state.mode);
      });
    }
    confirmSend.addEventListener('click', confirmSendNow);
    confirmCancel.addEventListener('click', function () {
      cancelConfirmation(state.runId, 'Canceled. Nothing was sent.');
    });
    preview.addEventListener('click', function () {
      preview.classList.remove('is-open');
      setTimeout(function () { preview.hidden = true; }, reduceMotion ? 0 : 220);
    });

    /* Esc twice stops everything. */
    document.addEventListener('keydown', function (e) {
      if (e.key !== 'Escape') return;
      if (document.activeElement && /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName)) return;
      var active = state.status === 'running' || state.status === 'waiting';
      if (!active) return;
      var now = Date.now();
      if (now - state.lastEsc < 900) {
        state.lastEsc = 0;
        clearTimeout(state.escHintTimer);
        if (state.status === 'waiting') stopFromConfirmation();
        else stopAll('Stopped. Esc was pressed twice.');
      } else {
        state.lastEsc = now;
        setBanner('Press Esc again within one second to stop.');
        clearTimeout(state.escHintTimer);
        state.escHintTimer = setTimeout(function () {
          if (state.status === 'running' && banner.textContent === 'Press Esc again within one second to stop.') setBanner('');
        }, 1000);
      }
    });

    /* Reposition overlays on resize. */
    var resizeTimer = null;
    window.addEventListener('resize', function () {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(function () {
        if (state.currentTarget && state.status !== 'idle') {
          var t = TASKS[state.task];
          var guide = state.mode === 'guide' ? { guideLabel: t.guideLabel } : {};
          if (state.mode !== 'guide') {
            var el = $( '.is-target', stage);
            if (el) {
              var vp = viewport.getBoundingClientRect();
              if (el.getClientRects().length) { placeAt(state.currentTarget, {}); return; }
            }
          }
          placeAt(state.currentTarget, guide);
        }
      }, 150);
    });

    /* Initial paint + autoplay once the stage is on screen. */
    state.task = stage.getAttribute('data-task') || 'reply';
    state.mode = stage.getAttribute('data-mode') || 'background';
    readout.textContent = labelForMode(state.mode);
    modeNote.textContent = (MODES[state.mode] || MODES.background).note;
    if (modeHint) modeHint.textContent = (MODES[state.mode] || MODES.background).hint;
    setSegments();
    pointer.style.opacity = '0';
    guideMark.hidden = true;
    syncControls();

    var playOnce = function () {
      if (state.autoplayed) return;
      state.autoplayed = true;
      start(state.task, state.mode);
    };
    if ('IntersectionObserver' in window) {
      var stageObserver = new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) {
          if (entry.isIntersecting) {
            stageObserver.disconnect();
            setTimeout(playOnce, reduceMotion ? 120 : 620);
          }
        });
      }, { threshold: 0.25 });
      stageObserver.observe(stage);
    } else {
      setTimeout(playOnce, 500);
    }
  }
})();
