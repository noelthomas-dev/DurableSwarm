// Progressive behaviour for Systems of Intelligence portal.
// Every page is complete static HTML without JS; all heavy work boots after load + idle.
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const Q = new URLSearchParams(location.search);
const SCRUB = Q.has('t');
const REDUCED = matchMedia('(prefers-reduced-motion: reduce)').matches;
if (SCRUB) document.documentElement.classList.add('scrub');

const store = {
  get(k, d) {
    try {
      const v = localStorage.getItem('soi.' + k);
      return v == null ? d : JSON.parse(v);
    } catch {
      return d;
    }
  },
  set(k, v) {
    try {
      localStorage.setItem('soi.' + k, JSON.stringify(v));
    } catch {}
  },
  clear() {
    try {
      Object.keys(localStorage)
        .filter((k) => k.startsWith('soi.'))
        .forEach((k) => localStorage.removeItem(k));
    } catch {}
  },
};

function rng(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let x = a;
    x = Math.imul(x ^ (x >>> 15), x | 1);
    x ^= x + Math.imul(x ^ (x >>> 7), x | 61);
    return ((x ^ (x >>> 14)) >>> 0) / 4294967296;
  };
}

const idle = (f) => (window.requestIdleCallback ? requestIdleCallback(f, { timeout: 600 }) : setTimeout(f, 60));
const whenIdleAfterLoad = (f) => {
  if (document.readyState === 'complete') idle(f);
  else addEventListener('load', () => idle(f), { once: true });
};

// ---------------- Local memory (reading position, team token, visit count) ----------------
let visits = 1;
let reading = null;
let memDone = false;

function initMemory() {
  if (memDone) return;
  memDone = true;
  if (!SCRUB) {
    let v = store.get('visits', 0);
    if (!sessionStorage.getItem('soi.s')) {
      v += 1;
      store.set('visits', v);
      store.set('prev', store.get('last', null));
      store.set('last', Date.now());
      sessionStorage.setItem('soi.s', '1');
    }
    visits = v || 1;
  }
  $$('.forget').forEach((btn) =>
    btn.addEventListener('click', () => {
      store.clear();
      sessionStorage.removeItem('soi.s');
      btn.textContent = 'Cleared';
      setTimeout(() => location.reload(), 300);
    }),
  );

  reading = store.get('reading', null);
  const pill = $('.pill');
  if (pill && reading && !SCRUB && !document.body.dataset.article) {
    const titleEl = $('.pill .t', pill);
    const linkEl = $('.pill a', pill);
    if (titleEl && linkEl) {
      titleEl.textContent = reading.title;
      linkEl.href = `${reading.url}#resume`;
      setTimeout(() => pill.classList.add('on'), 1200);
      $('.pill button', pill)?.addEventListener('click', () => pill.classList.remove('on'));
    }
  }
  if (document.body.dataset.article) initArticle();
}

if (SCRUB) initMemory();
else whenIdleAfterLoad(initMemory);

// ---------------- Mobile nav drawer ----------------
const mobBtn = $('.nav-mob');
const mobDrawer = $('.mob-drawer');
function closeMobDrawer() {
  if (!mobBtn || !mobDrawer || mobDrawer.hidden) return;
  mobDrawer.hidden = true;
  mobBtn.setAttribute('aria-expanded', 'false');
  mobBtn.textContent = 'Menu';
}
if (mobBtn && mobDrawer) {
  mobBtn.addEventListener('click', () => {
    const open = !mobDrawer.hidden;
    mobDrawer.hidden = open;
    mobBtn.setAttribute('aria-expanded', String(!open));
    mobBtn.textContent = open ? 'Menu' : 'Close';
  });
  mobDrawer.addEventListener('click', (e) => {
    if (e.target.closest('a')) closeMobDrawer();
  });
  addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !mobDrawer.hidden) closeMobDrawer();
  });
}

// ---------------- Persistent WebGL2 planetary horizon (OffscreenCanvas worker) ----------------
const horizonCanvas = $('.horizon-bg');
if (horizonCanvas) {
  const bootField = async () => {
    initMemory();
    const size = () => ({ w: innerWidth, h: innerHeight, dpr: devicePixelRatio || 1 });
    const progress = () => {
      if (SCRUB) return Math.min(1, Math.max(0, +Q.get('p') || 0));
      const maxY = Math.max(1, document.documentElement.scrollHeight - innerHeight);
      return Math.min(1, Math.max(0, scrollY / maxY));
    };
    const scale = innerWidth < 700 ? 0.72 : 0.56;

    if ('transferControlToOffscreen' in horizonCanvas && typeof Worker !== 'undefined') {
      try {
        const off = horizonCanvas.transferControlToOffscreen();
        const w = new Worker(new URL('./field-worker.js', import.meta.url), { type: 'module' });
        w.onmessage = ({ data: m }) => {
          if (m.type === 'ready') document.documentElement.dataset.fieldReady = '1';
          else if (m.type === 'fail') horizonCanvas.classList.add('horizon-fallback');
        };
        w.onerror = () => {
          horizonCanvas.classList.add('horizon-fallback');
        };
        w.postMessage(
          {
            type: 'init',
            canvas: off,
            size: size(),
            seed: 1212,
            scale,
            visits,
            reduced: REDUCED,
            scrub: SCRUB ? { t: +Q.get('t'), p: progress() } : null,
          },
          [off],
        );
        if (SCRUB) return;
        let queued = false;
        addEventListener(
          'scroll',
          () => {
            if (queued) return;
            queued = true;
            requestAnimationFrame(() => {
              queued = false;
              w.postMessage({ type: 'progress', p: progress() });
            });
          },
          { passive: true },
        );
        addEventListener(
          'resize',
          () => {
            w.postMessage({ type: 'resize', size: size() });
            w.postMessage({ type: 'progress', p: progress() });
          },
          { passive: true },
        );
        document.addEventListener('visibilitychange', () => w.postMessage({ type: 'visible', v: !document.hidden }));
        return;
      } catch {
        horizonCanvas.classList.add('horizon-fallback');
        return;
      }
    }

    const { createField } = await import('./field.js');
    let field = null;
    try {
      field = await createField(horizonCanvas, { seed: 1212, scale });
    } catch {}
    if (!field) {
      horizonCanvas.classList.add('horizon-fallback');
      return;
    }
    if (SCRUB) {
      const n = Math.round(+Q.get('t') * 60);
      for (let i = 0; i < n; i++) field.step(progress());
      field.draw();
      document.documentElement.dataset.fieldReady = '1';
      return;
    }
    let pre = REDUCED ? 200 : Math.min(480, 120 + (visits - 1) * 120);
    let acc = 0;
    let last = performance.now();
    let tick = 0;
    let readySent = false;
    const skip = field.software ? 1 : 0;
    addEventListener('resize', () => field.resize(), { passive: true });
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden) {
        last = performance.now();
        requestAnimationFrame(loop);
      }
    });

    function loop(now) {
      if (document.hidden) return;
      acc += Math.min(0.1, (now - last) / 1000);
      last = now;
      const p = progress();
      if (pre > 0) {
        const k = Math.min(pre, 12);
        for (let i = 0; i < k; i++) field.step(p);
        pre -= k;
      }
      let steps = 0;
      while (acc >= 1 / 60 && steps < 2) {
        field.step(p);
        acc -= 1 / 60;
        steps++;
      }
      if (acc > 0.1) acc = 0;
      if (!(skip && tick % (skip + 1))) {
        field.draw();
        if (!readySent) {
          readySent = true;
          document.documentElement.dataset.fieldReady = '1';
        }
      }
      tick++;
      if (REDUCED && pre <= 0) return;
      requestAnimationFrame(loop);
    }
    requestAnimationFrame(loop);
  };
  if (SCRUB) bootField();
  else requestAnimationFrame(() => bootField());
}

// ---------------- Time-sliced procedural covers (Canvas2D, 4 ms frame pump) ----------------
function vnoise(r) {
  const g = new Float32Array(64 * 64).map(() => r() * Math.PI * 2);
  return (x, y) => {
    const xi = Math.floor(x) & 63;
    const yi = Math.floor(y) & 63;
    const xf = x - Math.floor(x);
    const yf = y - Math.floor(y);
    const s = (u) => u * u * (3 - 2 * u);
    const a = g[yi * 64 + xi];
    const b = g[yi * 64 + ((xi + 1) & 63)];
    const c = g[((yi + 1) & 63) * 64 + xi];
    const d = g[((yi + 1) & 63) * 64 + ((xi + 1) & 63)];
    const u = s(xf);
    const v = s(yf);
    return a * (1 - u) * (1 - v) + b * u * (1 - v) + c * (1 - u) * v + d * u * v;
  };
}

function* drawCover(cv) {
  const dpr = Math.min(devicePixelRatio || 1, 2);
  const w = cv.clientWidth;
  const h = cv.clientHeight;
  if (!w || !h) return;
  cv.width = Math.round(w * dpr);
  cv.height = Math.round(h * dpr);
  const c = cv.getContext('2d');
  c.scale(dpr, dpr);
  const seed = +cv.dataset.seed || 7;
  const r = rng(seed * 7919);
  const n = vnoise(r);
  const HUES = [
    [244, 197, 84],  // amber
    [91, 107, 230],  // indigo
    [232, 107, 107], // coral
    [136, 196, 238], // ice blue
    [224, 98, 69],   // vermilion
    [194, 214, 152], // sage
  ];
  const hue = HUES[seed % HUES.length];
  const acc = (a) => `rgba(${hue[0]},${hue[1]},${hue[2]},${a})`;
  const seam = 0.28 + r() * 0.42;
  const sc = 2.4 + r() * 2.2;
  const rot = r() * Math.PI * 2;
  const st = Math.max(3, w / 130);
  const count = Math.round(480 * Math.min(2.4, Math.max(1, w / 420)));

  c.fillStyle = '#06070a';
  c.fillRect(0, 0, w, h);
  c.lineCap = 'round';

  for (let i = 0; i < count; i++) {
    let x = r() * w * (seam + 0.05);
    let y = r() * h;
    const persist = r();
    c.beginPath();
    c.moveTo(x, y);
    for (let k = 0; k < 56; k++) {
      const ang = n((x / w) * sc + 11, (y / h) * sc + 7) * 1.65 + rot * 0.14;
      x += Math.cos(ang) * st + st * 0.32;
      y += Math.sin(ang) * st;
      c.lineTo(x, y);
      if (x > w || y < 0 || y > h) break;
      if (x < w * seam && k > 6 + persist * 10) break;
    }
    const right = x > w * seam;
    c.strokeStyle = right ? (persist > 0.88 ? acc(0.72) : 'rgba(239,236,230,.30)') : 'rgba(130,145,172,.18)';
    c.lineWidth = (right ? 0.85 : 0.6) * Math.min(1.5, st / 3);
    c.stroke();
    if ((i & 15) === 15) yield;
  }
  c.fillStyle = acc(0.92);
  c.fillRect(Math.round(w * seam), 0, 1, h);
  c.beginPath();
  c.arc(w * seam, h * (0.3 + r() * 0.4), 3.5, 0, Math.PI * 2);
  c.fill();
}

const coverJobs = [];
let coverRunning = false;
function pumpCovers() {
  const t0 = performance.now();
  while (coverJobs.length && performance.now() - t0 < 4) {
    if (coverJobs[0].next().done) coverJobs.shift();
  }
  if (coverJobs.length) requestAnimationFrame(pumpCovers);
  else coverRunning = false;
}
const scheduleCover = (gen) => {
  coverJobs.push(gen);
  if (!coverRunning) {
    coverRunning = true;
    requestAnimationFrame(pumpCovers);
  }
};
const covers = $$('canvas[data-seed]');
if (covers.length) {
  const io = new IntersectionObserver(
    (entries) =>
      entries.forEach((e) => {
        if (e.isIntersecting) {
          io.unobserve(e.target);
          scheduleCover(drawCover(e.target));
        }
      }),
    { rootMargin: '600px' },
  );
  covers.forEach((cv) => (SCRUB ? [...drawCover(cv)] : io.observe(cv)));
}

// ---------------- Explorable thesis figure (16-tick ring vs Durable Ground Segment) ----------------
const fig = $('.figure canvas');
function initFigure() {
  const range = $('.figure input');
  const boundaries = [0.22, 0.47, 0.72];
  let u = SCRUB ? 0.92 : 0.64;
  let auto = !SCRUB && !REDUCED;
  let dragging = false;

  const chatLoop = (x) => {
    let s = 0;
    for (const b of boundaries) if (x >= b) s = b;
    const d = x - s;
    return 0.1 + 0.56 * (1 - Math.exp(-d * 9.5));
  };
  const durableSwarm = (x) => {
    let v = 0.11;
    let last = 0;
    for (const b of [...boundaries, 1.01]) {
      const e = Math.min(x, b);
      v += 0.34 * (1 - Math.exp(-(e - last) * 7.2)) * (1 - v * 0.52);
      if (x < b) break;
      v -= 0.03;
      last = b;
    }
    return Math.min(0.95, v);
  };

  function draw() {
    const dpr = Math.min(devicePixelRatio || 1, 2);
    const w = fig.clientWidth;
    const h = fig.clientHeight;
    if (!w || !h) return;
    if (fig.width !== Math.round(w * dpr)) {
      fig.width = Math.round(w * dpr);
      fig.height = Math.round(h * dpr);
    }
    const c = fig.getContext('2d');
    c.setTransform(dpr, 0, 0, dpr, 0, 0);
    c.clearRect(0, 0, w, h);

    const L = 8;
    const R = w - 8;
    const T = 16;
    const Bo = h - 28;
    const X = (x) => L + x * (R - L);
    const Y = (y) => Bo - y * (Bo - T);

    c.strokeStyle = 'rgba(239,236,230,.10)';
    c.lineWidth = 1;
    for (let i = 0; i <= 4; i++) {
      c.beginPath();
      c.moveTo(L, Y(i / 4));
      c.lineTo(R, Y(i / 4));
      c.stroke();
    }

    c.font = '11px Mono, monospace';
    c.fillStyle = 'rgba(154,160,172,.92)';
    const fit = (txt, mw) => {
      if (c.measureText(txt).width <= mw) return txt;
      while (txt.length > 1 && c.measureText(txt + '…').width > mw) txt = txt.slice(0, -1);
      return txt + '…';
    };
    const bLabel = (fig.dataset.boundary || '16T RING').toUpperCase();
    for (const b of boundaries) {
      c.strokeStyle = 'rgba(239,236,230,.22)';
      c.setLineDash([3, 4]);
      c.beginPath();
      c.moveTo(X(b), T);
      c.lineTo(X(b), Bo);
      c.stroke();
      c.setLineDash([]);
      const next = boundaries.find((v) => v > b);
      const maxW = (next != null ? X(next) : R) - X(b) - 12;
      c.fillText(fit(bLabel, maxW), X(b) + 5, Bo + 16);
    }

    const trace = (fn, col, lw) => {
      c.strokeStyle = col;
      c.lineWidth = lw;
      c.beginPath();
      const lim = Math.floor(400 * u);
      for (let i = 0; i <= lim; i++) {
        const x = i / 400;
        if (i === 0) c.moveTo(X(x), Y(fn(x)));
        else c.lineTo(X(x), Y(fn(x)));
      }
      c.stroke();
    };
    trace(chatLoop, 'rgba(148,155,166,.92)', 1.5);
    trace(durableSwarm, '#f4c554', 2.2);

    c.fillStyle = '#f4c554';
    c.beginPath();
    c.arc(X(u), Y(durableSwarm(u)), 4.5, 0, Math.PI * 2);
    c.fill();
    c.fillStyle = '#949ba6';
    c.beginPath();
    c.arc(X(u), Y(chatLoop(u)), 3.5, 0, Math.PI * 2);
    c.fill();
    c.strokeStyle = 'rgba(244,197,84,.36)';
    c.beginPath();
    c.moveTo(X(u), T);
    c.lineTo(X(u), Bo);
    c.stroke();
  }

  const set = (v) => {
    u = Math.min(1, Math.max(0.03, v));
    if (range) range.value = String(Math.round(u * 1000));
    draw();
  };
  range?.addEventListener('input', () => {
    auto = false;
    set(Number(range.value) / 1000);
  });
  const pos = (e) => {
    const rect = fig.getBoundingClientRect();
    set((e.clientX - rect.left) / Math.max(1, rect.width));
  };
  fig.addEventListener('pointerdown', (e) => {
    auto = false;
    dragging = true;
    fig.setPointerCapture(e.pointerId);
    pos(e);
  });
  fig.addEventListener('pointermove', (e) => {
    if (dragging) pos(e);
  });
  fig.addEventListener('pointerup', () => {
    dragging = false;
  });

  let vis = false;
  let t0 = null;
  let lastPaint = 0;
  let scrolling = false;
  let scrollTm = 0;
  addEventListener(
    'scroll',
    () => {
      scrolling = true;
      clearTimeout(scrollTm);
      scrollTm = setTimeout(() => {
        scrolling = false;
        if (vis && auto) requestAnimationFrame(play);
      }, 180);
    },
    { passive: true },
  );
  function play(now) {
    if (!auto || !vis || scrolling) return;
    t0 ??= now;
    if (now - lastPaint >= 48) {
      lastPaint = now;
      set(0.05 + (((now - t0) / 9500) % 1) * 0.94);
    }
    requestAnimationFrame(play);
  }
  new IntersectionObserver(([e]) => {
    vis = e.isIntersecting;
    if (vis && auto && !scrolling) requestAnimationFrame(play);
  }).observe(fig);
  addEventListener('resize', draw, { passive: true });
  set(u);
}

if (fig) {
  if (SCRUB) {
    initFigure();
  } else {
    const arm = () => {
      const fio = new IntersectionObserver(
        ([e]) => {
          if (e.isIntersecting) {
            fio.disconnect();
            requestAnimationFrame(initFigure);
          }
        },
        { rootMargin: '200px' },
      );
      fio.observe(fig);
    };
    whenIdleAfterLoad(arm);
  }
}

// ---------------- Article TOC & pixel-exact reading memory ----------------
function initArticle() {
  const id = document.body.dataset.article;
  const title = document.body.dataset.title || document.title;
  const url = location.pathname;
  const hs = $$('.article .text h2[id]');
  const links = $$('.toc a');

  if (hs.length && links.length) {
    const tio = new IntersectionObserver(
      (entries) =>
        entries.forEach((e) => {
          if (e.isIntersecting) {
            links.forEach((a) => a.classList.toggle('on', a.getAttribute('href') === '#' + e.target.id));
          }
        }),
      { rootMargin: '-25% 0px -65% 0px' },
    );
    hs.forEach((h) => tio.observe(h));
  }

  const blocks = $$('.article .text > *');
  if (location.hash === '#resume' && reading?.id === id && blocks[reading.k]) {
    document.fonts.ready.then(() =>
      requestAnimationFrame(() => {
        scrollTo({ top: blocks[reading.k].getBoundingClientRect().top + scrollY + reading.o, behavior: 'instant' });
      }),
    );
  }

  const save = () => {
    const maxY = Math.max(1, document.documentElement.scrollHeight - innerHeight);
    const frac = scrollY / maxY;
    const k = blocks.findIndex((el) => el.getBoundingClientRect().bottom > 0);
    if (frac > 0.06 && frac < 0.94 && k >= 0) {
      store.set('reading', { id, title, url, k, o: -blocks[k].getBoundingClientRect().top });
    } else if (frac >= 0.94 && store.get('reading')?.id === id) {
      store.set('reading', null);
    }
  };
  let tm = 0;
  addEventListener(
    'scroll',
    () => {
      clearTimeout(tm);
      tm = setTimeout(save, 250);
    },
    { passive: true },
  );
  addEventListener('pagehide', save);
  if (location.hash !== '#resume') save();
}

// ---------------- Token workbench, copy buttons, .mcp.json download ----------------
const escHtml = (s) =>
  String(s ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');

async function copyText(txt) {
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(txt);
      return true;
    } catch {}
  }
  try {
    const ta = document.createElement('textarea');
    ta.value = txt;
    ta.setAttribute('readonly', '');
    ta.style.cssText = 'position:fixed;left:-9999px;top:0;opacity:0';
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand('copy');
    ta.remove();
    return ok;
  } catch {
    return false;
  }
}

function initTokenWorkbench() {
  const tokenInput = $('#team-token-input');
  let saved = store.get('token', '');
  const activeToken = () => {
    const raw = tokenInput ? tokenInput.value : saved;
    return (raw || '').trim() || 'sr-YOUR-TEAM-TOKEN';
  };

  const applyToken = () => {
    const tok = activeToken();
    $$('[data-tpl]').forEach((el) => {
      el.textContent = el.dataset.tpl.replaceAll('{{TOKEN}}', tok);
    });
  };

  if (tokenInput) {
    if (saved) tokenInput.value = saved;
    tokenInput.addEventListener('input', () => {
      saved = tokenInput.value.trim();
      store.set('token', saved);
      applyToken();
    });
  }
  applyToken();

  const dlMcp = $('#download-mcp-json');
  if (dlMcp) {
    dlMcp.addEventListener('click', () => {
      const base = dlMcp.dataset.base || 'https://<MATCH_SERVER>';
      const payload = {
        mcpServers: {
          spacerace: {
            type: 'http',
            url: `${base}/mcp`,
            headers: { Authorization: `Bearer ${activeToken()}` },
          },
        },
      };
      const blob = new Blob([JSON.stringify(payload, null, 2) + '\n'], { type: 'application/json' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = '.mcp.json';
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 500);
    });
  }
}
initTokenWorkbench();

// Copy buttons work on every page
document.addEventListener('click', async (e) => {
  const btn = e.target.closest('[data-copy]');
  if (!btn) return;
  const target = btn.closest('.codeblock')?.querySelector('pre code');
  const txt = target ? target.textContent || '' : btn.dataset.copy || '';
  if (await copyText(txt)) {
    const prev = btn.dataset.copyPrev || btn.textContent;
    btn.dataset.copyPrev = prev;
    btn.textContent = 'Copied';
    clearTimeout(btn._copyTm);
    btn._copyTm = setTimeout(() => (btn.textContent = prev), 1400);
  }
});

// ---------------- Docs & API interactive filters (endpoints + 48 actions) ----------------
const langTabs = $$('[data-lang-tab]');
if (langTabs.length) {
  langTabs.forEach((tab) =>
    tab.addEventListener('click', () => {
      const lang = tab.dataset.langTab;
      langTabs.forEach((t) => t.setAttribute('aria-pressed', String(t === tab)));
      $$('[data-lang-pane]').forEach((pane) => {
        pane.hidden = pane.dataset.langPane !== lang;
      });
    }),
  );
}

const epChips = $$('[data-ep-filter]');
const epExpandBtn = $('[data-ep-toggle-all]');
const syncEpExpandBtn = () => {
  if (!epExpandBtn) return;
  const visible = $$('.ep-row:not([hidden]) details.ep-details');
  const allOpen = visible.length > 0 && visible.every((d) => d.open);
  epExpandBtn.textContent = allOpen ? 'Collapse all' : 'Expand all';
  epExpandBtn.setAttribute('aria-pressed', String(allOpen));
};
if (epChips.length) {
  epChips.forEach((ch) =>
    ch.addEventListener('click', () => {
      epChips.forEach((c) => c.setAttribute('aria-pressed', String(c === ch)));
      const g = ch.dataset.epFilter;
      $$('[data-ep-group]').forEach((row) => {
        row.hidden = !(g === 'All' || row.dataset.epGroup === g);
      });
      syncEpExpandBtn();
    }),
  );
}

if (epExpandBtn) {
  epExpandBtn.addEventListener('click', () => {
    const visible = $$('.ep-row:not([hidden]) details.ep-details');
    const anyClosed = visible.some((d) => !d.open);
    visible.forEach((d) => {
      d.open = anyClosed;
    });
    syncEpExpandBtn();
  });
}

const actChips = $$('[data-act-filter]');
const actSearch = $('#action-filter-input');
const actCount = $('#action-count');
if (actChips.length || actSearch) {
  let activeDomain = 'All';
  const applyActions = () => {
    const q = (actSearch?.value || '').trim().toLowerCase();
    let shown = 0;
    $$('[data-act-domain]').forEach((row) => {
      const domOk = activeDomain === 'All' || row.dataset.actDomain === activeDomain;
      const txtOk = !q || row.dataset.actSearch.includes(q);
      const vis = domOk && txtOk;
      row.hidden = !vis;
      if (vis) shown++;
    });
    if (actCount) actCount.textContent = `${shown} of 48 actions`;
  };
  actChips.forEach((ch) =>
    ch.addEventListener('click', () => {
      actChips.forEach((c) => c.setAttribute('aria-pressed', String(c === ch)));
      activeDomain = ch.dataset.actFilter || 'All';
      applyActions();
    }),
  );
  actSearch?.addEventListener('input', applyActions);
}

// ---------------- Lazy Command-K Search Modal & Venue Modal ----------------
const searchDialog = $('#search-modal');
const searchInput = $('#search-input');
const searchResults = $('#search-results');
const venueModal = $('#venue-modal');
let searchIndex = null;
let lastSearchTrigger = null;
let lastVenueTrigger = null;

function closeVenue(restoreFocus = true) {
  if (!venueModal || venueModal.hidden) return;
  venueModal.hidden = true;
  document.body.style.overflow = '';
  if (restoreFocus && lastVenueTrigger && typeof lastVenueTrigger.focus === 'function') lastVenueTrigger.focus();
}

function closeSearch(restoreFocus = true) {
  if (!searchDialog || searchDialog.hidden) return;
  searchDialog.hidden = true;
  document.body.style.overflow = '';
  if (restoreFocus && lastSearchTrigger && typeof lastSearchTrigger.focus === 'function') lastSearchTrigger.focus();
}

async function ensureSearchIndex() {
  if (searchIndex) return searchIndex;
  try {
    const res = await fetch('/search-index.json');
    if (res.ok) searchIndex = await res.json();
  } catch {}
  return searchIndex || [];
}

function renderSearch(q) {
  if (!searchResults || !searchIndex) return;
  const term = q.trim().toLowerCase();
  const hits = term
    ? searchIndex.filter((it) => it.q.includes(term)).slice(0, 14)
    : searchIndex.slice(0, 10);
  if (!hits.length) {
    searchResults.innerHTML = '<p class="search-empty mono">No matching entries.</p>';
    return;
  }
  searchResults.innerHTML = hits
    .map(
      (it) =>
        `<a class="search-hit" href="${escHtml(it.href)}"><span class="mono mut">${escHtml(it.cat)}</span><strong>${escHtml(it.title)}</strong><span class="mut">${escHtml(it.sub)}</span></a>`,
    )
    .join('');
}

async function openSearch(trigger) {
  if (!searchDialog) return;
  closeMobDrawer();
  closeVenue(false);
  lastSearchTrigger = trigger || document.activeElement;
  searchDialog.hidden = false;
  document.body.style.overflow = 'hidden';
  await ensureSearchIndex();
  renderSearch(searchInput?.value || '');
  searchInput?.focus();
}

$$('[data-open-search]').forEach((b) => b.addEventListener('click', () => openSearch(b)));
$$('[data-close-search]').forEach((b) => b.addEventListener('click', () => closeSearch(true)));
searchResults?.addEventListener('click', (e) => {
  if (e.target.closest('.search-hit')) closeSearch(false);
});
searchInput?.addEventListener('input', () => renderSearch(searchInput.value));
addEventListener('keydown', (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault();
    if (searchDialog?.hidden) openSearch();
    else closeSearch(true);
  } else if (e.key === 'Escape' && searchDialog && !searchDialog.hidden) {
    closeSearch(true);
  }
});

if (venueModal) {
  const openVenue = (trigger) => {
    closeMobDrawer();
    closeSearch(false);
    lastVenueTrigger = trigger || document.activeElement;
    venueModal.hidden = false;
    document.body.style.overflow = 'hidden';
    const closeBtn = $('button[data-close-venue]', venueModal);
    if (closeBtn) setTimeout(() => closeBtn.focus(), 10);
  };
  $$('[data-open-venue]').forEach((el) =>
    el.addEventListener('click', (e) => {
      e.preventDefault();
      openVenue(el);
    }),
  );
  $$('[data-close-venue]', venueModal).forEach((el) => el.addEventListener('click', () => closeVenue(true)));
  addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !venueModal.hidden) closeVenue(true);
  });
  const copyAddr = $('[data-copy-address]', venueModal);
  if (copyAddr) {
    copyAddr.addEventListener('click', async () => {
      if (await copyText(copyAddr.dataset.copyAddress || '')) {
        const prev = copyAddr.dataset.copyPrev || copyAddr.textContent;
        copyAddr.dataset.copyPrev = prev;
        copyAddr.textContent = 'Copied';
        clearTimeout(copyAddr._copyTm);
        copyAddr._copyTm = setTimeout(() => (copyAddr.textContent = prev), 1400);
      }
    });
  }
}
