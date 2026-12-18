import Lenis from 'lenis';
import './style.css';
import { initHero } from './three/hero.js';

/* --------------------------------------------------------------------------
   helpers
   -------------------------------------------------------------------------- */
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
const reduceQuery = window.matchMedia('(prefers-reduced-motion: reduce)');
let reduced = reduceQuery.matches;

const clamp = (v, a, b) => Math.min(Math.max(v, a), b);
const escapeHtml = (str) =>
  str.replace(/[&<>"]/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[ch]));

/** Small deterministic PRNG so the proof field looks the same on every visit. */
function mulberry32(seed) {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/* --------------------------------------------------------------------------
   toast, copy, tablists
   -------------------------------------------------------------------------- */
const toast = $('#toast');
let toastTimer = null;
function showToast(message) {
  if (!toast) return;
  toast.textContent = message;
  toast.classList.add('is-show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove('is-show'), 2100);
}

async function copyText(text) {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    /* fall through to the legacy path */
  }
  const ta = document.createElement('textarea');
  ta.value = text;
  ta.setAttribute('readonly', '');
  ta.style.position = 'fixed';
  ta.style.top = '-1000px';
  ta.style.opacity = '0';
  document.body.appendChild(ta);
  ta.select();
  let ok = false;
  try {
    ok = document.execCommand('copy');
  } catch {
    ok = false;
  }
  ta.remove();
  return ok;
}

/** Roving-focus arrow keys for role=tab lists. */
function wireTabKeys(buttons, activate) {
  buttons.forEach((btn, idx) => {
    btn.addEventListener('keydown', (e) => {
      let next = null;
      if (e.key === 'ArrowRight' || e.key === 'ArrowDown') next = (idx + 1) % buttons.length;
      else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') next = (idx - 1 + buttons.length) % buttons.length;
      else if (e.key === 'Home') next = 0;
      else if (e.key === 'End') next = buttons.length - 1;
      if (next === null) return;
      e.preventDefault();
      buttons[next].focus();
      activate(buttons[next]);
    });
  });
}

function selectTab(buttons, activeBtn) {
  buttons.forEach((b) => {
    const on = b === activeBtn;
    b.setAttribute('aria-selected', String(on));
    b.tabIndex = on ? 0 : -1;
  });
}

function selectPressed(buttons, activeBtn) {
  buttons.forEach((b) => {
    b.setAttribute('aria-pressed', String(b === activeBtn));
  });
}

/* --------------------------------------------------------------------------
   smooth scrolling (Lenis)
   -------------------------------------------------------------------------- */
let lenis = null;
if (!reduced) {
  lenis = new Lenis({
    duration: 1.15,
    easing: (t) => Math.min(1, 1.001 - Math.pow(2, -10 * t)),
    smoothWheel: true,
    wheelMultiplier: 0.95,
    touchMultiplier: 1.5,
  });
  const raf = (time) => {
    lenis.raf(time);
    requestAnimationFrame(raf);
  };
  requestAnimationFrame(raf);
}

function scrollToTarget(hash) {
  const target = hash === '#top' ? 0 : document.querySelector(hash);
  if (target === null) return;
  if (lenis) {
    lenis.scrollTo(target, { offset: 0, duration: 1.25 });
  } else if (typeof target === 'number') {
    window.scrollTo({ top: target, behavior: reduced ? 'auto' : 'smooth' });
  } else {
    target.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'start' });
  }
}

document.addEventListener('click', (e) => {
  const link = e.target.closest('a[href^="#"]');
  if (!link) return;
  const hash = link.getAttribute('href');
  if (!hash || hash === '#') return;
  if (hash.length > 1 && !document.querySelector(hash)) return;
  e.preventDefault();
  closeMenu(false);
  scrollToTarget(hash);
  if (hash.length > 1) {
    const dest = document.querySelector(hash);
    if (dest) {
      dest.setAttribute('tabindex', '-1');
      setTimeout(() => {
        try {
          dest.focus({ preventScroll: true });
        } catch {
          /* ignore */
        }
      }, 700);
    }
  }
});

/* --------------------------------------------------------------------------
   loader + hero
   -------------------------------------------------------------------------- */
const heroEl = $('.hero');
const heroCanvas = $('#hero-canvas');
let heroApi = { start() {} };
if (heroEl && heroCanvas) {
  try {
    heroApi = initHero(heroCanvas) || heroApi;
  } catch (err) {
    console.warn('Hero scene failed, showing fallback artwork.', err);
    heroEl.classList.add('no-webgl');
  }
}

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
(async () => {
  const fonts = Promise.allSettled([
    document.fonts ? document.fonts.load('400 1em "Geist"') : Promise.resolve(),
    document.fonts ? document.fonts.load('600 1em "Geist"') : Promise.resolve(),
    document.fonts ? document.fonts.load('1em "Geist Mono"') : Promise.resolve(),
  ]);
  await Promise.race([Promise.all([fonts, wait(reduced ? 150 : 1350)]), wait(3200)]);
  document.body.classList.remove('is-loading');
  document.body.classList.add('is-loaded');
  heroApi.start();
})();

/* --------------------------------------------------------------------------
   split headings + scroll reveals
   -------------------------------------------------------------------------- */
function splitHeading(el) {
  if (!el || el.dataset.splitDone) return;
  el.dataset.splitDone = '1';
  let index = 0;
  const walk = (node, parent) => {
    for (const child of Array.from(node.childNodes)) {
      if (child.nodeType === Node.TEXT_NODE) {
        if (!child.textContent.trim()) {
          if (child.textContent.length) parent.replaceChild(document.createTextNode(' '), child);
          continue;
        }
        const frag = document.createDocumentFragment();
        for (const part of child.textContent.split(/(\s+)/)) {
          if (!part) continue;
          if (/^\s+$/.test(part)) {
            frag.appendChild(document.createTextNode(' '));
            continue;
          }
          const word = document.createElement('span');
          word.className = 'w';
          const inner = document.createElement('span');
          inner.className = 'wi';
          inner.style.setProperty('--i', index++);
          inner.textContent = part;
          word.appendChild(inner);
          frag.appendChild(word);
        }
        parent.replaceChild(frag, child);
      } else if (child.nodeType === Node.ELEMENT_NODE && child.tagName !== 'BR') {
        walk(child, child);
      }
    }
  };
  walk(el, el);
  el.classList.add('split');
}

$$('[data-split]').forEach(splitHeading);

const revealTargets = $$('[data-reveal], [data-split], .dot-field, .stats');
if (reduced || !('IntersectionObserver' in window)) {
  revealTargets.forEach((el) => el.classList.add('is-in'));
  $$('#dot-field').forEach((el) => el.classList.add('is-in'));
} else {
  const revealIO = new IntersectionObserver(
    (entries, observer) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        const el = entry.target;
        el.classList.add('is-in');
        if (el.classList.contains('dot-field')) el.classList.add('is-in');
        if (el.classList.contains('stats')) {
          $$('[data-count]', el).forEach(runCount);
          observer.unobserve(el);
        } else if (el.matches('[data-reveal], [data-split]')) {
          observer.unobserve(el);
        }
      });
    },
    { threshold: 0.16, rootMargin: '0px 0px -7% 0px' }
  );
  revealTargets.forEach((el) => revealIO.observe(el));
}

/* --------------------------------------------------------------------------
   count-up stats
   -------------------------------------------------------------------------- */
function formatCount(value, decimals, prefix) {
  const num = decimals ? value.toFixed(decimals) : Math.round(value).toLocaleString('en-US');
  return `${prefix}${num}`;
}
function runCount(el) {
  if (el.dataset.counted) return;
  el.dataset.counted = '1';
  if (reduced) return;
  const target = parseFloat(el.dataset.count);
  if (!Number.isFinite(target)) return;
  const decimals = parseInt(el.dataset.decimals || '0', 10);
  const prefix = el.dataset.prefix || '';
  const duration = 1750;
  const start = performance.now();
  const tick = (now) => {
    const p = clamp((now - start) / duration, 0, 1);
    const eased = 1 - Math.pow(1 - p, 4);
    if (p < 1) {
      el.textContent = formatCount(target * eased, decimals, prefix);
      requestAnimationFrame(tick);
    } else {
      el.textContent = formatCount(target, decimals, prefix);
    }
  };
  requestAnimationFrame(tick);
}

/* --------------------------------------------------------------------------
   navigation: pinned state, theme swap, scroll progress, mobile menu
   -------------------------------------------------------------------------- */
const nav = $('#nav');
const themeSections = $$('[data-theme]');
const progressBar = $('.scroll-progress i');
const menuBtn = $('.menu-btn');
const menuLabel = menuBtn ? $('span', menuBtn) : null;
const mobileMenu = $('#mobile-menu');
let navOnInk = true;
let menuOpen = false;
let scrollTicking = false;

function updateScrollUI() {
  scrollTicking = false;
  const y = window.scrollY || window.pageYOffset || 0;
  const doc = document.documentElement;
  const max = doc.scrollHeight - window.innerHeight;
  if (progressBar) progressBar.style.transform = `scaleX(${max > 0 ? clamp(y / max, 0, 1) : 0})`;

  const pinned = y > 40;
  if (nav) {
    nav.classList.toggle('is-pinned', pinned);
    let theme = navOnInk ? 'ink' : 'paper';
    for (const section of themeSections) {
      const r = section.getBoundingClientRect();
      if (r.top <= 26 && r.bottom > 26) {
        theme = section.dataset.theme || theme;
        break;
      }
    }
    navOnInk = theme === 'ink';
    nav.classList.toggle('is-on-ink', navOnInk);
  }
  updateMethod();
}
function requestScrollUI() {
  if (scrollTicking) return;
  scrollTicking = true;
  requestAnimationFrame(updateScrollUI);
}
window.addEventListener('scroll', requestScrollUI, { passive: true });
window.addEventListener('resize', requestScrollUI, { passive: true });

function openMenu() {
  if (menuOpen) return;
  menuOpen = true;
  document.body.classList.add('menu-open');
  if (menuLabel) menuLabel.textContent = 'Close';
  if (menuBtn) menuBtn.setAttribute('aria-expanded', 'true');
  if (mobileMenu) mobileMenu.setAttribute('aria-hidden', 'false');
  if (lenis) lenis.stop();
  else document.body.style.overflow = 'hidden';
  const first = mobileMenu ? $('a', mobileMenu) : null;
  if (first) setTimeout(() => first.focus({ preventScroll: true }), 260);
}
function closeMenu(returnFocus = true) {
  if (!menuOpen) return;
  menuOpen = false;
  document.body.classList.remove('menu-open');
  if (menuLabel) menuLabel.textContent = 'Menu';
  if (menuBtn) {
    menuBtn.setAttribute('aria-expanded', 'false');
    if (returnFocus) menuBtn.focus({ preventScroll: true });
  }
  if (mobileMenu) mobileMenu.setAttribute('aria-hidden', 'true');
  if (lenis) lenis.start();
  else document.body.style.overflow = '';
}
if (menuBtn && mobileMenu) {
  menuBtn.addEventListener('click', () => (menuOpen ? closeMenu() : openMenu()));
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && menuOpen) closeMenu();
  });
  window.addEventListener('resize', () => {
    if (window.innerWidth > 900 && menuOpen) closeMenu(false);
  });
}

/* --------------------------------------------------------------------------
   method: scroll-driven steps + crossfading stage
   -------------------------------------------------------------------------- */
const methodSteps = $$('.method-step');
const methodPanels = $$('.panel');
const stageFile = $('[data-stage-file]');
const stageState = $('[data-stage-state]');
const STAGES = [
  { file: 'deal-folders/ \u00b7 4 versions', state: 'Mining history' },
  { file: 'MSA_Counterparty_v4.docx \u00b7 clause 8', state: 'Redlining against playbook' },
  { file: 'playbook.yaml \u00b7 Playbook PR #142', state: 'Learning from edits' },
];
let activeStep = -1;

function setActiveStep(index) {
  if (index === activeStep || index < 0 || index >= methodSteps.length) return;
  activeStep = index;
  methodSteps.forEach((step, i) => step.classList.toggle('is-active', i === index));
  methodPanels.forEach((panel, i) => panel.classList.toggle('is-active', i === index));
  const meta = STAGES[index];
  if (meta) {
    if (stageFile) stageFile.textContent = meta.file;
    if (stageState) stageState.textContent = meta.state;
    if (!reduced && stageState && stageState.animate) {
      stageState.animate(
        [
          { opacity: 0, transform: 'translateY(4px)' },
          { opacity: 1, transform: 'translateY(0)' },
        ],
        { duration: 420, easing: 'cubic-bezier(0.16, 1, 0.3, 1)' }
      );
    }
    if (!reduced && stageFile && stageFile.animate) {
      stageFile.animate(
        [
          { opacity: 0, transform: 'translateY(4px)' },
          { opacity: 1, transform: 'translateY(0)' },
        ],
        { duration: 420, easing: 'cubic-bezier(0.16, 1, 0.3, 1)' }
      );
    }
  }
}

function updateMethod() {
  if (!methodSteps.length) return;
  const mobile = window.matchMedia('(max-width: 900px)').matches;
  const focal = window.innerHeight * (mobile ? 0.82 : 0.5);
  let best = 0;
  let bestDist = Infinity;
  methodSteps.forEach((step, i) => {
    const r = step.getBoundingClientRect();
    const center = r.top + r.height * (mobile ? 0.35 : 0.5);
    if (r.top <= focal && r.bottom >= focal) {
      best = i;
      bestDist = -1;
    } else if (bestDist !== -1) {
      const d = Math.abs(center - focal);
      if (d < bestDist) {
        bestDist = d;
        best = i;
      }
    }
  });
  setActiveStep(best);
}

/* --------------------------------------------------------------------------
   inside Word: three-state interactive mock
   -------------------------------------------------------------------------- */
const wordMock = $('[data-word-mock]');
if (wordMock) {
  const wordTabs = $$('[data-word-tab]');
  const paneStatus = $('[data-pane-status]', wordMock);
  const WORD_LABELS = { cleanup: 'Cleanup', decision: 'Decision', ready: 'Ready' };
  const wordOrder = ['cleanup', 'decision', 'ready'];
  let wordIndex = 0;
  let wordTimer = null;
  let wordInView = false;
  let wordPaused = false;

  const activateWord = (state) => {
    const idx = wordOrder.indexOf(state);
    if (idx === -1) return;
    wordIndex = idx;
    wordMock.dataset.state = state;
    wordMock.setAttribute('aria-labelledby', `wtab-${state}`);
    if (paneStatus) paneStatus.textContent = WORD_LABELS[state] || state;
    selectTab(wordTabs, wordTabs[idx]);
  };
  const stopWordTimer = () => {
    if (wordTimer) clearInterval(wordTimer);
    wordTimer = null;
  };
  const startWordTimer = () => {
    if (reduced || wordTimer !== null || !wordInView || wordPaused || document.hidden) return;
    wordTimer = setInterval(() => {
      if (wordPaused || !wordInView || document.hidden) return;
      activateWord(wordOrder[(wordIndex + 1) % wordOrder.length]);
    }, 5200);
  };
  const bumpWordTimer = () => {
    stopWordTimer();
    startWordTimer();
  };

  wordTabs.forEach((btn) => {
    btn.addEventListener('click', () => {
      activateWord(btn.dataset.wordTab);
      bumpWordTimer();
    });
  });
  wireTabKeys(wordTabs, (btn) => {
    activateWord(btn.dataset.wordTab);
    bumpWordTimer();
  });

  wordMock.addEventListener('pointerenter', (e) => {
    if (e.pointerType === 'touch') return;
    wordPaused = true;
    stopWordTimer();
  });
  wordMock.addEventListener('pointerleave', (e) => {
    if (e.pointerType === 'touch') return;
    wordPaused = false;
    startWordTimer();
  });
  wordMock.addEventListener('focusin', () => {
    wordPaused = true;
    stopWordTimer();
  });
  wordMock.addEventListener('focusout', (e) => {
    if (e.relatedTarget && wordMock.contains(e.relatedTarget)) return;
    wordPaused = false;
    startWordTimer();
  });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) stopWordTimer();
    else startWordTimer();
  });

  if ('IntersectionObserver' in window && !reduced) {
    const wordIO = new IntersectionObserver(
      ([entry]) => {
        wordInView = entry.isIntersecting;
        if (wordInView) startWordTimer();
        else stopWordTimer();
      },
      { threshold: 0.3 }
    );
    wordIO.observe(wordMock);
  }
  activateWord('cleanup');
}

/* --------------------------------------------------------------------------
   proof: 1,519-cell dot field coloured by simulated grade
   -------------------------------------------------------------------------- */
const dotField = $('#dot-field');
if (dotField) {
  const TOTAL = 1519;
  const groups = [
    { count: 1052, color: '#111110' },
    { count: 349, color: '#B9AF9D' },
    { count: 117, color: '#E8432B' },
    { count: 1, color: '#7A1A10' },
  ];
  const colors = [];
  groups.forEach((g) => {
    for (let i = 0; i < g.count; i++) colors.push(g.color);
  });
  const rand = mulberry32(20261212);
  for (let i = colors.length - 1; i > 0; i--) {
    const j = Math.floor(rand() * (i + 1));
    [colors[i], colors[j]] = [colors[j], colors[i]];
  }
  // Park the single harmful edit in a visible spot so it reads as a deliberate mark.
  const harmfulIdx = colors.indexOf('#7A1A10');
  const featureIdx = 60 * 12 + 43;
  if (harmfulIdx !== -1) {
    [colors[harmfulIdx], colors[featureIdx]] = [colors[featureIdx], colors[harmfulIdx]];
  }
  const frag = document.createDocumentFragment();
  for (let i = 0; i < TOTAL; i++) {
    const cell = document.createElement('i');
    cell.className = 'dot-cell';
    cell.style.setProperty('--c', colors[i]);
    cell.style.setProperty('--d', `${Math.round(rand() * 650)}ms`);
    frag.appendChild(cell);
  }
  dotField.appendChild(frag);
}

/* --------------------------------------------------------------------------
   privacy: provider selector
   -------------------------------------------------------------------------- */
const flowCard = $('#flow-card');
if (flowCard) {
  const chips = $$('[data-provider]', flowCard);
  const llmKicker = $('[data-llm-kicker]', flowCard);
  const llmName = $('[data-llm-name]', flowCard);
  const llmSub = $('[data-llm-sub]', flowCard);
  const flowNote = $('[data-flow-note]', flowCard);
  const PROVIDERS = {
    openrouter: {
      kicker: '03 \u00b7 Only if you send it',
      name: 'OpenRouter',
      sub: 'Zero-data-retention routing requested',
      local: false,
      note: 'For OpenRouter, Rulebook asks for zero-data-retention routing by adding <code>provider: {"data_collection": "deny"}</code> to the request. ZDR is requested from OpenRouter, not guaranteed by Rulebook. Confirm the model and provider terms in your own OpenRouter account.',
    },
    anthropic: {
      kicker: '03 \u00b7 Only if you send it',
      name: 'Anthropic',
      sub: 'Direct API call with your own key',
      local: false,
      note: 'Your key stays in your local <code>.env</code>. Rulebook sends only the clause batches under review, never your SQLite database or uploaded deal files.',
    },
    openai: {
      kicker: '03 \u00b7 Only if you send it',
      name: 'OpenAI',
      sub: 'Direct API call with your own key',
      local: false,
      note: 'Your key stays in your local <code>.env</code>. Rulebook sends only the clause batches under review, never your SQLite database or uploaded deal files.',
    },
    gemini: {
      kicker: '03 \u00b7 Only if you send it',
      name: 'Gemini',
      sub: 'Direct API call with your own key',
      local: false,
      note: 'Your key stays in your local <code>.env</code>. Rulebook sends only the clause batches under review, never your SQLite database or uploaded deal files.',
    },
    meta: {
      kicker: '03 \u00b7 Only if you send it',
      name: 'Meta',
      sub: 'Direct API call with your own key',
      local: false,
      note: 'Your key stays in your local <code>.env</code>. Rulebook sends only the clause batches under review, never your SQLite database or uploaded deal files.',
    },
    ollama: {
      kicker: '03 \u00b7 Local or private network',
      name: 'Ollama',
      sub: 'Local or private-network instance',
      local: true,
      note: 'With Ollama pointed at a local or private-network instance, the contract, playbook and model stay on your machine. No outbound API requests, no third-party account, no per-agreement bill.',
    },
  };
  let swapTimer = null;
  const activateProvider = (key) => {
    const data = PROVIDERS[key];
    if (!data) return;
    selectPressed(chips, chips.find((c) => c.dataset.provider === key));
    flowCard.classList.toggle('is-local', Boolean(data.local));
    llmKicker.textContent = data.kicker;
    llmName.textContent = data.name;
    llmSub.textContent = data.sub;
    flowNote.classList.add('is-swapping');
    clearTimeout(swapTimer);
    swapTimer = setTimeout(
      () => {
        flowNote.innerHTML = data.note;
        flowNote.classList.remove('is-swapping');
      },
      reduced ? 0 : 170
    );
  };
  chips.forEach((chip) => {
    chip.addEventListener('click', () => activateProvider(chip.dataset.provider));
  });
  activateProvider('openrouter');
}

/* --------------------------------------------------------------------------
   start: terminal tabs + copy
   -------------------------------------------------------------------------- */
const terminal = $('.terminal');
if (terminal) {
  const termTabs = $$('[data-term-tab]', terminal);
  const termPanel = $('#terminal-panel', terminal);
  const termBody = $('[data-term-body] code', terminal);
  const termNote = $('[data-term-note]', terminal);
  const copyBtn = $('[data-copy]', terminal);
  const copyLabel = $('[data-copy-label]', terminal);
  const TERMINALS = {
    docker: {
      note: 'Ports bind to 127.0.0.1 \u00b7 dashboard :3000 \u00b7 API :8000',
      lines: [
        { c: 'git clone https://github.com/abhihumney/rulebook-legal.git rulebook' },
        { c: 'cd rulebook' },
        { c: 'cp .env.example .env' },
        { k: '# Add your model key, or point at Ollama' },
        { b: true },
        { c: 'docker compose up --build' },
      ],
    },
    local: {
      note: 'Three terminals \u00b7 API :8000 \u00b7 web :3000 \u00b7 Word proxy :3443',
      lines: [
        { c: 'git clone https://github.com/abhihumney/rulebook-legal.git rulebook' },
        { c: 'cd rulebook' },
        { c: 'uv sync --extra dev --extra drive --extra web' },
        { c: 'cp .env.example .env' },
        { b: true },
        { k: '# Terminal 1: API' },
        { c: 'uv run rulebook serve --playbook runs/playbook.yaml --db runs/rulebook.db' },
        { k: '# Terminal 2: web UI' },
        { c: 'cd web && pnpm install && pnpm dev' },
      ],
    },
    cli: {
      note: 'Published as rulebook-legal on PyPI \u00b7 command stays rulebook',
      lines: [
        { c: 'pipx install rulebook-legal' },
        { c: 'rulebook --help' },
        { b: true },
        { k: '# With the web and Drive extras' },
        { c: 'pipx install "rulebook-legal[web,drive]"' },
      ],
    },
  };
  let termKey = 'docker';

  const renderTerminal = (key) => {
    const data = TERMINALS[key];
    if (!data) return;
    termKey = key;
    if (termBody) {
      termBody.innerHTML = data.lines
        .map((line) => {
          if (line.b) return '<span class="t-line"> </span>';
          if (line.k) return `<span class="t-line"><i></i><span class="t-comment">${escapeHtml(line.k)}</span></span>`;
          return `<span class="t-line"><i>$</i><span class="t-cmd">${escapeHtml(line.c)}</span></span>`;
        })
        .join('');
    }
    if (termNote) termNote.textContent = data.note;
  };
  const activateTerm = (btn) => {
    selectTab(termTabs, btn);
    if (termPanel && btn.id) termPanel.setAttribute('aria-labelledby', btn.id);
    renderTerminal(btn.dataset.termTab);
    if (copyLabel) copyLabel.textContent = 'Copy';
    if (copyBtn) copyBtn.classList.remove('is-copied');
  };

  termTabs.forEach((btn) => btn.addEventListener('click', () => activateTerm(btn)));
  wireTabKeys(termTabs, activateTerm);

  if (copyBtn) {
    let copyTimer = null;
    copyBtn.addEventListener('click', async () => {
      const data = TERMINALS[termKey];
      const text = data.lines
        .filter((line) => !line.b)
        .map((line) => line.c || line.k)
        .join('\n');
      const ok = await copyText(text);
      if (ok) {
        copyBtn.classList.add('is-copied');
        if (copyLabel) copyLabel.textContent = 'Copied';
        showToast('Copied to clipboard');
        clearTimeout(copyTimer);
        copyTimer = setTimeout(() => {
          copyBtn.classList.remove('is-copied');
          if (copyLabel) copyLabel.textContent = 'Copy';
        }, 2000);
      } else {
        showToast('Copy failed, select the commands');
      }
    });
  }
  renderTerminal('docker');
}

/* --------------------------------------------------------------------------
   demo: inline screening room (play overlay, chapters, live timecode)
   -------------------------------------------------------------------------- */
const screening = $('.screening');
const demoVideo = $('#demo-video');
if (screening && demoVideo) {
  const playBtn = $('[data-video-play]', screening);
  const playLabel = $('[data-play-label]', screening);
  const stateEl = $('[data-video-state]', screening);
  const timeEl = $('[data-video-time]', screening);
  const chapters = $$('[data-seek]', screening);
  const chapterStarts = chapters.map((btn) => parseFloat(btn.dataset.seek) || 0);
  const FALLBACK_DURATION = 105;
  const PLAY_LABEL = 'Play \u00b7 1:45 \u00b7 sound on';
  const REPLAY_LABEL = 'Replay \u00b7 1:45 \u00b7 sound on';
  const fsBtn = $('[data-video-fs]', screening);
  const fsLabel = $('[data-fs-label]', screening);
  const fsElement = () =>
    document.fullscreenElement ||
    document.webkitFullscreenElement ||
    document.mozFullScreenElement ||
    document.msFullscreenElement ||
    null;
  let nativeVideoFs = false;
  const fsIn = () => Boolean(fsElement()) || nativeVideoFs;
  const setFsUi = (active) => {
    if (!fsBtn) return;
    fsBtn.classList.toggle('is-fullscreen', active);
    fsBtn.setAttribute('aria-label', active ? 'Exit full screen' : 'Watch the demo full screen');
    if (fsLabel) fsLabel.textContent = active ? 'Exit full screen' : 'Full screen';
  };
  const syncFs = () => setFsUi(fsIn());
  const enterFs = () => {
    const request =
      screening.requestFullscreen ||
      screening.webkitRequestFullscreen ||
      screening.mozRequestFullScreen ||
      screening.msRequestFullscreen;
    if (request) {
      try {
        const result = request.call(screening);
        if (result && typeof result.catch === 'function') result.catch(syncFs);
      } catch {
        /* ignore */
      }
      return;
    }
    if (typeof demoVideo.webkitEnterFullscreen === 'function') {
      try {
        demoVideo.webkitEnterFullscreen();
      } catch {
        /* ignore */
      }
    }
  };
  const leaveFs = () => {
    if (nativeVideoFs) {
      try {
        if (typeof demoVideo.webkitExitFullscreen === 'function') demoVideo.webkitExitFullscreen();
      } catch {
        /* ignore */
      }
      return;
    }
    if (!fsElement()) return;
    const exit =
      document.exitFullscreen ||
      document.webkitExitFullscreen ||
      document.mozCancelFullScreen ||
      document.msExitFullscreen;
    if (!exit) return;
    try {
      const result = exit.call(document);
      if (result && typeof result.catch === 'function') result.catch(syncFs);
    } catch {
      /* ignore */
    }
  };
  if (fsBtn) {
    const fsSupported =
      Boolean(
        screening.requestFullscreen ||
          screening.webkitRequestFullscreen ||
          screening.mozRequestFullScreen ||
          screening.msRequestFullscreen,
      ) || typeof demoVideo.webkitEnterFullscreen === 'function';
    if (fsSupported) fsBtn.hidden = false;
    fsBtn.addEventListener('click', () => {
      if (fsIn()) leaveFs();
      else enterFs();
    });
  }
  ['fullscreenchange', 'webkitfullscreenchange', 'mozfullscreenchange', 'MSFullscreenChange'].forEach((evt) =>
    document.addEventListener(evt, syncFs),
  );
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && fsIn()) {
      e.preventDefault();
      leaveFs();
    }
  });
  demoVideo.addEventListener('webkitbeginfullscreen', () => {
    nativeVideoFs = true;
    syncFs();
  });
  demoVideo.addEventListener('webkitendfullscreen', () => {
    nativeVideoFs = false;
    syncFs();
  });

  const fmtTime = (value) => {
    const total = Math.max(0, Math.floor(value || 0));
    return `${String(Math.floor(total / 60)).padStart(2, '0')}:${String(total % 60).padStart(2, '0')}`;
  };
  const setVideoState = (label) => {
    if (stateEl) stateEl.textContent = label;
  };
  const syncScreen = () => {
    const duration = Number.isFinite(demoVideo.duration) ? demoVideo.duration : FALLBACK_DURATION;
    const elapsed = demoVideo.ended ? duration : demoVideo.currentTime;
    // Floor both values so the bar matches the native player (105.3 s reads 01:45).
    if (timeEl) timeEl.textContent = `${fmtTime(elapsed)} / ${fmtTime(duration)}`;
    let active = 0;
    chapterStarts.forEach((start, idx) => {
      if (demoVideo.currentTime + 0.3 >= start) active = idx;
    });
    chapters.forEach((btn, idx) => {
      const on = idx === active;
      btn.classList.toggle('is-active', on);
      if (on) btn.setAttribute('aria-current', 'true');
      else btn.removeAttribute('aria-current');
    });
  };
  const beginPlayback = () => {
    // Native controls stay hidden under the poster button until the first play,
    // so the overlay is clean. The controls attribute stays in markup for no-JS.
    demoVideo.controls = true;
    demoVideo.muted = false;
    screening.classList.add('is-playing');
    const promise = demoVideo.play();
    if (promise && typeof promise.catch === 'function') {
      promise.catch(() => {
        screening.classList.remove('is-playing');
        setVideoState('Paused');
      });
    }
  };

  if (playBtn) {
    playBtn.addEventListener('click', () => {
      const nearEnd =
        Number.isFinite(demoVideo.duration) && demoVideo.duration - demoVideo.currentTime < 0.3;
      if (demoVideo.ended || nearEnd) {
        try {
          demoVideo.currentTime = 0;
        } catch {
          /* ignore */
        }
      }
      beginPlayback();
      try {
        demoVideo.focus({ preventScroll: true });
      } catch {
        /* ignore */
      }
    });
  }

  chapters.forEach((btn) => {
    btn.addEventListener('click', () => {
      const start = parseFloat(btn.dataset.seek) || 0;
      try {
        demoVideo.currentTime = start;
      } catch {
        /* ignore */
      }
      syncScreen();
      beginPlayback();
    });
  });

  demoVideo.addEventListener('play', () => {
    screening.classList.add('is-playing');
    if (playLabel) playLabel.textContent = PLAY_LABEL;
    setVideoState('Playing');
  });
  demoVideo.addEventListener('playing', () => setVideoState('Playing'));
  demoVideo.addEventListener('waiting', () => setVideoState('Buffering'));
  demoVideo.addEventListener('pause', () => {
    if (!demoVideo.ended) setVideoState(demoVideo.currentTime > 0.05 ? 'Paused' : 'Ready');
  });
  demoVideo.addEventListener('ended', () => {
    screening.classList.remove('is-playing');
    demoVideo.controls = false;
    if (playLabel) playLabel.textContent = REPLAY_LABEL;
    setVideoState('Ended');
    syncScreen();
  });
  ['timeupdate', 'seeking', 'seeked', 'loadedmetadata', 'durationchange'].forEach((evt) =>
    demoVideo.addEventListener(evt, syncScreen)
  );

  // Hero and Start "Watch the demo" buttons: start playback in the click
  // gesture (so sound is allowed everywhere), then bring the player on screen
  // if it is not already fully visible.
  const triggers = $$('[data-play-demo]');
  const startFromTrigger = () => {
    const nearEnd =
      Number.isFinite(demoVideo.duration) && demoVideo.duration - demoVideo.currentTime < 0.3;
    if (demoVideo.ended || nearEnd) {
      try {
        demoVideo.currentTime = 0;
      } catch {
        /* ignore */
      }
    }
    beginPlayback();
    const rect = screening.getBoundingClientRect();
    const inView = rect.top >= 68 && rect.bottom <= window.innerHeight + 2;
    if (!inView) {
      const y = Math.max(0, window.scrollY + rect.top - 92);
      if (lenis) lenis.scrollTo(y, { duration: 1.05 });
      else window.scrollTo({ top: y, behavior: reduced ? 'auto' : 'smooth' });
    }
  };
  triggers.forEach((el) =>
    el.addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();
      startFromTrigger();
    })
  );

  demoVideo.controls = false;
  syncScreen();
}

/* --------------------------------------------------------------------------
   hero player: subtle 3D tilt toward the pointer (fine pointers only)
   -------------------------------------------------------------------------- */
const finePointer = window.matchMedia('(pointer: fine) and (hover: hover)');
const heroPlayer = $('.hero-player');
const heroScreen = heroPlayer ? $('.screening', heroPlayer) : null;
if (heroPlayer && heroScreen && finePointer.matches && !reduced) {
  let tiltRaf = null;
  let tx = 0;
  let ty = 0;
  let cx = 0;
  let cy = 0;

  const renderTilt = () => {
    tiltRaf = null;
    // Ease to flat while the video plays so the picture stays crisp.
    const playing = heroScreen.classList.contains('is-playing');
    const targetX = playing ? 0 : tx;
    const targetY = playing ? 0 : ty;
    cx += (targetX - cx) * 0.12;
    cy += (targetY - cy) * 0.12;
    const settle = Math.abs(targetX) < 0.002 && Math.abs(targetY) < 0.002;
    const rx = -cy * 2.2;
    const ry = cx * 3.0;
    if (settle && Math.abs(rx) < 0.012 && Math.abs(ry) < 0.012) {
      cx = 0;
      cy = 0;
      heroScreen.style.transform = '';
      return;
    }
    heroScreen.style.transform = `rotateX(${rx.toFixed(3)}deg) rotateY(${ry.toFixed(3)}deg)`;
    tiltRaf = requestAnimationFrame(renderTilt);
  };
  const kickTilt = () => {
    if (tiltRaf === null) tiltRaf = requestAnimationFrame(renderTilt);
  };

  heroPlayer.addEventListener('pointermove', (e) => {
    if (e.pointerType === 'touch') return;
    const r = heroPlayer.getBoundingClientRect();
    tx = clamp(((e.clientX - r.left) / r.width) * 2 - 1, -1, 1);
    ty = clamp(((e.clientY - r.top) / r.height) * 2 - 1, -1, 1);
    kickTilt();
  });
  heroPlayer.addEventListener('pointerleave', () => {
    tx = 0;
    ty = 0;
    kickTilt();
  });
  new MutationObserver(kickTilt).observe(heroScreen, {
    attributes: true,
    attributeFilter: ['class'],
  });
}

/* --------------------------------------------------------------------------
   custom redline cursor (fine pointers only)
   -------------------------------------------------------------------------- */
const cursor = $('.cursor');
if (cursor && finePointer.matches && !reduced) {
  document.body.classList.add('has-cursor');
  const ring = $('.cursor-ring', cursor);
  const dot = $('.cursor-dot', cursor);
  let mx = window.innerWidth / 2;
  let my = window.innerHeight / 2;
  let rx = mx;
  let ry = my;
  let cursorRaf = null;
  let cursorVisible = false;

  const renderCursor = () => {
    cursorRaf = null;
    rx += (mx - rx) * 0.2;
    ry += (my - ry) * 0.2;
    ring.style.transform = `translate3d(${rx}px, ${ry}px, 0)`;
    dot.style.transform = `translate3d(${mx}px, ${my}px, 0)`;
    if (Math.abs(mx - rx) > 0.1 || Math.abs(my - ry) > 0.1) {
      cursorRaf = requestAnimationFrame(renderCursor);
    }
  };
  const kickCursor = () => {
    if (cursorRaf === null) cursorRaf = requestAnimationFrame(renderCursor);
  };

  window.addEventListener(
    'pointermove',
    (e) => {
      if (e.pointerType === 'touch') return;
      mx = e.clientX;
      my = e.clientY;
      if (!cursorVisible) {
        cursorVisible = true;
        rx = mx;
        ry = my;
        cursor.style.opacity = '1';
      }
      cursor.classList.toggle('is-light', navOnInk);
      const target = e.target instanceof Element ? e.target : null;
      cursor.classList.toggle('is-native', Boolean(target && target.closest('.demo-video')));
      const hover = target ? target.closest('a, button, [role="tab"], .feature-card, .doc-paper, .pr-card, .provider-chips button') : null;
      cursor.classList.toggle('is-hover', Boolean(hover));
      kickCursor();
    },
    { passive: true }
  );
  document.addEventListener('pointerleave', () => {
    cursorVisible = false;
    cursor.style.opacity = '0';
  });
  document.addEventListener('pointerenter', () => {
    cursorVisible = true;
    cursor.style.opacity = '1';
  });
  window.addEventListener('pointerdown', () => cursor.classList.add('is-down'), { passive: true });
  window.addEventListener('pointerup', () => cursor.classList.remove('is-down'), { passive: true });
}

/* --------------------------------------------------------------------------
   pilot form: /api/waitlist submission and status states
   -------------------------------------------------------------------------- */
const pilotForm = $('[data-pilot-form]');
if (pilotForm) {
  const emailInput = $('#pilot-email', pilotForm);
  const companyInput = $('#pilot-company', pilotForm);
  const honeypotInput = $('#pilot-website', pilotForm);
  const submitBtn = $('[data-pilot-submit]', pilotForm);
  const submitLabel = $('[data-pilot-submit-label]', pilotForm);
  const statusEl = $('[data-pilot-status]', pilotForm);
  const DEFAULT_SUBMIT_LABEL = submitLabel ? submitLabel.textContent : 'Request a pilot briefing';

  const setPilotStatus = (message, state = '') => {
    if (!statusEl) return;
    statusEl.textContent = message;
    if (state) statusEl.dataset.state = state;
    else delete statusEl.dataset.state;
  };

  pilotForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (!emailInput || !submitBtn) return;
    const email = emailInput.value.trim();
    const company = companyInput ? companyInput.value.trim() : '';
    const website = honeypotInput ? honeypotInput.value : '';
    const wasFocused = document.activeElement === submitBtn;
    submitBtn.disabled = true;
    submitBtn.setAttribute('aria-busy', 'true');
    if (submitLabel) submitLabel.textContent = 'Sending...';
    setPilotStatus('Sending your request...');
    try {
      const response = await fetch('/api/waitlist', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, company, website }),
      });
      let data = null;
      try {
        data = await response.json();
      } catch {
        data = null;
      }
      if (response.status === 200 && data && data.ok) {
        if (data.alreadyRegistered) {
          setPilotStatus('You are already on the list. We will email you about pilots and launches.', 'success');
        } else {
          setPilotStatus(
            'Thanks. Your request has been received. We will email you about a pilot briefing.',
            'success',
          );
        }
        pilotForm.reset();
      } else if (response.status === 400) {
        const message =
          data && typeof data.error === 'string' && data.error.trim()
            ? data.error
            : 'Please check the form and try again.';
        setPilotStatus(message, 'error');
      } else if (response.status === 429) {
        setPilotStatus('Too many requests. Please wait a minute and try again.', 'error');
      } else {
        const message =
          data && typeof data.error === 'string' && data.error.trim()
            ? data.error
            : 'Something went wrong. Please try again, or email abhishek@getrulebook.com.';
        setPilotStatus(message, 'error');
      }
    } catch {
      setPilotStatus('Network error. Please try again, or email abhishek@getrulebook.com.', 'error');
    } finally {
      submitBtn.disabled = false;
      submitBtn.removeAttribute('aria-busy');
      if (submitLabel) submitLabel.textContent = DEFAULT_SUBMIT_LABEL;
      if (wasFocused) {
        try {
          submitBtn.focus({ preventScroll: true });
        } catch {
          /* ignore */
        }
      }
    }
  });
}

/* --------------------------------------------------------------------------
   reduced-motion changes at runtime
   -------------------------------------------------------------------------- */
reduceQuery.addEventListener?.('change', (event) => {
  reduced = event.matches;
  if (reduced && lenis) {
    lenis.destroy();
    lenis = null;
  }
});

/* run once now that every observer is wired */
updateScrollUI();
