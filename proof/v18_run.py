#!/usr/bin/env python3
"""v18 verification orchestrator — drives headless Chromium via v18_verify_cdp.mjs.
Sessions (fresh Chrome profile each — the SW is cache-first, so a reused
profile would serve a stale shell):
 S1 1440x900: fonts test(1), rail/chip fit, readout values, hover, tasks, regress, pulse, lanes
 S2 1142x576: calendar fit with 0 and 5 tasks (judge test 4)
 S3 1440x700: fit
 S4 390x844: icon-only rail, chip 2+1 wrap (judge test 3), cal fit
 S5 reduced motion
 S6 hardened file boot check
Raw outputs to /tmp/v18work/*.out.json; proof PNGs into proof/.
"""
import json, subprocess, sys, os

W = "/tmp/v18work"
RAW = f"{W}/raw"
PROOF = "/home/hatch/workspace/new-tab-hud-src/proof"
CDP = f"{PROOF}/v18_verify_cdp.mjs"
URL = "http://localhost:8901/"
URLH = "http://localhost:8901/index.hardened.html"
os.makedirs(RAW, exist_ok=True)
for s in ("s1", "s2", "s3", "s4", "s5", "s6"):
    os.makedirs(f"{W}/profiles/{s}", exist_ok=True)

E_SEED = """(() => {
  const tasks=[{id:'v18-task-1', text:'v18 glyph task', done:false},{id:'v18-task-2', text:'v18 delete-me', done:false}];
  localStorage.setItem('hud_tasks', JSON.stringify(tasks));
  localStorage.setItem('hud_calendar_selection', '2026-12-15');
  return { seeded: tasks.map(t=>t.text), sel: '2026-12-15' }; })()"""

E_SEED_SEL = """((iso) => { localStorage.setItem('hud_calendar_selection', iso); return iso; })(__ISO__)"""

E_SEED_TASKS = """((n) => {
  const tasks = Array.from({length: n}, (_, i) => ({id: 'v18-t'+i, text: 'v18 task ' + (i+1), done: false}));
  localStorage.setItem('hud_tasks', JSON.stringify(tasks));
  localStorage.setItem('hud_calendar_selection', '2026-12-15');
  return n; })(__N__)"""

E_BOOT = """(async () => {
  const sleep = ms => new Promise(r=>setTimeout(r,ms));
  const t0 = Date.now();
  let envV = '';
  while (Date.now() - t0 < 8000) {
    const el = document.querySelector('.env-row .env-v');
    envV = el ? el.textContent.trim() : '';
    if (/^\\d+\\.\\d MBPS$/.test(envV)) break;
    await sleep(500);
  }
  await document.fonts.ready;
  const cv = document.getElementById('bg-canvas');
  const ring = document.querySelector('.ringbox').getBoundingClientRect();
  return { booted: window.__hudBooted, envV, waitedMs: Date.now()-t0,
    ring: [ring.width, ring.height, ring.left+ring.width/2, ring.top+ring.height/2],
    geomKeys: cv.dataset.bgGeom ? Object.keys(JSON.parse(cv.dataset.bgGeom)).filter(k=>/^\\d+$/.test(k)).length : null,
    flow: cv.dataset.bgFlow,
    time: document.querySelector('.face-time').textContent,
    tasks: document.querySelectorAll('.tasks-list li.task').length };
})()"""

E_FONTS_FIT = """(async () => {
  await document.fonts.ready;
  const cs = (el, p) => getComputedStyle(el)[p];
  const R = (el) => { const b = el.getBoundingClientRect(); return [+(b.left).toFixed(1), +(b.top).toFixed(1), +(b.width).toFixed(1), +(b.height).toFixed(1)]; };
  const fonts = {
    raj16: document.fonts.check('16px Rajdhani'),
    stm11: document.fonts.check('11px "Share Tech Mono"'),
    stm20: document.fonts.check('20px "Share Tech Mono"'),
    raj13: document.fonts.check('700 13px Rajdhani'),
    stm13: document.fonts.check('13px "Share Tech Mono"'),
    loaded: [...document.fonts].map(f => f.family + ' ' + f.weight + ' ' + f.status),
  };
  // rail
  const row = document.querySelector('.rail-row');
  const chip = document.querySelector('.rail-chip');
  const name = [...document.querySelectorAll('.rail-name')].find(e => e.textContent === 'Gmail');
  const dom = [...document.querySelectorAll('.rail-dom')].find(e => e.textContent === 'mail.google.com');
  const dot = document.querySelector('.rail-dot');
  const dots = [...document.querySelectorAll('.rail-dot')].map(d => getComputedStyle(d).backgroundColor);
  const rail = {
    rowH: R(row)[3], tile: [chip.getBoundingClientRect().width, chip.getBoundingClientRect().height],
    tileClip: cs(chip, 'clipPath').slice(0, 60),
    tileBorder: cs(chip, 'borderTopWidth') + '/' + cs(chip, 'borderTopStyle'),
    nameFont: cs(name, 'fontFamily').slice(0, 30) + ' ' + cs(name, 'fontSize') + '/' + cs(name, 'fontWeight') + ' ls=' + cs(name, 'letterSpacing'),
    domFont: cs(dom, 'fontFamily').slice(0, 30) + ' ' + cs(dom, 'fontSize') + ' op=' + cs(dom, 'opacity'),
    domScroll: dom.scrollWidth, domClient: dom.clientWidth,
    domAvail: dom.parentElement.clientWidth, domMargin: dom.parentElement.clientWidth - dom.scrollWidth,
    dot: [dot.getBoundingClientRect().width, dot.getBoundingClientRect().height, cs(dot, 'backgroundColor'), cs(dot, 'bottom'), cs(dot, 'right')],
    dotsAll: dots,
    linkTitle: document.querySelector('.rail-link').getAttribute('title'),
    linkAria: document.querySelector('.rail-link').getAttribute('aria-label'),
    addClip: cs(document.querySelector('.rail-chip--add'), 'clipPath').slice(0, 40),
    addBorderStyle: cs(document.querySelector('.rail-chip--add'), 'borderTopStyle'),
    editBtn: (() => { const b = document.querySelector('.btn-bracket'); const c = getComputedStyle(b); return { text: b.textContent, font: c.fontFamily.slice(0,20) + ' ' + c.fontSize + '/' + c.fontWeight, ls: c.letterSpacing, bg: c.backgroundColor }; })(),
    note: (() => { const n = document.querySelector('.rail-note'); const c = getComputedStyle(n); return { text: n.textContent, font: c.fontFamily.slice(0,20) + ' ' + c.fontSize, op: c.opacity }; })(),
    hex: (() => { const h = document.querySelector('.hexdump'); const c = getComputedStyle(h); return { font: c.fontFamily.slice(0,20) + ' ' + c.fontSize, ls: c.letterSpacing, borderTop: c.borderTopWidth + ' ' + c.borderTopStyle, lines: [...h.querySelectorAll('.hex-line')].map(e => e.textContent) }; })(),
    storageOrder: [...document.querySelector('.rail-storage').children].map(e => e.className),
  };
  // chips + fit probe
  const env = document.querySelector('section.env');
  const envContent = env.clientWidth - 32;
  const chips = [...document.querySelectorAll('.env-chip')].map(ch => {
    const v = ch.querySelector('.env-chip-v'), l = ch.querySelector('.env-chip-l');
    const cb = ch.getBoundingClientRect(), vb = v.getBoundingClientRect();
    return { label: l.textContent, value: v.textContent,
      chipW: +cb.width.toFixed(1), valScroll: v.scrollWidth, valClient: v.clientWidth,
      overflow: v.scrollWidth - v.clientWidth,
      valFont: getComputedStyle(v).fontFamily.slice(0,20) + ' ' + getComputedStyle(v).fontSize,
      labFont: getComputedStyle(l).fontFamily.slice(0,20) + ' ' + getComputedStyle(l).fontSize + ' op=' + getComputedStyle(l).opacity,
      chipClip: getComputedStyle(ch).clipPath.slice(0, 40) };
  });
  const probe = (txt, size) => { const s = document.createElement('span');
    s.style.cssText = 'font:400 ' + size + 'px "Share Tech Mono",ui-monospace,monospace;white-space:nowrap;position:absolute;visibility:hidden;';
    s.textContent = txt; document.body.appendChild(s);
    const w = s.getBoundingClientRect().width; s.remove(); return +w.toFixed(1); };
  const chipFit = {
    envContent, fixedOverhead: 62, valueBudget: envContent - 62,
    p13_13ch: probe('3G · 1.4 MBPS', 13), p13_14ch: probe('4G · 10.55 MBPS', 13),
    p14_13ch: probe('3G · 1.4 MBPS', 14), p14_14ch: probe('4G · 10.55 MBPS', 14),
    p12_14ch: probe('4G · 10.55 MBPS', 12),
  };
  // card headers + elevations
  const cards = {};
  for (const [key, sel] of [['env','section.env'],['cal','section.cal'],['tasks','section.tasks']]) {
    const el = document.querySelector(sel); const c = getComputedStyle(el);
    cards[key] = { filter: c.filter, inset: 'n/a', rect: R(el) };
  }
  cards.env.accent = (() => { const a = document.querySelector('.env-accent'); if (!a) return null; const b = a.getBoundingClientRect(); const c = getComputedStyle(a); return { h: b.height, left: +b.left.toFixed(1), right: +b.right.toFixed(1), bg: c.backgroundColor }; })();
  cards.env.lbl = (() => { const l = document.querySelector('section.env .lbl-t'); const c = getComputedStyle(l); return c.fontFamily.slice(0,20) + ' ' + c.fontSize + '/' + c.fontWeight + ' ls=' + c.letterSpacing; })();
  cards.cal.title = (() => { const t = document.querySelector('.cal-title'); const c = getComputedStyle(t); return c.fontFamily.slice(0,20) + ' ' + c.fontSize + '/' + c.fontWeight + ' ls=' + c.letterSpacing; })();
  cards.cal.dow = (() => { const d = document.querySelector('.cal-dow span'); const c = getComputedStyle(d); return c.fontFamily.slice(0,20) + ' ' + c.fontSize + '/' + c.fontWeight + ' ls=' + c.letterSpacing; })();
  cards.cal.day = (() => { const d = document.querySelector('.cal-day'); const c = getComputedStyle(d); return c.fontFamily.slice(0,20) + ' ' + c.fontSize + '/' + c.fontWeight; })();
  cards.tasks.h = (() => { const t = document.querySelector('.tasks-h'); const c = getComputedStyle(t); return c.fontFamily.slice(0,20) + ' ' + c.fontSize + '/' + c.fontWeight + ' ls=' + c.letterSpacing + ' tt=' + c.textTransform; })();
  cards.env.thr = (() => { const v = document.querySelector('.env-v'); const c = getComputedStyle(v); return c.fontFamily.slice(0,20) + ' ' + c.fontSize; })();
  cards.env.wxT = (() => { const t = document.querySelector('.env-wx-t'); if (!t) return null; const c = getComputedStyle(t); return c.fontFamily.slice(0,20) + ' ' + c.fontSize; })();
  // selected cell shape
  const sel = document.querySelector('.cal-day.sel');
  const today = document.querySelector('.cal-day.today');
  const selShape = sel ? { cls: sel.className, clip: getComputedStyle(sel).clipPath.slice(0,50), bg: getComputedStyle(sel).backgroundColor, filter: getComputedStyle(sel).filter, beforeBg: getComputedStyle(sel, '::before').background.slice(0,60) } : null;
  const todayShape = today ? { clip: getComputedStyle(today).clipPath.slice(0,50), bg: getComputedStyle(today).background.slice(0,50) } : null;
  return { fonts, rail, chips, chipFit, cards, selShape, todayShape,
    viewport: [window.innerWidth, window.innerHeight], docW: document.documentElement.scrollWidth };
})()"""

E_HOVER_PT = """(() => { const r = document.querySelector('.rail-row').getBoundingClientRect();
  return [r.left + r.width / 2, r.top + r.height / 2]; })()"""

E_HOVER = """(() => { const row = document.querySelector('.rail-row');
  const chip = row.querySelector('.rail-chip');
  const before = getComputedStyle(row, '::before');
  return { barH: before.height, barW: before.width, barBg: before.backgroundColor,
    chipBorder: getComputedStyle(chip).borderTopColor,
    rowBg: getComputedStyle(row).backgroundColor }; })()"""

E_READOUT = """(() => {
  const ro = document.querySelector('.cal-readout');
  if (!ro) return { present: false, stored: localStorage.getItem('hud_calendar_selection'),
    selText: document.querySelector('.cal-day.sel') ? document.querySelector('.cal-day.sel').textContent : null,
    todayText: document.querySelector('.cal-day.today') ? document.querySelector('.cal-day.today').textContent : null,
    calTitle: document.querySelector('.cal-title').textContent };
  const l1 = ro.querySelector('.cal-readout-l1'), l2 = ro.querySelector('.cal-readout-l2');
  const lines = el => el.getClientRects().length;
  return { present: true,
    l1: l1.textContent, l2: l2.textContent,
    l1lines: lines(l1), l2lines: lines(l2),
    l1scroll: [l1.scrollWidth, l1.clientWidth], l2scroll: [l2.scrollWidth, l2.clientWidth],
    l1font: getComputedStyle(l1).fontFamily.slice(0,20) + ' ' + getComputedStyle(l1).fontSize,
    l2font: getComputedStyle(l2).fontFamily.slice(0,20) + ' ' + getComputedStyle(l2).fontSize + ' col=' + getComputedStyle(l2).color,
    l1rect: [...l1.getBoundingClientRect().toJSON ? [l1.getBoundingClientRect().height] : []],
    roRect: (() => { const b = ro.getBoundingClientRect(); return [+b.top.toFixed(1), +b.bottom.toFixed(1), +b.height.toFixed(1)]; })(),
    stored: localStorage.getItem('hud_calendar_selection'),
    selText: document.querySelector('.cal-day.sel') ? document.querySelector('.cal-day.sel').textContent : null,
    todayText: document.querySelector('.cal-day.today') ? document.querySelector('.cal-day.today').textContent : null,
    calTitle: document.querySelector('.cal-title').textContent };
})()"""

E_CAL_FIT = """(() => {
  const R = (sel) => { const el = document.querySelector(sel); if (!el) return null; const b = el.getBoundingClientRect(); return [+b.left.toFixed(1), +b.top.toFixed(1), +b.right.toFixed(1), +b.bottom.toFixed(1), +b.width.toFixed(1), +b.height.toFixed(1)]; };
  const cal = R('section.cal'), grid = R('.cal-grid'), ro = R('.cal-readout');
  const rows = [...document.querySelectorAll('.cal-week-row')].map(e => { const b = e.getBoundingClientRect(); return [+b.top.toFixed(1), +b.bottom.toFixed(1), +b.height.toFixed(1)]; });
  const l2 = document.querySelector('.cal-readout-l2');
  return { cal, grid, ro, rows,
    roInside: ro ? (ro[1] >= cal[1] && ro[3] <= cal[3]) : null,
    overlap: ro && grid ? grid[3] > ro[1] : false,
    rowsInsideGrid: grid ? rows.every(r => r[0] >= grid[1] - 0.5 && r[1] <= grid[3] + 0.5) : null,
    l2scroll: l2 ? [l2.scrollWidth, l2.clientWidth] : null,
    docW: document.documentElement.scrollWidth, winW: window.innerWidth,
    docH: document.documentElement.scrollHeight, winH: window.innerHeight,
    daysVisible: !!document.querySelector('.cal-day'),
    tasks: document.querySelectorAll('.tasks-list li.task').length };
})()"""

E_CAL_PT = """((day) => { const els=[...document.querySelectorAll('.cal-day')].filter(e=>!e.classList.contains('out')&&e.textContent.trim()===day);
  if(!els.length) return null; const b=els[0].getBoundingClientRect(); return [b.left+b.width/2, b.top+b.height/2]; })(__DAY__)"""

E_REGRESS = """(() => {
  const digits=[...document.querySelectorAll('.face-time .dgi, .face-time .cn')].map(el=>({t:el.textContent, sw:el.scrollWidth, cw:el.clientWidth, sh:el.scrollHeight, ch:el.clientHeight, clipped: el.scrollWidth>el.clientWidth||el.scrollHeight>el.clientHeight}));
  const chips=[...document.querySelectorAll('.env-chip-v')].map(el=>({v:el.textContent, sw:el.scrollWidth, cw:el.clientWidth, overflow: el.scrollWidth-el.clientWidth}));
  const ring=document.querySelector('.ringbox').getBoundingClientRect();
  const cv=document.getElementById('bg-canvas');
  return { digits, chips, ring:[ring.width,ring.height],
    clockCenter:[ring.left+ring.width/2, ring.top+ring.height/2],
    scrollH: document.documentElement.scrollHeight, docW: document.documentElement.scrollWidth, winW: window.innerWidth,
    lanes: cv.dataset.bgGeom ? Object.keys(JSON.parse(cv.dataset.bgGeom)).filter(k=>/^\\d+$/.test(k)).length : null,
    flow: cv.dataset.bgFlow,
    tasksDom:[...document.querySelectorAll('.tasks-list li.task .task-text')].map(e=>e.textContent),
    calStored: localStorage.getItem('hud_calendar_selection') };
})()"""

E_LANES = """(() => { const cv=document.getElementById('bg-canvas'); const ctx=cv.getContext('2d');
  const d=ctx.getImageData(0,0,cv.width,cv.height).data;
  let bright=0; for(let i=0;i<d.length;i+=4){ if(d[i+1]>90&&d[i+1]-d[i]>40&&d[i+2]-d[i]>20) bright++; }
  return { bright, w: cv.width, h: cv.height }; })()"""

E_TASKS_STATE = """(() => ({ dom:[...document.querySelectorAll('.tasks-list li.task .task-text')].map(e=>e.textContent),
  stored: JSON.parse(localStorage.getItem('hud_tasks')||'[]').map(t=>t.text),
  done: [...document.querySelectorAll('.tasks-list li.task')].map(e=>e.classList.contains('done')) }))"""

E_DEL_PT2 = """(() => { const b=document.querySelectorAll('.tasks-list li.task .task-del')[1];
  if(!b) return null; const r=b.getBoundingClientRect(); return [r.left+r.width/2, r.top+r.height/2]; })()"""

E_CHECK_PT = """(() => { const b=document.querySelector('.tasks-list li.task .task-check');
  if(!b) return null; const r=b.getBoundingClientRect(); return [r.left+r.width/2, r.top+r.height/2]; })()"""

E_PLUS_PT = """(() => { const b=document.querySelector('.tasks-plus');
  const r=b.getBoundingClientRect(); return [r.left+r.width/2, r.top+r.height/2]; })()"""

E_390 = """(() => {
  const R = (el) => { const b = el.getBoundingClientRect(); return [+b.left.toFixed(1), +b.top.toFixed(1), +b.width.toFixed(1), +b.height.toFixed(1)]; };
  const tt = document.querySelector('.rail-tt');
  const rows = [...document.querySelectorAll('.rail-row')].map(e => e.getBoundingClientRect().height);
  const chips = [...document.querySelectorAll('.env-chip')];
  const tops = [...new Set(chips.map(c => Math.round(c.getBoundingClientRect().top)))];
  const chipRows = tops.map(t => chips.filter(c => Math.round(c.getBoundingClientRect().top) === t).length);
  const probe = (txt, size) => { const s = document.createElement('span');
    s.style.cssText = 'font:400 ' + size + 'px "Share Tech Mono",ui-monospace,monospace;white-space:nowrap;position:absolute;visibility:hidden;';
    s.textContent = txt; document.body.appendChild(s);
    const w = s.getBoundingClientRect().width; s.remove(); return +w.toFixed(1); };
  const chipOverflow = chips.map(ch => { const v = ch.querySelector('.env-chip-v');
    return { value: v.textContent, overflow: v.scrollWidth - v.clientWidth, chipW: +ch.getBoundingClientRect().width.toFixed(1), minW: getComputedStyle(ch).minWidth }; });
  return { railTTdisplay: getComputedStyle(tt).display,
    rowHeights: rows, tile: (() => { const c = document.querySelector('.rail-chip'); return [c.getBoundingClientRect().width, c.getBoundingClientRect().height]; })(),
    linkTitle: document.querySelector('.rail-link').getAttribute('title'),
    chipRows, chipOverflow,
    probe13ch: probe('3G · 1.4 MBPS', 13), probe14ch: probe('4G · 10.55 MBPS', 13),
    docW: document.documentElement.scrollWidth, winW: window.innerWidth,
    hOverflow: document.documentElement.scrollWidth - window.innerWidth,
    envContentW: document.querySelector('section.env').clientWidth - 32,
    order: [...document.querySelectorAll('.cols > div')].map(e => e.className) };
})()"""

E_RM_SNAP = """(() => { const cv=document.getElementById('bg-canvas'); const ctx=cv.getContext('2d');
  const d=ctx.getImageData(0,0,cv.width,cv.height).data;
  let bright=0; for(let i=0;i<d.length;i+=4){ if(d[i+1]>90&&d[i+1]-d[i]>40&&d[i+2]-d[i]>20) bright++; }
  window.__rmA=new Uint8ClampedArray(d);
  return { w: cv.width, h: cv.height, bright, booted: window.__hudBooted }; })()"""

E_RM_DIFF = """(() => { const cv=document.getElementById('bg-canvas'); const ctx=cv.getContext('2d');
  const d=ctx.getImageData(0,0,cv.width,cv.height).data; const a=window.__rmA;
  let diff=0, bright=0;
  for(let i=0;i<d.length;i+=4){ if(d[i]!==a[i]||d[i+1]!==a[i+1]||d[i+2]!==a[i+2]) diff++;
    if(d[i+1]>90&&d[i+1]-d[i]>40&&d[i+2]-d[i]>20) bright++; }
  return { diffPx: diff, diffPct: 100*diff/(d.length/4), bright }; })()"""

E_RAIL_CLIP = """(() => {
  const tiles = [...document.querySelectorAll('.rail-chip')].map((t, i) => {
    const b = t.getBoundingClientRect();
    const logo = t.querySelector('.fav, .lm');
    const lb = logo ? logo.getBoundingClientRect() : null;
    return { i, tile: [+b.left.toFixed(1), +b.top.toFixed(1), +b.width.toFixed(1), +b.height.toFixed(1)],
      logo: lb ? [+lb.left.toFixed(1), +lb.top.toFixed(1), +lb.width.toFixed(1), +lb.height.toFixed(1)] : null,
      logoTag: logo ? logo.tagName + '.' + logo.className : null,
      inset: lb ? [+((lb.left - b.left)).toFixed(1), +((lb.top - b.top)).toFixed(1)] : null };
  });
  const rail = document.querySelector('.rail').getBoundingClientRect();
  return { tiles, rail: [+rail.left.toFixed(1), +rail.top.toFixed(1), +rail.width.toFixed(1), +rail.height.toFixed(1)],
    scrollY: window.scrollY };
})()"""

EXPECTED = {
    "2026-12-15": ["TUESDAY, DECEMBER 15, 2026",
                   "IN 9 DAYS \u00b7 DAY 349 OF 365 \u00b7 WEEK 51 \u00b7 FIRST QUARTER \u00b7 36%"],
    "2026-11-30": ["MONDAY, NOVEMBER 30, 2026",
                   "6 DAYS AGO \u00b7 DAY 334 OF 365 \u00b7 WEEK 49 \u00b7 LAST QUARTER \u00b7 66%"],
    "2026-12-06": ["SUNDAY, DECEMBER 6, 2026",
                   "TODAY \u00b7 DAY 340 OF 365 \u00b7 WEEK 49 \u00b7 WANING CRESCENT \u00b7 10%"],
    "2026-12-23": ["WEDNESDAY, DECEMBER 23, 2026",
                   "IN 17 DAYS \u00b7 DAY 357 OF 365 \u00b7 WEEK 52 \u00b7 FULL MOON \u00b7 99%"],
    "2026-12-08": ["TUESDAY, DECEMBER 8, 2026",
                   "IN 2 DAYS \u00b7 DAY 342 OF 365 \u00b7 WEEK 50 \u00b7 NEW MOON \u00b7 1%"],
    "2026-09-30": ["WEDNESDAY, SEPTEMBER 30, 2026",
                   "67 DAYS AGO \u00b7 DAY 273 OF 365 \u00b7 WEEK 40 \u00b7 FULL MOON \u00b7 98%"],
}


def run(name, cmds, manifest):
    cf = f"{W}/{name}.json"
    of = f"{W}/{name}.out.json"
    json.dump(cmds, open(cf, "w"))
    r = subprocess.run(["node", CDP, cf, of], capture_output=True, text=True, timeout=1200)
    if r.returncode != 0:
        print(f"[{name}] driver FAILED rc={r.returncode}\n{r.stdout}\n{r.stderr}")
        sys.exit(1)
    out = json.load(open(of))
    bad = [(i, x) for i, x in enumerate(out) if x.get("ok") is False]
    if bad:
        print(f"[{name}] {len(bad)} FAILED ops: {bad[:3]}")
    print(f"[{name}] done ({len(out)} ops)")
    json.dump(manifest, open(f"{W}/{name}.manifest.json", "w"), indent=1)
    return out


def build(cmds, manifest):
    def add(name, cmd):
        manifest[name] = len(cmds)
        cmds.append(cmd)
    return add


def val(out, man, name):
    return out[man[name]].get("value")


def main():
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    R = {}

    if which in ("all", "s1"):
        cmds, man = [], {}
        add = build(cmds, man)
        add("launch", {"op": "launch", "port": 9223, "profile": f"{W}/profiles/s1", "width": 1440, "height": 900})
        add("emulate1440", {"op": "emulate", "width": 1440, "height": 900})
        add("nav1", {"op": "navigate", "url": URL})
        add("sleep1", {"op": "sleep", "ms": 2500})
        add("seed", {"op": "eval", "expr": E_SEED})
        add("nav2", {"op": "navigate", "url": URL})
        add("sleep2", {"op": "sleep", "ms": 2000})
        add("boot", {"op": "eval", "expr": E_BOOT, "await": True})
        add("sleep3", {"op": "sleep", "ms": 1500})
        add("fontsFit", {"op": "eval", "expr": E_FONTS_FIT, "await": True})
        add("hoverPt", {"op": "eval", "expr": E_HOVER_PT})
        add("hoverMove", {"op": "move", "x": 140, "y": 120})
        add("hoverSleep", {"op": "sleep", "ms": 400})
        add("hover", {"op": "eval", "expr": E_HOVER})
        add("readoutDec15", {"op": "eval", "expr": E_READOUT})
        add("pt23", {"op": "clickEval", "expr": E_CAL_PT.replace("__DAY__", "'23'")})
        add("s23", {"op": "sleep", "ms": 600})
        add("readoutDec23", {"op": "eval", "expr": E_READOUT})
        add("pt06", {"op": "clickEval", "expr": E_CAL_PT.replace("__DAY__", "'06'")})
        add("s06", {"op": "sleep", "ms": 600})
        add("readoutToday", {"op": "eval", "expr": E_READOUT})
        add("pt06b", {"op": "clickEval", "expr": E_CAL_PT.replace("__DAY__", "'06'")})
        add("s06b", {"op": "sleep", "ms": 600})
        add("readoutToggleOff", {"op": "eval", "expr": E_READOUT})
        add("pt15", {"op": "clickEval", "expr": E_CAL_PT.replace("__DAY__", "'15'")})
        add("s15", {"op": "sleep", "ms": 600})
        add("readoutDec15b", {"op": "eval", "expr": E_READOUT})
        # headline wrap: longest combo via seeded selection (cross-month readout)
        add("seedSep30", {"op": "eval", "expr": E_SEED_SEL.replace("__ISO__", "'2026-09-30'")})
        add("navSep", {"op": "navigate", "url": URL})
        add("sSep", {"op": "sleep", "ms": 1500})
        add("readoutSep30", {"op": "eval", "expr": E_READOUT})
        add("seedDec08", {"op": "eval", "expr": E_SEED_SEL.replace("__ISO__", "'2026-12-08'")})
        add("navDec08", {"op": "navigate", "url": URL})
        add("sDec08", {"op": "sleep", "ms": 1500})
        add("readoutDec08", {"op": "eval", "expr": E_READOUT})
        add("seedDec15c", {"op": "eval", "expr": E_SEED_SEL.replace("__ISO__", "'2026-12-15'")})
        add("navDec15c", {"op": "navigate", "url": URL})
        add("sDec15c", {"op": "sleep", "ms": 1500})
        # tasks: add via + button, delete 2nd, toggle 1st
        add("tasksBefore", {"op": "eval", "expr": E_TASKS_STATE})
        add("typeTask", {"op": "type", "selector": ".tasks-input", "text": "v18 add-plus"})
        add("plusPt", {"op": "eval", "expr": E_PLUS_PT})
        add("plusClick", {"op": "clickEval", "expr": E_PLUS_PT})
        add("sPlus", {"op": "sleep", "ms": 600})
        add("tasksAdded", {"op": "eval", "expr": E_TASKS_STATE})
        add("delPt", {"op": "clickEval", "expr": E_DEL_PT2})
        add("sDel", {"op": "sleep", "ms": 600})
        add("tasksDeleted", {"op": "eval", "expr": E_TASKS_STATE})
        add("checkPt", {"op": "clickEval", "expr": E_CHECK_PT})
        add("sCheck", {"op": "sleep", "ms": 600})
        add("tasksToggled", {"op": "eval", "expr": E_TASKS_STATE})
        add("regress", {"op": "eval", "expr": E_REGRESS})
        add("lanesA", {"op": "eval", "expr": E_LANES})
        add("lanesSleep", {"op": "sleep", "ms": 3000})
        add("lanesB", {"op": "eval", "expr": E_LANES})
        add("pulse", {"op": "evalFile", "path": f"{PROOF}/v17_verify_inpage_pulse.js"})
        add("railClip", {"op": "eval", "expr": E_RAIL_CLIP})
        add("shot1440", {"op": "shot", "path": f"{PROOF}/v18_fit_1440x900.png"})
        add("shotRail", {"op": "shotClip", "path": f"{PROOF}/v18_rail_1440.png", "x": 0, "y": 60, "w": 280, "h": 560, "scale": 2})
        add("errors1", {"op": "errors"})
        add("close", {"op": "close"})
        out = run("s1", cmds, man)
        R["s1"] = {k: val(out, man, k) for k in man if k not in ("launch", "close") and out[man[k]].get("op") in ("eval", "evalFile", "errors", "clickEval", "move")}
        R["s1_ops"] = out

    if which in ("all", "s2"):
        cmds, man = [], {}
        add = build(cmds, man)
        add("launch", {"op": "launch", "port": 9224, "profile": f"{W}/profiles/s2", "width": 1142, "height": 576})
        add("emulate1142", {"op": "emulate", "width": 1142, "height": 576})
        add("nav1", {"op": "navigate", "url": URL})
        add("sleep1", {"op": "sleep", "ms": 2500})
        add("seed0", {"op": "eval", "expr": E_SEED_TASKS.replace("__N__", "0")})
        add("nav0", {"op": "navigate", "url": URL})
        add("sleep2", {"op": "sleep", "ms": 2000})
        add("boot0", {"op": "eval", "expr": E_BOOT, "await": True})
        add("fit0", {"op": "eval", "expr": E_CAL_FIT})
        add("readout0", {"op": "eval", "expr": E_READOUT})
        add("shot0", {"op": "shot", "path": f"{PROOF}/v18_fit_1142x576.png"})
        add("seed5", {"op": "eval", "expr": E_SEED_TASKS.replace("__N__", "5")})
        add("nav5", {"op": "navigate", "url": URL})
        add("sleep3", {"op": "sleep", "ms": 2000})
        add("boot5", {"op": "eval", "expr": E_BOOT, "await": True})
        add("fit5", {"op": "eval", "expr": E_CAL_FIT})
        add("readout5", {"op": "eval", "expr": E_READOUT})
        add("errors", {"op": "errors"})
        add("close", {"op": "close"})
        out = run("s2", cmds, man)
        R["s2"] = {k: val(out, man, k) for k in man if out[man[k]].get("op") in ("eval", "errors")}

    if which in ("all", "s3"):
        cmds, man = [], {}
        add = build(cmds, man)
        add("launch", {"op": "launch", "port": 9225, "profile": f"{W}/profiles/s3", "width": 1440, "height": 700})
        add("emulate700", {"op": "emulate", "width": 1440, "height": 700})
        add("nav1", {"op": "navigate", "url": URL})
        add("sleep1", {"op": "sleep", "ms": 2500})
        add("seed", {"op": "eval", "expr": E_SEED})
        add("nav2", {"op": "navigate", "url": URL})
        add("sleep2", {"op": "sleep", "ms": 2000})
        add("boot", {"op": "eval", "expr": E_BOOT, "await": True})
        add("fit", {"op": "eval", "expr": E_CAL_FIT})
        add("readout", {"op": "eval", "expr": E_READOUT})
        add("fontsFit", {"op": "eval", "expr": E_FONTS_FIT, "await": True})
        add("shot", {"op": "shot", "path": f"{PROOF}/v18_fit_1440x700.png"})
        add("errors", {"op": "errors"})
        add("close", {"op": "close"})
        out = run("s3", cmds, man)
        R["s3"] = {k: val(out, man, k) for k in man if out[man[k]].get("op") in ("eval", "errors")}

    if which in ("all", "s4"):
        cmds, man = [], {}
        add = build(cmds, man)
        add("launch", {"op": "launch", "port": 9226, "profile": f"{W}/profiles/s4", "width": 390, "height": 844})
        add("emulate390", {"op": "emulate", "width": 390, "height": 844})
        add("nav1", {"op": "navigate", "url": URL})
        add("sleep1", {"op": "sleep", "ms": 2500})
        add("seed", {"op": "eval", "expr": E_SEED})
        add("nav2", {"op": "navigate", "url": URL})
        add("sleep2", {"op": "sleep", "ms": 2000})
        add("boot", {"op": "eval", "expr": E_BOOT, "await": True})
        add("fit390", {"op": "eval", "expr": E_390})
        add("fitCal", {"op": "eval", "expr": E_CAL_FIT})
        add("readout", {"op": "eval", "expr": E_READOUT})
        add("shot", {"op": "shot", "path": f"{PROOF}/v18_fit_390x844.png"})
        add("scrollCal", {"op": "eval", "expr": "window.scrollTo(0, 1200)"})
        add("sScroll", {"op": "sleep", "ms": 800})
        add("shotScrolled", {"op": "shot", "path": f"{PROOF}/v18_390_scrolled.png"})
        add("errors", {"op": "errors"})
        add("close", {"op": "close"})
        out = run("s4", cmds, man)
        R["s4"] = {k: val(out, man, k) for k in man if out[man[k]].get("op") in ("eval", "errors")}

    if which in ("all", "s5"):
        cmds, man = [], {}
        add = build(cmds, man)
        add("launch", {"op": "launch", "port": 9227, "profile": f"{W}/profiles/s5", "width": 1440, "height": 900})
        add("emulateRM", {"op": "emulate", "width": 1440, "height": 900, "reducedMotion": True})
        add("nav1", {"op": "navigate", "url": URL})
        add("sleep1", {"op": "sleep", "ms": 3000})
        add("rmsnap", {"op": "eval", "expr": E_RM_SNAP})
        add("sleep2", {"op": "sleep", "ms": 3000})
        add("rmdiff", {"op": "eval", "expr": E_RM_DIFF})
        add("rmshot", {"op": "shot", "path": f"{PROOF}/v18_reduced_motion.png"})
        add("errors", {"op": "errors"})
        add("close", {"op": "close"})
        out = run("s5", cmds, man)
        R["s5"] = {k: val(out, man, k) for k in man if out[man[k]].get("op") in ("eval", "errors")}

    if which in ("all", "s6"):
        cmds, man = [], {}
        add = build(cmds, man)
        add("launch", {"op": "launch", "port": 9228, "profile": f"{W}/profiles/s6", "width": 1440, "height": 900})
        add("emulate1440", {"op": "emulate", "width": 1440, "height": 900})
        add("navH", {"op": "navigate", "url": URLH})
        add("sleep1", {"op": "sleep", "ms": 4000})
        add("bootH", {"op": "eval", "expr": "({ booted: window.__hudBooted, root: document.getElementById('root').children.length, time: (document.querySelector('.face-time')||{}).textContent, title: document.title })"})
        add("shotH", {"op": "shot", "path": f"{PROOF}/v18_hardened_fit_1440x900.png"})
        add("errors", {"op": "errors"})
        add("close", {"op": "close"})
        out = run("s6", cmds, man)
        R["s6"] = {k: val(out, man, k) for k in man if out[man[k]].get("op") in ("eval", "errors")}

    json.dump(R, open(f"{W}/v18_results.json", "w"), indent=1)
    print("results ->", f"{W}/v18_results.json")


if __name__ == "__main__":
    main()
