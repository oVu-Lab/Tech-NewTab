#!/usr/bin/env python3
"""v19 S8b: NWS /points cache proof. fail=om; select Dec 10 (OM fails, NWS
serves, /points response cached 24h); clear ONLY the forecast cache;
click Dec 11 (also NWS-covered). Expected: OM fetched again (fail), the
/points call SKIPPED (nwsPoints count unchanged at 1), the forecast
re-fetched (nwsForecast 1 -> 2), readout = NWS Dec 11 values."""
import json, subprocess, sys, os, urllib.request, urllib.parse

sys.path.insert(0, "/home/hatch/workspace/new-tab-hud-src/proof")
import v18_run as v18  # noqa

W = "/tmp/v19work"
PROOF = "/home/hatch/workspace/new-tab-hud-src/proof"
CDP = f"{PROOF}/v19_verify_cdp.mjs"
MOCK = "http://localhost:8911"
URL = "http://localhost:8901/?wxmock=http://localhost:8911"
os.makedirs(f"{W}/profiles/s8b", exist_ok=True)

E_SEED = """((iso) => {
  localStorage.setItem('hud.geo.v1', JSON.stringify({lat: 32.94, lon: -97.13, place: 'Southlake, TX'}));
  localStorage.setItem('hud_calendar_selection', iso);
  localStorage.removeItem('hud_forecast_cache.v1');
  localStorage.removeItem('hud_nws_points.v1');
  return iso; })('2026-12-10')"""

E_CLEAR_FORECAST_ONLY = """(() => { localStorage.removeItem('hud_forecast_cache.v1'); return 'cleared-forecast-only'; })()"""
E_MOCK_COUNTS = """(async () => { const r = await fetch('http://localhost:8911/__counts'); return r.json(); })()"""


def mock_get(path):
    with urllib.request.urlopen(MOCK + path, timeout=10) as r:
        return json.load(r)


def main():
    mock_get("/__control?reset=1&fail=om")
    cmds, man = [], {}
    def add(name, cmd):
        man[name] = len(cmds); cmds.append(cmd)
    add("launch", {"op": "launch", "port": 9252, "profile": f"{W}/profiles/s8b", "width": 1440, "height": 900})
    add("emulate", {"op": "emulate", "width": 1440, "height": 900})
    add("nav1", {"op": "navigate", "url": URL})
    add("sleep1", {"op": "sleep", "ms": 2000})
    add("seed", {"op": "eval", "expr": E_SEED})
    add("nav2", {"op": "navigate", "url": URL})
    add("sleep2", {"op": "sleep", "ms": 3000})
    add("readoutDec10", {"op": "eval", "expr": v18.E_READOUT})
    add("counts1", {"op": "eval", "expr": E_MOCK_COUNTS, "await": True})
    add("clearForecast", {"op": "eval", "expr": E_CLEAR_FORECAST_ONLY})
    add("pt11", {"op": "clickEval", "expr": v18.E_CAL_PT.replace("__DAY__", "'11'")})
    add("s11", {"op": "sleep", "ms": 2500})
    add("readoutDec11", {"op": "eval", "expr": v18.E_READOUT})
    add("counts2", {"op": "eval", "expr": E_MOCK_COUNTS, "await": True})
    add("errors", {"op": "errors"})
    add("close", {"op": "close"})
    json.dump(cmds, open(f"{W}/s8b.json", "w"))
    r = subprocess.run(["node", CDP, f"{W}/s8b.json", f"{W}/s8b.out.json"],
                       capture_output=True, text=True, timeout=600)
    print("driver rc:", r.returncode, r.stdout[-200:], r.stderr[-200:])
    out = json.load(open(f"{W}/s8b.out.json"))
    res = {k: out[i].get("value", out[i]) for k, i in man.items()}
    print(json.dumps(res, indent=1))
    R = {}
    try:
        R = json.load(open(f"{W}/v19_results.json"))
    except Exception:
        pass
    R["s8b"] = res
    json.dump(R, open(f"{W}/v19_results.json", "w"), indent=1)
    print("results merged ->", f"{W}/v19_results.json")


if __name__ == "__main__":
    main()
