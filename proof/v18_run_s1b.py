#!/usr/bin/env python3
"""v18 supplementary probe (S1b, 1440x900): decisive chip worst-case overflow
probe at 13px (live CSS) vs 12px (inline override), Gmail label true text
width via Range, fixed tasks-state flow, Nov 30 readout (Dec-7-relative)."""
import json, subprocess, sys, os

W = "/tmp/v18work"
PROOF = "/home/hatch/workspace/new-tab-hud-src/proof"
CDP = f"{PROOF}/v18_verify_cdp.mjs"
URL = "http://localhost:8901/"

E_SEED = """(() => {
  const tasks=[{id:'v18-task-1', text:'v18 glyph task', done:false},{id:'v18-task-2', text:'v18 delete-me', done:false}];
  localStorage.setItem('hud_tasks', JSON.stringify(tasks));
  localStorage.setItem('hud_calendar_selection', '2026-12-15');
  return 1; })()"""

E_BOOT = """(async () => { await document.fonts.ready;
  return { raj16: document.fonts.check('16px Rajdhani'),
    raj16_600: document.fonts.check('600 16px Rajdhani'),
    stm11: document.fonts.check('11px "Share Tech Mono"') }; })()"""

E_CHIP_PROBE = """((size) => {
  // Clone the live chip row with worst-case values, at the given value size.
  const host = document.createElement('div');
  host.style.cssText = 'position:absolute;left:1110px;top:88px;width:306px;visibility:hidden;';
  host.innerHTML = '<div class="env-chips">'
    + '<div class="env-chip"><span class="env-chip-l">CPU</span><span class="env-chip-v">4 CORES</span></div>'
    + '<div class="env-chip"><span class="env-chip-l">MEM</span><span class="env-chip-v">~8 GB RAM</span></div>'
    + '<div class="env-chip"><span class="env-chip-l">NET</span><span class="env-chip-v">4G \\u00b7 10.55 MBPS</span></div>'
    + '</div>';
  // the host sits inside .env padding context? No — replicate: chips row width = 274
  host.firstChild.style.width = '274px';
  document.body.appendChild(host);
  if (size !== null) host.querySelectorAll('.env-chip-v').forEach(v => { v.style.fontSize = size + 'px'; });
  const row = host.firstChild;
  const chips = [...host.querySelectorAll('.env-chip')].map(ch => {
    const v = ch.querySelector('.env-chip-v');
    return { value: v.textContent, chipW: +ch.getBoundingClientRect().width.toFixed(1),
      valScroll: v.scrollWidth, valClient: v.clientWidth, overflow: v.scrollWidth - v.clientWidth,
      fontSize: getComputedStyle(v).fontSize };
  });
  const total = chips.reduce((a, c) => a + c.chipW, 0) + 8;
  const r = { size: size === null ? 'live-css' : size, chips, total: +total.toFixed(1),
    budget: 274, slack: +(274 - total).toFixed(1),
    maxOverflow: Math.max(...chips.map(c => c.overflow)) };
  host.remove();
  return r; })(__SIZE__)"""

E_GMAIL = """(() => {
  const dom = [...document.querySelectorAll('.rail-dom')].find(e => e.textContent === 'mail.google.com');
  const r = document.createRange(); r.selectNodeContents(dom);
  const textW = r.getBoundingClientRect().width;
  const cs = getComputedStyle(dom);
  return { text: dom.textContent, chars: dom.textContent.length,
    textW: +textW.toFixed(1), avail: dom.parentElement.clientWidth,
    margin: +(dom.parentElement.clientWidth - textW).toFixed(1),
    font: cs.fontFamily.slice(0, 25) + ' ' + cs.fontSize,
    ellipsis: cs.textOverflow, scrollW: dom.scrollWidth, clientW: dom.clientWidth };
})()"""

E_READOUT = """(() => { const ro = document.querySelector('.cal-readout');
  if (!ro) return { present: false };
  const l1 = ro.querySelector('.cal-readout-l1'), l2 = ro.querySelector('.cal-readout-l2');
  return { present: true, l1: l1.textContent, l2: l2.textContent,
    l1h: l1.getBoundingClientRect().height, l2h: l2.getBoundingClientRect().height,
    roH: ro.getBoundingClientRect().height,
    stored: localStorage.getItem('hud_calendar_selection') }; })()"""

E_TASKS_STATE = """(() => ({ dom:[...document.querySelectorAll('.tasks-list li.task .task-text')].map(e=>e.textContent),
  stored: JSON.parse(localStorage.getItem('hud_tasks')||'[]').map(t=>t.text),
  done: [...document.querySelectorAll('.tasks-list li.task')].map(e=>e.classList.contains('done')) }))()"""

E_PLUS_PT = """(() => { const b=document.querySelector('.tasks-plus');
  const r=b.getBoundingClientRect(); return [r.left+r.width/2, r.top+r.height/2]; })()"""

E_DEL_PT2 = """(() => { const b=document.querySelectorAll('.tasks-list li.task .task-del')[1];
  if(!b) return null; const r=b.getBoundingClientRect(); return [r.left+r.width/2, r.top+r.height/2]; })()"""

E_CHECK_PT = """(() => { const b=document.querySelector('.tasks-list li.task .task-check');
  if(!b) return null; const r=b.getBoundingClientRect(); return [r.left+r.width/2, r.top+r.height/2]; })()"""

E_SEED_NOV30 = """(() => { localStorage.setItem('hud_calendar_selection', '2026-11-30'); return 1; })()"""


def run(name, cmds):
    cf = f"{W}/{name}.json"
    of = f"{W}/{name}.out.json"
    json.dump(cmds, open(cf, "w"))
    r = subprocess.run(["node", CDP, cf, of], capture_output=True, text=True, timeout=600)
    if r.returncode != 0:
        print(f"[{name}] driver FAILED rc={r.returncode}\n{r.stdout}\n{r.stderr}")
        sys.exit(1)
    out = json.load(open(of))
    bad = [(i, x) for i, x in enumerate(out) if x.get("ok") is False]
    if bad:
        print(f"[{name}] {len(bad)} FAILED ops: {bad[:3]}")
    print(f"[{name}] done ({len(out)} ops)")
    return out


def main():
    cmds = []
    def add(name, cmd):
        cmds.append(cmd)
        return len(cmds) - 1
    i = {}
    i["launch"] = add("launch", {"op": "launch", "port": 9231, "profile": f"{W}/profiles/s1b", "width": 1440, "height": 900})
    add("emulate", {"op": "emulate", "width": 1440, "height": 900})
    add("nav1", {"op": "navigate", "url": URL})
    add("sleep1", {"op": "sleep", "ms": 2500})
    add("seed", {"op": "eval", "expr": E_SEED})
    add("nav2", {"op": "navigate", "url": URL})
    add("sleep2", {"op": "sleep", "ms": 2000})
    i["boot"] = add("boot", {"op": "eval", "expr": E_BOOT, "await": True})
    i["probe13"] = add("probe13", {"op": "eval", "expr": E_CHIP_PROBE.replace("__SIZE__", "null")})
    i["probe12"] = add("probe12", {"op": "eval", "expr": E_CHIP_PROBE.replace("__SIZE__", "12")})
    i["gmail"] = add("gmail", {"op": "eval", "expr": E_GMAIL})
    i["tasksBefore"] = add("tasksBefore", {"op": "eval", "expr": E_TASKS_STATE})
    add("typeTask", {"op": "type", "selector": ".tasks-input", "text": "v18 add-plus"})
    add("plusClick", {"op": "clickEval", "expr": E_PLUS_PT})
    add("sPlus", {"op": "sleep", "ms": 600})
    i["tasksAdded"] = add("tasksAdded", {"op": "eval", "expr": E_TASKS_STATE})
    add("delClick", {"op": "clickEval", "expr": E_DEL_PT2})
    add("sDel", {"op": "sleep", "ms": 600})
    i["tasksDeleted"] = add("tasksDeleted", {"op": "eval", "expr": E_TASKS_STATE})
    add("checkClick", {"op": "clickEval", "expr": E_CHECK_PT})
    add("sCheck", {"op": "sleep", "ms": 600})
    i["tasksToggled"] = add("tasksToggled", {"op": "eval", "expr": E_TASKS_STATE})
    add("seedNov30", {"op": "eval", "expr": E_SEED_NOV30})
    add("navNov30", {"op": "navigate", "url": URL})
    add("sNov30", {"op": "sleep", "ms": 1500})
    i["nov30"] = add("nov30", {"op": "eval", "expr": E_READOUT})
    add("errors", {"op": "errors"})
    add("close", {"op": "close"})
    out = run("s1b", cmds)
    res = {k: out[idx].get("value") for k, idx in i.items()}
    res["errors"] = out[-2]
    json.dump(res, open(f"{W}/v18_s1b.json", "w"), indent=1)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
