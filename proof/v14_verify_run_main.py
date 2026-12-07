#!/usr/bin/env python3
"""v14 verification orchestrator — drives headless Chromium via cdp.mjs.
Sessions: S1 main (1440x900 frame tests + density + rhythm + pulse + regress
+ 4 viewports), S2 lane-4-empty, S3 reduced motion. Raw outputs to
/tmp/v14work/raw/; proof PNGs straight into proof/.
"""
import json, subprocess, sys, os

RAW = "/tmp/v14work/raw"
PROOF = "/home/hatch/workspace/new-tab-hud-src/proof"
os.makedirs(RAW, exist_ok=True)

E_SEED = """(() => { const tasks=[{id:'v14-task-1', text:'v14 glyph task', done:false},{id:'v14-task-2', text:'v14 delete-me', done:false}];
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
  return { wall: Date.now(), geom: cv.dataset.bgGeom, flow: cv.dataset.bgFlow,
    spawn1: cv.dataset.bgSpawn1, spawn2: cv.dataset.bgSpawn2, spawn3: cv.dataset.bgSpawn3,
    spawn4: cv.dataset.bgSpawn4, spawn5: cv.dataset.bgSpawn5 }; })()"""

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


def run(name, cmds):
    cf = f"/tmp/v14work/{name}.json"
    of = f"/tmp/v14work/{name}.out.json"
    json.dump(cmds, open(cf, "w"))
    r = subprocess.run(["node", "/tmp/v14work/cdp.mjs", cf, of],
                       capture_output=True, text=True, timeout=600)
    if r.returncode != 0:
        print(f"[{name}] driver FAILED rc={r.returncode}\n{r.stdout}\n{r.stderr}")
        sys.exit(1)
    print(f"[{name}] done")
    return json.load(open(of))


def main():
    which = sys.argv[1] if len(sys.argv) > 1 else "all"

    if which in ("all", "s1"):
        cmds = [
            {"op": "launch", "port": 9223, "profile": "/tmp/v14work/profiles/main", "width": 1440, "height": 900},
            {"op": "emulate", "width": 1440, "height": 900},
            {"op": "navigate", "url": URL},
            {"op": "sleep", "ms": 2500},
            {"op": "eval", "expr": E_SEED},
            {"op": "navigate", "url": URL},
            {"op": "sleep", "ms": 2000},
            {"op": "eval", "expr": E_BOOT, "await": True},
            {"op": "sleep", "ms": 2000},
        ]
        # frame tests: 6 frames x 500ms
        for i in range(6):
            cmds.append({"op": "eval", "expr": E_META})
            cmds.append({"op": "shot", "path": f"{RAW}/f{i}.png"})
            cmds.append({"op": "eval", "expr": "Date.now()"})
            if i < 5:
                cmds.append({"op": "sleep", "ms": 500})
        # density + rhythm: 10 x 1s geom samples
        cmds.append({"op": "eval", "expr": E_META})
        for i in range(10):
            cmds.append({"op": "sleep", "ms": 1000})
            cmds.append({"op": "eval", "expr": E_META})
        # no-pulse proof shot (1440x900)
        cmds.append({"op": "eval", "expr": E_NOPULSE, "await": True})
        cmds.append({"op": "shot", "path": f"{PROOF}/v14_fit_1440x900.png"})
        cmds.append({"op": "eval", "expr": "Date.now()"})
        # pulse sampler
        cmds.append({"op": "evalFile", "path": "/tmp/v14work/inpage_pulse.js"})
        # regress bundle
        cmds.append({"op": "eval", "expr": E_REGRESS})
        # calendar click (day 15)
        cmds.append({"op": "clickEval", "expr": E_CAL_PT})
        cmds.append({"op": "sleep", "ms": 600})
        cmds.append({"op": "eval", "expr": E_CAL_CHECK})
        # task delete (first row)
        cmds.append({"op": "clickEval", "expr": E_DEL_PT})
        cmds.append({"op": "sleep", "ms": 600})
        cmds.append({"op": "eval", "expr": E_DEL_CHECK})
        cmds.append({"op": "errors"})
        # 1142x576
        cmds.append({"op": "emulate", "width": 1142, "height": 576})
        cmds.append({"op": "sleep", "ms": 1500})
        cmds.append({"op": "eval", "expr": E_GEOM})
        cmds.append({"op": "shot", "path": f"{PROOF}/v14_fit_1142x576.png"})
        cmds.append({"op": "eval", "expr": "window.scrollTo(0,150)"})
        cmds.append({"op": "sleep", "ms": 800})
        cmds.append({"op": "eval", "expr": E_GEOM})
        cmds.append({"op": "shot", "path": f"{PROOF}/v14_1142_scrolled.png"})
        cmds.append({"op": "eval", "expr": "window.scrollTo(0,0)"})
        # 1440x700
        cmds.append({"op": "emulate", "width": 1440, "height": 700})
        cmds.append({"op": "sleep", "ms": 1500})
        cmds.append({"op": "eval", "expr": E_GEOM})
        cmds.append({"op": "shot", "path": f"{PROOF}/v14_fit_1440x700.png"})
        # 390x844
        cmds.append({"op": "emulate", "width": 390, "height": 844})
        cmds.append({"op": "sleep", "ms": 1500})
        cmds.append({"op": "eval", "expr": E_GEOM})
        cmds.append({"op": "shot", "path": f"{PROOF}/v14_fit_390x844.png"})
        for y in (400, 800, 1150):
            cmds.append({"op": "eval", "expr": f"window.scrollTo(0,{y})"})
            cmds.append({"op": "sleep", "ms": 600})
            cmds.append({"op": "eval", "expr": E_GEOM})
            if y == 400:
                cmds.append({"op": "shot", "path": f"{PROOF}/v14_390_scrolled.png"})
        cmds.append({"op": "errors"})
        cmds.append({"op": "close"})
        run("s1", cmds)

    if which in ("all", "s2"):
        cmds = [
            {"op": "launch", "port": 9224, "profile": "/tmp/v14work/profiles/empty", "width": 1440, "height": 900},
            {"op": "emulate", "width": 1440, "height": 900},
            {"op": "navigate", "url": URL},
            {"op": "sleep", "ms": 2500},
            {"op": "eval", "expr": E_SEED_EMPTY},
            {"op": "navigate", "url": URL},
            {"op": "sleep", "ms": 2000},
            {"op": "eval", "expr": E_BOOT, "await": True},
            {"op": "sleep", "ms": 2000},
        ]
        for i in range(6):
            cmds.append({"op": "eval", "expr": E_META})
            cmds.append({"op": "shot", "path": f"{RAW}/e{i}.png"})
            cmds.append({"op": "eval", "expr": "Date.now()"})
            if i < 5:
                cmds.append({"op": "sleep", "ms": 500})
        cmds.append({"op": "errors"})
        cmds.append({"op": "close"})
        run("s2", cmds)

    if which in ("all", "s3"):
        cmds = [
            {"op": "launch", "port": 9225, "profile": "/tmp/v14work/profiles/rm", "width": 1440, "height": 900},
            {"op": "emulate", "width": 1440, "height": 900, "reducedMotion": True},
            {"op": "navigate", "url": URL},
            {"op": "sleep", "ms": 3000},
            {"op": "eval", "expr": E_RM_SNAP},
            {"op": "sleep", "ms": 3000},
            {"op": "eval", "expr": E_RM_DIFF},
            {"op": "shot", "path": f"{PROOF}/v14_reduced_motion.png"},
            {"op": "errors"},
            {"op": "close"},
        ]
        run("s3", cmds)


if __name__ == "__main__":
    main()
