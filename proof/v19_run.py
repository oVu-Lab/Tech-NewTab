#!/usr/bin/env python3
"""v19 verification orchestrator — drives headless Chromium via v19_verify_cdp.mjs.
Mock weather lives on :8911 (proof/v19_mock.mjs); the HUD is served from
dist/ on :8901 (already running). Sessions use a FRESH Chrome profile each
(the SW is cache-first, so a reused profile would serve a stale shell).

 S1 1440x900: OM success (Dec 15), Dec 23 no-forecast via cache shortcut,
    today Dec 7, toggle-off, tasks, regress, pulse, lanes, shots
 S2 1142x576: calendar fit with 0 and 5 tasks
 S3 1440x700: fit
 S4 390x844: icon-only rail, chip 2+1 wrap, cal fit
 S5 reduced motion
 S6 hardened file boot check
 S7 fallback scenarios (a)-(g) + past date + live-blocked + __hudWxEndpoints
 S8 loading state (mount + click, 1200ms mock delay) + cache reuse proof
Raw outputs to /tmp/v19work/*.out.json; proof PNGs into proof/.
"""
import json, subprocess, sys, os, urllib.request, urllib.parse

sys.path.insert(0, "/home/hatch/workspace/new-tab-hud-src/proof")
import v18_run as v18  # noqa: E402 — reuses the v18 eval strings (boot/fit/regress/...)

W = "/tmp/v19work"
RAW = f"{W}/raw"
PROOF = "/home/hatch/workspace/new-tab-hud-src/proof"
CDP = f"{PROOF}/v19_verify_cdp.mjs"
MOCK = "http://localhost:8911"
URL = "http://localhost:8901/?wxmock=http://localhost:8911"
URL_NOMOCK = "http://localhost:8901/"
URLH = "http://localhost:8901/index.hardened.html"
os.makedirs(RAW, exist_ok=True)
for s in ("s1", "s2", "s3", "s4", "s5", "s6", "s7a", "s7b", "s7b2", "s7c", "s7d",
          "s7e", "s7f", "s7g", "s7g2", "s7live", "s7ep", "s8"):
    os.makedirs(f"{W}/profiles/{s}", exist_ok=True)

E_BOOT = v18.E_BOOT
E_FONTS_FIT = v18.E_FONTS_FIT
E_HOVER_PT = v18.E_HOVER_PT
E_HOVER = v18.E_HOVER
E_READOUT = v18.E_READOUT
E_CAL_FIT = v18.E_CAL_FIT
E_CAL_PT = v18.E_CAL_PT
E_REGRESS = v18.E_REGRESS
E_LANES = v18.E_LANES
E_390 = v18.E_390
E_RM_SNAP = v18.E_RM_SNAP
E_RM_DIFF = v18.E_RM_DIFF
E_RAIL_CLIP = v18.E_RAIL_CLIP

E_SEED = """((iso, n) => {
  localStorage.setItem('hud.geo.v1', JSON.stringify({lat: 32.94, lon: -97.13, place: 'Southlake, TX'}));
  const tasks = Array.from({length: n}, (_, i) => ({id: 'v19-t'+i, text: 'v19 task ' + (i+1), done: false}));
  localStorage.setItem('hud_tasks', JSON.stringify(tasks));
  localStorage.setItem('hud_calendar_selection', iso);
  localStorage.removeItem('hud_forecast_cache.v1');
  localStorage.removeItem('hud_nws_points.v1');
  return iso; })(__ISO__, __N__)"""

E_SEED_SEL = """((iso) => { localStorage.setItem('hud_calendar_selection', iso); return iso; })(__ISO__)"""

E_TASKS_STATE = """(() => ({ dom: [...document.querySelectorAll('.tasks-list li.task .task-text')].map(e => e.textContent),
  stored: JSON.parse(localStorage.getItem('hud_tasks') || '[]').map(t => t.text),
  done: [...document.querySelectorAll('.tasks-list li.task')].map(e => e.classList.contains('done')) }))()"""

E_DEL_PT2 = v18.E_DEL_PT2
E_CHECK_PT = v18.E_CHECK_PT
E_PLUS_PT = v18.E_PLUS_PT

E_CACHE_STATE = """(() => { const c = JSON.parse(localStorage.getItem('hud_forecast_cache.v1') || 'null');
  const n = JSON.parse(localStorage.getItem('hud_nws_points.v1') || 'null');
  return { cache: c ? { fetchedAt: c.fetchedAt, ageMs: Date.now() - c.fetchedAt, lat: c.lat, lon: c.lon, sources: Object.keys(c.payloads || {}) } : null,
           nwsPoints: n ? { fetchedAt: n.fetchedAt, ageMs: Date.now() - n.fetchedAt, url: n.forecastUrl } : null }; })()"""

E_POLL_L2 = """(async (ms) => { const out = []; const t0 = Date.now();
  while (Date.now() - t0 < ms) { const l2 = document.querySelector('.cal-readout-l2');
    out.push([Date.now() - t0, l2 ? l2.textContent : null]); await new Promise(r => setTimeout(r, 150)); }
  return out; })(__MS__)"""

E_CLEAR_CACHE = """(() => { localStorage.removeItem('hud_forecast_cache.v1'); return 'cleared'; })()"""

E_L2_ONLY = """(() => { const l2 = document.querySelector('.cal-readout-l2'); return l2 ? l2.textContent : null; })()"""

E_MOCK_COUNTS = """(async () => { const r = await fetch('http://localhost:8911/__counts'); return r.json(); })()"""

EXPECTED_L2 = {
    "2026-12-15": "HIGH 68°F · LOW 41°F · RAIN 20% · SUNRISE 7:12 AM · SUNSET 5:28 PM · PARTLY CLOUDY · OPEN-METEO",
    "2026-12-07": "HIGH 66°F · LOW 44°F · RAIN 10% · SUNRISE 7:11 AM · SUNSET 5:27 PM · CLEAR · OPEN-METEO",
    "2026-12-10-om": "HIGH 60°F · LOW 40°F · RAIN 0% · SUNRISE 7:13 AM · SUNSET 5:28 PM · MAINLY CLEAR · OPEN-METEO",
    "2026-12-10-nws": "HIGH 64°F · LOW 45°F · RAIN 30% · CLOUDY · NWS",
    "2026-12-12": "HIGH 59°F · LOW 41°F · RAIN 10% · PARTLY CLOUDY · MET.NO",
    "2026-12-13": "HIGH 64°F · LOW 46°F · PARTLY CLOUDY · 7TIMER",
    "2026-12-09": "HIGH 66°F · LOW 44°F · RAIN 40% · SUNRISE 7:14 AM · SUNSET 5:26 PM · RAIN · WTTR.IN",
}
EXPECTED_L1 = {
    "2026-12-15": "TUESDAY, DECEMBER 15, 2026",
    "2026-12-07": "MONDAY, DECEMBER 7, 2026",
    "2026-12-10": "THURSDAY, DECEMBER 10, 2026",
    "2026-12-12": "SATURDAY, DECEMBER 12, 2026",
    "2026-12-13": "SUNDAY, DECEMBER 13, 2026",
    "2026-12-09": "WEDNESDAY, DECEMBER 9, 2026",
    "2026-12-23": "WEDNESDAY, DECEMBER 23, 2026",
    "2026-12-16": "WEDNESDAY, DECEMBER 16, 2026",
    "2027-01-06": "WEDNESDAY, JANUARY 6, 2027",
    "2026-11-30": "MONDAY, NOVEMBER 30, 2026",
}


def mock_get(path):
    with urllib.request.urlopen(MOCK + path, timeout=10) as r:
        return json.load(r)


def mock_ctl(**kw):
    q = urllib.parse.urlencode(kw)
    return mock_get("/__control?" + q)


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


def seed_nav(cmds, add, iso, n, url=URL, sleep_ms=2500):
    add("seed", {"op": "eval", "expr": E_SEED.replace("__ISO__", repr(iso)).replace("__N__", str(n))})
    add("nav", {"op": "navigate", "url": url})
    add("sleep", {"op": "sleep", "ms": sleep_ms})


def main():
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    R = {}
    # merge with any results already on disk (single-session runs must not
    # wipe earlier sessions)
    _prev = f"{W}/v19_results.json"
    if os.path.exists(_prev):
        try:
            R.update(json.load(open(_prev)))
        except Exception:
            pass
    print("mock ping:", mock_get("/__ping"))

    if which in ("all", "s1"):
        mock_ctl(reset="1")
        cmds, man = [], {}
        add = build(cmds, man)
        add("launch", {"op": "launch", "port": 9233, "profile": f"{W}/profiles/s1", "width": 1440, "height": 900})
        add("emulate1440", {"op": "emulate", "width": 1440, "height": 900})
        add("nav1", {"op": "navigate", "url": URL})
        add("sleep1", {"op": "sleep", "ms": 2500})
        seed_nav(cmds, add, "2026-12-15", 2)
        add("boot", {"op": "eval", "expr": E_BOOT, "await": True})
        add("sleep3", {"op": "sleep", "ms": 1500})
        add("fontsFit", {"op": "eval", "expr": E_FONTS_FIT, "await": True})
        add("hoverPt", {"op": "eval", "expr": E_HOVER_PT})
        add("hoverMove", {"op": "move", "x": 140, "y": 120})
        add("hoverSleep", {"op": "sleep", "ms": 400})
        add("hover", {"op": "eval", "expr": E_HOVER})
        add("readoutDec15", {"op": "eval", "expr": E_READOUT})
        add("cacheAfter15", {"op": "eval", "expr": E_CACHE_STATE})
        # Dec 23: beyond every window — fresh cache holds OM Dec 7-22 only,
        # so NO FORECAST with ZERO new fetches (cache-shortcut path)
        add("pt23", {"op": "clickEval", "expr": E_CAL_PT.replace("__DAY__", "'23'")})
        add("s23", {"op": "sleep", "ms": 800})
        add("readoutDec23", {"op": "eval", "expr": E_READOUT})
        # today (Dec 7): cache hit, OM values, today fill wins
        add("pt07", {"op": "clickEval", "expr": E_CAL_PT.replace("__DAY__", "'07'")})
        add("s07", {"op": "sleep", "ms": 800})
        add("readoutToday", {"op": "eval", "expr": E_READOUT})
        # toggle off: click today again
        add("pt07b", {"op": "clickEval", "expr": E_CAL_PT.replace("__DAY__", "'07'")})
        add("s07b", {"op": "sleep", "ms": 600})
        add("readoutToggleOff", {"op": "eval", "expr": E_READOUT})
        # back to Dec 15 (cache hit again)
        add("pt15", {"op": "clickEval", "expr": E_CAL_PT.replace("__DAY__", "'15'")})
        add("s15", {"op": "sleep", "ms": 800})
        add("readoutDec15b", {"op": "eval", "expr": E_READOUT})
        # tasks: add via + button, delete 2nd, toggle 1st
        add("tasksBefore", {"op": "eval", "expr": E_TASKS_STATE})
        add("typeTask", {"op": "type", "selector": ".tasks-input", "text": "v19 add-plus"})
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
        add("shot1440", {"op": "shot", "path": f"{PROOF}/v19_fit_1440x900.png"})
        add("errors1", {"op": "errors"})
        add("close", {"op": "close"})
        out = run("s1", cmds, man)
        R["s1"] = {k: val(out, man, k) for k in man if k not in ("launch", "close") and out[man[k]].get("op") in ("eval", "evalFile", "errors", "clickEval", "move")}
        R["s1_counts"] = mock_get("/__counts")
        R["s1_ops"] = out

    if which in ("all", "s2"):
        mock_ctl(reset="1")
        cmds, man = [], {}
        add = build(cmds, man)
        add("launch", {"op": "launch", "port": 9234, "profile": f"{W}/profiles/s2", "width": 1142, "height": 576})
        add("emulate1142", {"op": "emulate", "width": 1142, "height": 576})
        add("nav1", {"op": "navigate", "url": URL})
        add("sleep1", {"op": "sleep", "ms": 2500})
        add("seed0", {"op": "eval", "expr": E_SEED.replace("__ISO__", repr("2026-12-15")).replace("__N__", "0")})
        add("nav0", {"op": "navigate", "url": URL})
        add("sleep2", {"op": "sleep", "ms": 2000})
        add("boot0", {"op": "eval", "expr": E_BOOT, "await": True})
        add("fit0", {"op": "eval", "expr": E_CAL_FIT})
        add("readout0", {"op": "eval", "expr": E_READOUT})
        add("shot0", {"op": "shot", "path": f"{PROOF}/v19_fit_1142x576.png"})
        add("seed5", {"op": "eval", "expr": E_SEED.replace("__ISO__", repr("2026-12-15")).replace("__N__", "5")})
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
        mock_ctl(reset="1")
        cmds, man = [], {}
        add = build(cmds, man)
        add("launch", {"op": "launch", "port": 9235, "profile": f"{W}/profiles/s3", "width": 1440, "height": 700})
        add("emulate700", {"op": "emulate", "width": 1440, "height": 700})
        add("nav1", {"op": "navigate", "url": URL})
        add("sleep1", {"op": "sleep", "ms": 2500})
        seed_nav(cmds, add, "2026-12-15", 2)
        add("boot", {"op": "eval", "expr": E_BOOT, "await": True})
        add("fit", {"op": "eval", "expr": E_CAL_FIT})
        add("readout", {"op": "eval", "expr": E_READOUT})
        add("shot", {"op": "shot", "path": f"{PROOF}/v19_fit_1440x700.png"})
        add("errors", {"op": "errors"})
        add("close", {"op": "close"})
        out = run("s3", cmds, man)
        R["s3"] = {k: val(out, man, k) for k in man if out[man[k]].get("op") in ("eval", "errors")}

    if which in ("all", "s4"):
        mock_ctl(reset="1")
        cmds, man = [], {}
        add = build(cmds, man)
        add("launch", {"op": "launch", "port": 9236, "profile": f"{W}/profiles/s4", "width": 390, "height": 844})
        add("emulate390", {"op": "emulate", "width": 390, "height": 844})
        add("nav1", {"op": "navigate", "url": URL})
        add("sleep1", {"op": "sleep", "ms": 2500})
        seed_nav(cmds, add, "2026-12-15", 2)
        add("boot", {"op": "eval", "expr": E_BOOT, "await": True})
        add("fit390", {"op": "eval", "expr": E_390})
        add("fitCal", {"op": "eval", "expr": E_CAL_FIT})
        add("readout", {"op": "eval", "expr": E_READOUT})
        add("shot", {"op": "shot", "path": f"{PROOF}/v19_fit_390x844.png"})
        add("scrollCal", {"op": "eval", "expr": "window.scrollTo(0, 1200)"})
        add("sScroll", {"op": "sleep", "ms": 800})
        add("shotScrolled", {"op": "shot", "path": f"{PROOF}/v19_390_scrolled.png"})
        add("errors", {"op": "errors"})
        add("close", {"op": "close"})
        out = run("s4", cmds, man)
        R["s4"] = {k: val(out, man, k) for k in man if out[man[k]].get("op") in ("eval", "errors")}

    if which in ("all", "s5"):
        cmds, man = [], {}
        add = build(cmds, man)
        add("launch", {"op": "launch", "port": 9237, "profile": f"{W}/profiles/s5", "width": 1440, "height": 900})
        add("emulateRM", {"op": "emulate", "width": 1440, "height": 900, "reducedMotion": True})
        add("nav1", {"op": "navigate", "url": URL})
        add("sleep1", {"op": "sleep", "ms": 3000})
        add("rmsnap", {"op": "eval", "expr": E_RM_SNAP})
        add("sleep2", {"op": "sleep", "ms": 3000})
        add("rmdiff", {"op": "eval", "expr": E_RM_DIFF})
        add("rmshot", {"op": "shot", "path": f"{PROOF}/v19_reduced_motion.png"})
        add("errors", {"op": "errors"})
        add("close", {"op": "close"})
        out = run("s5", cmds, man)
        R["s5"] = {k: val(out, man, k) for k in man if out[man[k]].get("op") in ("eval", "errors")}

    if which in ("all", "s6"):
        cmds, man = [], {}
        add = build(cmds, man)
        add("launch", {"op": "launch", "port": 9238, "profile": f"{W}/profiles/s6", "width": 1440, "height": 900})
        add("emulate1440", {"op": "emulate", "width": 1440, "height": 900})
        add("navH", {"op": "navigate", "url": URLH})
        add("sleep1", {"op": "sleep", "ms": 4000})
        add("bootH", {"op": "eval", "expr": "({ booted: window.__hudBooted, root: document.getElementById('root').children.length, time: (document.querySelector('.face-time')||{}).textContent, title: document.title })"})
        add("shotH", {"op": "shot", "path": f"{PROOF}/v19_hardened_fit_1440x900.png"})
        add("errors", {"op": "errors"})
        add("close", {"op": "close"})
        out = run("s6", cmds, man)
        R["s6"] = {k: val(out, man, k) for k in man if out[man[k]].get("op") in ("eval", "errors")}

    if which in ("all", "s7"):
        # (a) is proven in S1 (OM success, counts om=1, rest 0).
        scenarios = [
            # name, profile, port, fail, failTimeout, iso, sleep_ms, url, initScript
            ("b_nws", "s7b", 9241, "om", "", "2026-12-10", 3000, URL, None),
            ("b2_timeout", "s7b2", 9242, "", "om", "2026-12-10", 9000, URL, None),
            ("c_met", "s7c", 9243, "om,nws", "", "2026-12-12", 3000, URL, None),
            ("d_7timer", "s7d", 9244, "om,nws,met", "", "2026-12-13", 3000, URL, None),
            ("e_wttr", "s7e", 9245, "om,nws,met,seven", "", "2026-12-09", 3000, URL, None),
            ("f_allfail", "s7f", 9246, "om,nws,met,seven,wttr", "", "2026-12-15", 4000, URL, None),
            ("g_30days", "s7g", 9247, "", "", "2027-01-06", 4000, URL, None),
            ("g2_past", "s7g2", 9248, "", "", "2026-11-30", 4000, URL, None),
            ("live_blocked", "s7live", 9249, "", "", "2026-12-15", 6000, URL_NOMOCK, None),
            ("endpoints_obj", "s7ep", 9251, "", "", "2026-12-15", 3000, URL_NOMOCK,
             "window.__hudWxEndpoints = {'open-meteo':'http://localhost:8911/om','nws':'http://localhost:8911/nws','metno':'http://localhost:8911/met','7timer':'http://localhost:8911/7t','wttr':'http://localhost:8911/wttr'};"),
        ]
        R["s7"] = {}
        for (name, prof, port, fail, fto, iso, sleep_ms, url, init) in scenarios:
            mock_ctl(reset="1", fail=fail, failTimeout=fto)
            cmds, man = [], {}
            add = build(cmds, man)
            add("launch", {"op": "launch", "port": port, "profile": f"{W}/profiles/{prof}", "width": 1440, "height": 900})
            add("emulate", {"op": "emulate", "width": 1440, "height": 900})
            if init:
                add("initScript", {"op": "initScript", "expr": init})
            add("nav1", {"op": "navigate", "url": url})
            add("sleep1", {"op": "sleep", "ms": 2000})
            add("seed", {"op": "eval", "expr": E_SEED.replace("__ISO__", repr(iso)).replace("__N__", "0")})
            add("nav2", {"op": "navigate", "url": url})
            add("sleep2", {"op": "sleep", "ms": sleep_ms})
            add("readout", {"op": "eval", "expr": E_READOUT})
            add("cache", {"op": "eval", "expr": E_CACHE_STATE})
            add("errors", {"op": "errors"})
            add("close", {"op": "close"})
            out = run("s7_" + name, cmds, man)
            R["s7"][name] = {
                "readout": val(out, man, "readout"),
                "cache": val(out, man, "cache"),
                "counts": mock_get("/__counts"),
                "exceptions": (val(out, man, "errors") or {}).get("exceptions", []),
            }

    if which in ("all", "s8"):
        # loading (mount + click) with a 1200ms OM delay, then cache reuse
        mock_ctl(reset="1", delayMs="1200", delaySource="om")
        cmds, man = [], {}
        add = build(cmds, man)
        add("launch", {"op": "launch", "port": 9250, "profile": f"{W}/profiles/s8", "width": 1440, "height": 900})
        add("emulate1440", {"op": "emulate", "width": 1440, "height": 900})
        add("nav1", {"op": "navigate", "url": URL})
        add("sleep1", {"op": "sleep", "ms": 2000})
        add("seed", {"op": "eval", "expr": E_SEED.replace("__ISO__", repr("2026-12-15")).replace("__N__", "0")})
        add("nav2", {"op": "navigate", "url": URL})
        add("pollMount", {"op": "eval", "expr": E_POLL_L2.replace("__MS__", "4000"), "await": True})
        add("readoutAfterMount", {"op": "eval", "expr": E_READOUT})
        add("countsAfterMount", {"op": "eval", "expr": E_MOCK_COUNTS, "await": True})
        # cache: click Dec 10 — OM cache covers it, expect ZERO new fetches
        add("pt10", {"op": "clickEval", "expr": E_CAL_PT.replace("__DAY__", "'10'")})
        add("s10", {"op": "sleep", "ms": 1200})
        add("readoutDec10", {"op": "eval", "expr": E_READOUT})
        add("countsAfterClick10", {"op": "eval", "expr": E_MOCK_COUNTS, "await": True})
        # reload: readout must reuse cache (no re-fetch)
        add("navReload", {"op": "navigate", "url": URL})
        add("sReload", {"op": "sleep", "ms": 2500})
        add("readoutReload", {"op": "eval", "expr": E_READOUT})
        add("countsAfterReload", {"op": "eval", "expr": E_MOCK_COUNTS, "await": True})
        # click-loading: clear cache, click Dec 16, poll mid-flight
        add("clearCache", {"op": "eval", "expr": E_CLEAR_CACHE})
        add("pt16", {"op": "clickEval", "expr": E_CAL_PT.replace("__DAY__", "'16'")})
        add("pollClick", {"op": "eval", "expr": E_POLL_L2.replace("__MS__", "3500"), "await": True})
        add("readoutDec16", {"op": "eval", "expr": E_READOUT})
        add("countsEnd", {"op": "eval", "expr": E_MOCK_COUNTS, "await": True})
        add("cacheEnd", {"op": "eval", "expr": E_CACHE_STATE})
        add("errors", {"op": "errors"})
        add("close", {"op": "close"})
        out = run("s8", cmds, man)
        R["s8"] = {k: val(out, man, k) for k in man if out[man[k]].get("op") in ("eval", "errors")}
        R["s8_counts_final"] = mock_get("/__counts")

    json.dump(R, open(f"{W}/v19_results.json", "w"), indent=1)
    print("results ->", f"{W}/v19_results.json")


if __name__ == "__main__":
    main()
