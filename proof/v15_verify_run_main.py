#!/usr/bin/env python3
"""v15 verification orchestrator — drives headless Chromium via cdp.mjs.
Sessions (fresh Chrome profile each — the SW is cache-first, so a reused
profile would serve a stale shell): S1 main (1440x900 frame tests +
coverage + density + rhythm + pulse + regress + 4 viewports), S1b
low-threshold canvas frames (L5 widths) + chips re-probe, S2 lane-dark
(empty tasks), S3 reduced motion. Raw outputs to /tmp/v15work/*.out.json
+ a manifest mapping step names to output indices; proof PNGs into proof/.
"""
import json, subprocess, sys, os

RAW = "/tmp/v15work/raw"
PROOF = "/home/hatch/workspace/new-tab-hud-src/proof"
V15 = "/tmp/v15work"
os.makedirs(RAW, exist_ok=True)
os.makedirs(f"{V15}/profiles/s1", exist_ok=True)
os.makedirs(f"{V15}/profiles/s1b", exist_ok=True)
os.makedirs(f"{V15}/profiles/s2", exist_ok=True)
os.makedirs(f"{V15}/profiles/s3", exist_ok=True)

E_SEED = """(() => { const tasks=[{id:'v15-task-1', text:'v15 glyph task', done:false},{id:'v15-task-2', text:'v15 delete-me', done:false}];
  localStorage.setItem('hud_tasks', JSON.stringify(tasks)); return { seeded: tasks.map(t=>t.text) }; })()"""

E_SEED_EMPTY = """(() => { localStorage.setItem('hud_tasks', JSON.stringify([])); return { seeded: [] }; })()"""

E_BOOT = """(async () => {
  const sleep = ms => new Promise(r=>setTimeout(r,ms));
  const t0 = Date.now();
  let mbps = null;
  while (Date.now() - t0 < 30000) {
    const el = document.querySelector('.env-row .env-v');
    const t = el ? el.textContent.trim() : '';
    if (/^\\d+\\.\\d MBPS$/.test(t)) { mbps = t; break; }
    await sleep(500);
  }
  const cv = document.getElementById('bg-canvas');
  const ring = document.querySelector('.ringbox').getBoundingClientRect();
  return { booted: window.__hudBooted, mbps, waitedMs: Date.now()-t0,
    ring: [ring.width, ring.height, ring.left+ring.width/2, ring.top+ring.height/2],
    geom: cv.dataset.bgGeom, flow: cv.dataset.bgFlow,
    time: document.querySelector('.face-time').textContent,
    tasks: document.querySelectorAll('.tasks-list li.task').length };
})()"""

E_META = """(() => { const cv=document.getElementById('bg-canvas');
  const sp={}; for(let i=1;i<=20;i++) sp[i]=cv.dataset['bgSpawn'+i];
  return { wall: Date.now(), geom: cv.dataset.bgGeom, flow: cv.dataset.bgFlow, spawns: sp }; })()"""

E_NOPULSE = """(async () => { const sleep=ms=>new Promise(r=>setTimeout(r,ms));
  while(true){ const ph=Date.now()%10000; if(ph>=2500&&ph<=8500) break; await sleep(100); }
  const cv=document.getElementById('bg-canvas');
  return { wall: Date.now(), phase: Date.now()%10000, geom: cv.dataset.bgGeom, flow: cv.dataset.bgFlow }; })()"""

E_REGRESS = """(() => {
  const digits=[...document.querySelectorAll('.face-time .dgi, .face-time .cn')].map(el=>({t:el.textContent, sw:el.scrollWidth, cw:el.clientWidth, sh:el.scrollHeight, ch:el.clientHeight, clipped: el.scrollWidth>el.clientWidth||el.scrollHeight>el.clientHeight}));
  const chips=[...document.querySelectorAll('.env-chip-v')].map(el=>({v:el.textContent, sw:el.scrollWidth, cw:el.clientWidth, overflow: el.scrollWidth-el.clientWidth}));
  const ring=document.querySelector('.ringbox').getBoundingClientRect();
  const allSections=[...document.querySelectorAll('section, header, nav, .rail, .search-wrap')].map(el=>{const b=el.getBoundingClientRect(); return [b.left,b.top,b.right,b.bottom];});
  const tasksBefore={dom:[...document.querySelectorAll('.tasks-list li.task .task-text')].map(e=>e.textContent), stored: JSON.parse(localStorage.getItem('hud_tasks')||'[]').map(t=>t.text)};
  return { digits, chips, ring:[ring.width,ring.height], allSections,
    calStored: localStorage.getItem('hud_calendar_selection'), tasksBefore,
    clockCenter:[ring.left+ring.width/2, ring.top+ring.height/2],
    scrollH: document.documentElement.scrollHeight, docW: document.documentElement.scrollWidth, winW: window.innerWidth };
})()"""

E_RECTS = """(() => {
  const R = (sel) => { const el = document.querySelector(sel); if (!el) return null; const b = el.getBoundingClientRect(); return [Math.round(b.left*10)/10, Math.round(b.top*10)/10, Math.round(b.right*10)/10, Math.round(b.bottom*10)/10]; };
  const RA = (sel) => [...document.querySelectorAll(sel)].map(e => { const b = e.getBoundingClientRect(); return [Math.round(b.left*10)/10, Math.round(b.top*10)/10, Math.round(b.right*10)/10, Math.round(b.bottom*10)/10]; });
  const ring = document.querySelector('.ringbox').getBoundingClientRect();
  return { viewport: [window.innerWidth, window.innerHeight],
    clockCenter: [Math.round((ring.left+ring.width/2)*10)/10, Math.round((ring.top+ring.height/2)*10)/10],
    rail: R('.rail'), hexdump: R('.hexdump'), search: R('.search'), engines: R('.engines'),
    env: R('section.env'), cal: R('section.cal'), tasks: R('section.tasks'),
    sysOnline: R('.sys-online'), topRight: R('.top-right'),
    railChips: RA('.rail-chip'), wrap: R('.search-wrap'), ringbox: R('.ringbox'),
    scrollH: document.documentElement.scrollHeight, scrollW: document.documentElement.scrollWidth };
})()"""

E_CAL_PT = """(() => { const els=[...document.querySelectorAll('.cal-day')].filter(e=>!e.classList.contains('out')&&e.textContent.trim()==='15');
  if(!els.length) return null; const b=els[0].getBoundingClientRect(); return [b.left+b.width/2, b.top+b.height/2]; })()"""

E_CAL_CHECK = """(() => ({ stored: localStorage.getItem('hud_calendar_selection'),
  selClass: !!document.querySelector('.cal-day.sel'),
  selText: document.querySelector('.cal-day.sel') ? document.querySelector('.cal-day.sel').textContent : null }))()"""

E_DEL_PT = """(() => { const b=document.querySelector('.tasks-list li.task .task-del');
  if(!b) return null; const r=b.getBoundingClientRect(); return [r.left+r.width/2, r.top+r.height/2]; })()"""

E_DEL_CHECK = """(() => ({ dom:[...document.querySelectorAll('.tasks-list li.task .task-text')].map(e=>e.textContent),
  stored: JSON.parse(localStorage.getItem('hud_tasks')||'[]').map(t=>t.text) }))()"""

E_GEOM = """(() => { const cv=document.getElementById('bg-canvas');
  return { wall: Date.now(), scrollY: window.scrollY, geom: cv.dataset.bgGeom, flow: cv.dataset.bgFlow,
    overflow: { docW: document.documentElement.scrollWidth, winW: window.innerWidth, docH: document.documentElement.scrollHeight } }; })()"""

E_PROBE = """(() => {
  const out = [];
  for (const chip of document.querySelectorAll('.env-chip')) {
    const v = chip.querySelector('.env-chip-v');
    const cb = chip.getBoundingClientRect(), vb = v.getBoundingClientRect();
    const cs = getComputedStyle(chip), vs = getComputedStyle(v);
    out.push({ label: chip.querySelector('.env-chip-l').textContent, value: v.textContent,
      sw: v.scrollWidth, cw: v.clientWidth, overflow: v.scrollWidth - v.clientWidth,
      textRightGap: +(cb.right - vb.right).toFixed(1),
      textLeftGap: +(vb.left - cb.left).toFixed(1),
      chipPadRight: cs.paddingRight, overflowHidden: vs.overflow + '/' + cs.overflow });
  }
  const sr = {};
  for (const sel of ['.search-wrap', '.search', '.search-box', '.search-form', 'form']) {
    const el = document.querySelector(sel);
    if (el) { const b = el.getBoundingClientRect(); sr[sel] = [b.left, b.top, b.right, b.bottom]; }
  }
  return { chips: out, searchRects: sr };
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

URL = "http://localhost:8901/"


def run(name, cmds, manifest):
    cf = f"{V15}/{name}.json"
    of = f"{V15}/{name}.out.json"
    json.dump(cmds, open(cf, "w"))
    r = subprocess.run(["node", f"{V15}/cdp.mjs", cf, of],
                       capture_output=True, text=True, timeout=900)
    if r.returncode != 0:
        print(f"[{name}] driver FAILED rc={r.returncode}\n{r.stdout}\n{r.stderr}")
        sys.exit(1)
    out = json.load(open(of))
    bad = [(i, x) for i, x in enumerate(out) if x.get("ok") is False]
    if bad:
        print(f"[{name}] {len(bad)} FAILED ops: {bad[:3]}")
    print(f"[{name}] done ({len(out)} ops)")
    json.dump(manifest, open(f"{V15}/{name}.manifest.json", "w"), indent=1)
    return out


def build(cmds, manifest):
    """Append helper that records the output index of a named step."""
    def add(name, cmd):
        manifest[name] = len(cmds)
        cmds.append(cmd)
    return add


def main():
    which = sys.argv[1] if len(sys.argv) > 1 else "all"

    if which in ("all", "s1"):
        cmds, man = [], {}
        add = build(cmds, man)
        add("launch", {"op": "launch", "port": 9223, "profile": f"{V15}/profiles/s1", "width": 1440, "height": 900})
        add("emulate1440", {"op": "emulate", "width": 1440, "height": 900})
        add("nav1", {"op": "navigate", "url": URL})
        add("sleep1", {"op": "sleep", "ms": 2500})
        add("seed", {"op": "eval", "expr": E_SEED})
        add("nav2", {"op": "navigate", "url": URL})
        add("sleep2", {"op": "sleep", "ms": 2000})
        add("boot", {"op": "eval", "expr": E_BOOT, "await": True})
        add("sleep3", {"op": "sleep", "ms": 2000})
        for i in range(6):
            add(f"frame{i}", {"op": "evalFile", "path": f"{V15}/inpage_frame.js"})
            add(f"frame{i}shot", {"op": "shot", "path": f"{RAW}/f{i}.png"})
            add(f"frame{i}wall", {"op": "eval", "expr": "Date.now()"})
            if i < 5:
                add(f"frame{i}sleep", {"op": "sleep", "ms": 500})
        add("dens0", {"op": "eval", "expr": E_META})
        for i in range(10):
            add(f"dens{i}sleep", {"op": "sleep", "ms": 1000})
            add(f"dens{i}", {"op": "eval", "expr": E_META})
        add("coverage", {"op": "evalFile", "path": f"{V15}/inpage_coverage.js"})
        add("nopulse", {"op": "eval", "expr": E_NOPULSE, "await": True})
        add("proofshot", {"op": "shot", "path": f"{PROOF}/v15_fit_1440x900.png"})
        add("proofwall", {"op": "eval", "expr": "Date.now()"})
        add("pulse", {"op": "evalFile", "path": f"{V15}/inpage_pulse.js"})
        add("rects", {"op": "eval", "expr": E_RECTS})
        add("regress", {"op": "eval", "expr": E_REGRESS})
        add("calpt", {"op": "clickEval", "expr": E_CAL_PT})
        add("calsleep", {"op": "sleep", "ms": 600})
        add("calcheck", {"op": "eval", "expr": E_CAL_CHECK})
        add("delpt", {"op": "clickEval", "expr": E_DEL_PT})
        add("delsleep", {"op": "sleep", "ms": 600})
        add("delcheck", {"op": "eval", "expr": E_DEL_CHECK})
        add("errors1", {"op": "errors"})
        add("emu1142", {"op": "emulate", "width": 1142, "height": 576})
        add("s1142", {"op": "sleep", "ms": 1500})
        add("g1142s0", {"op": "eval", "expr": E_GEOM})
        add("shot1142", {"op": "shot", "path": f"{PROOF}/v15_fit_1142x576.png"})
        add("scroll150", {"op": "eval", "expr": "window.scrollTo(0,150)"})
        add("s150", {"op": "sleep", "ms": 800})
        add("g1142s150", {"op": "eval", "expr": E_GEOM})
        add("shot1142s", {"op": "shot", "path": f"{PROOF}/v15_1142_scrolled.png"})
        add("scroll0", {"op": "eval", "expr": "window.scrollTo(0,0)"})
        add("emu700", {"op": "emulate", "width": 1440, "height": 700})
        add("s700", {"op": "sleep", "ms": 1500})
        add("g700", {"op": "eval", "expr": E_GEOM})
        add("shot700", {"op": "shot", "path": f"{PROOF}/v15_fit_1440x700.png"})
        add("emu390", {"op": "emulate", "width": 390, "height": 844})
        add("s390", {"op": "sleep", "ms": 1500})
        add("g390s0", {"op": "eval", "expr": E_GEOM})
        add("shot390", {"op": "shot", "path": f"{PROOF}/v15_fit_390x844.png"})
        for y in (400, 800, 1150):
            add(f"scroll{y}", {"op": "eval", "expr": f"window.scrollTo(0,{y})"})
            add(f"s{y}", {"op": "sleep", "ms": 600})
            add(f"g390s{y}", {"op": "eval", "expr": E_GEOM})
            if y == 400:
                add("shot390s", {"op": "shot", "path": f"{PROOF}/v15_390_scrolled.png"})
        add("errors2", {"op": "errors"})
        add("close", {"op": "close"})
        run("s1", cmds, man)

    if which in ("all", "s1b"):
        cmds, man = [], {}
        add = build(cmds, man)
        add("launch", {"op": "launch", "port": 9224, "profile": f"{V15}/profiles/s1b", "width": 1440, "height": 900})
        add("emulate1440", {"op": "emulate", "width": 1440, "height": 900})
        add("nav1", {"op": "navigate", "url": URL})
        add("sleep1", {"op": "sleep", "ms": 2500})
        add("seed", {"op": "eval", "expr": E_SEED})
        add("nav2", {"op": "navigate", "url": URL})
        add("sleep2", {"op": "sleep", "ms": 2000})
        add("boot", {"op": "eval", "expr": E_BOOT, "await": True})
        add("sleep3", {"op": "sleep", "ms": 2000})
        for i in range(6):
            add(f"frame{i}", {"op": "evalFile", "path": f"{V15}/inpage_frame2.js"})
            add(f"frame{i}wall", {"op": "eval", "expr": "Date.now()"})
            if i < 5:
                add(f"frame{i}sleep", {"op": "sleep", "ms": 500})
        add("probe", {"op": "eval", "expr": E_PROBE})
        add("errors", {"op": "errors"})
        add("close", {"op": "close"})
        run("s1b", cmds, man)

    if which in ("all", "s2"):
        cmds, man = [], {}
        add = build(cmds, man)
        add("launch", {"op": "launch", "port": 9225, "profile": f"{V15}/profiles/s2", "width": 1440, "height": 900})
        add("emulate1440", {"op": "emulate", "width": 1440, "height": 900})
        add("nav1", {"op": "navigate", "url": URL})
        add("sleep1", {"op": "sleep", "ms": 2500})
        add("seed", {"op": "eval", "expr": E_SEED_EMPTY})
        add("nav2", {"op": "navigate", "url": URL})
        add("sleep2", {"op": "sleep", "ms": 2000})
        add("boot", {"op": "eval", "expr": E_BOOT, "await": True})
        add("sleep3", {"op": "sleep", "ms": 2000})
        for i in range(6):
            add(f"frame{i}", {"op": "evalFile", "path": f"{V15}/inpage_frame.js"})
            add(f"frame{i}shot", {"op": "shot", "path": f"{RAW}/e{i}.png"})
            add(f"frame{i}wall", {"op": "eval", "expr": "Date.now()"})
            if i < 5:
                add(f"frame{i}sleep", {"op": "sleep", "ms": 500})
        add("errors", {"op": "errors"})
        add("close", {"op": "close"})
        run("s2", cmds, man)

    if which in ("all", "s3"):
        cmds, man = [], {}
        add = build(cmds, man)
        add("launch", {"op": "launch", "port": 9226, "profile": f"{V15}/profiles/s3", "width": 1440, "height": 900})
        add("emulate1440", {"op": "emulate", "width": 1440, "height": 900, "reducedMotion": True})
        add("nav1", {"op": "navigate", "url": URL})
        add("sleep1", {"op": "sleep", "ms": 3000})
        add("rmsnap", {"op": "eval", "expr": E_RM_SNAP})
        add("sleep2", {"op": "sleep", "ms": 3000})
        add("rmdiff", {"op": "eval", "expr": E_RM_DIFF})
        add("rmshot", {"op": "shot", "path": f"{PROOF}/v15_reduced_motion.png"})
        add("errors", {"op": "errors"})
        add("close", {"op": "close"})
        run("s3", cmds, man)


if __name__ == "__main__":
    main()
