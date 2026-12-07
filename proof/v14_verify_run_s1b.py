#!/usr/bin/env python3
"""S1b: canvas-pixel frame tests + chips re-probe + search-rect probe."""
import json, subprocess, sys

E_SEED = """(() => { const tasks=[{id:'v14-task-1', text:'v14 glyph task', done:false},{id:'v14-task-2', text:'v14 delete-me', done:false}];
  localStorage.setItem('hud_tasks', JSON.stringify(tasks)); return { seeded: tasks.map(t=>t.text) }; })()"""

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
  const chain = (() => { let e = document.elementFromPoint(600,879); const c=[];
    while(e && c.length<6){ c.push(e.tagName+'.'+(typeof e.className==='string'?e.className:'')); e=e.parentElement; } return c; })();
  const elAt = document.elementFromPoint(600, 879);
  return { chips: out, searchRects: sr, at600_879: chain };
})()"""

URL = "http://localhost:8901/"
cmds = [
    {"op": "launch", "port": 9226, "profile": "/tmp/v14work/profiles/s1b", "width": 1440, "height": 900},
    {"op": "emulate", "width": 1440, "height": 900},
    {"op": "navigate", "url": URL},
    {"op": "sleep", "ms": 2500},
    {"op": "eval", "expr": E_SEED},
    {"op": "navigate", "url": URL},
    {"op": "sleep", "ms": 2000},
    {"op": "eval", "expr": E_BOOT, "await": True},
    {"op": "sleep", "ms": 2000},
]
for i in range(6):
    cmds.append({"op": "evalFile", "path": "/tmp/v14work/inpage_frame.js"})
    cmds.append({"op": "eval", "expr": "Date.now()"})
    if i < 5:
        cmds.append({"op": "sleep", "ms": 500})
cmds.append({"op": "eval", "expr": E_PROBE})
cmds.append({"op": "errors"})
cmds.append({"op": "close"})

json.dump(cmds, open("/tmp/v14work/s1b.json", "w"))
r = subprocess.run(["node", "/tmp/v14work/cdp.mjs", "/tmp/v14work/s1b.json", "/tmp/v14work/s1b.out.json"],
                   capture_output=True, text=True, timeout=300)
print("rc:", r.returncode, r.stdout[-500:], r.stderr[-500:])
out = json.load(open("/tmp/v14work/s1b.out.json"))
for i, x in enumerate(out):
    if x.get("ok") is False:
        print(i, "FAILED", str(x)[:300])
    elif x["op"] == "eval" and isinstance(x.get("value"), dict):
        v = x["value"]
        if "px" in v:
            print(i, "frame px:", len(v["px"]) // 4, "flow:", v["flow"], "time:", json.loads(v["geom"])["5"]["src"])
        else:
            print(i, "eval:", json.dumps(v)[:600])
    elif x["op"] == "errors":
        print(i, "errors: exceptions=", len(x["exceptions"]), "consoleErrors=", len(x["consoleErrors"]))
    else:
        print(i, x["op"], x.get("ok"))
