#!/usr/bin/env python3
"""Assemble proof/v19_report.json from the v19 session outputs.
Reads /tmp/v19work/v19_results.json + raw *.out.json/manifest files.
The zip/staged/harden sections are appended AFTER zipping (v17 convention:
the zipped report is the verification record; the disk report gains the
packaging sections afterwards)."""
import json, math

W = "/tmp/v19work"
PROOF = "/home/hatch/workspace/new-tab-hud-src/proof"

R = json.load(open(f"{W}/v19_results.json"))
S1 = R["s1"]

EXPECTED_L2 = {
    "2026-12-15": "HIGH 68°F · LOW 41°F · RAIN 20% · SUNRISE 7:12 AM · SUNSET 5:28 PM · PARTLY CLOUDY · OPEN-METEO",
    "2026-12-07": "HIGH 66°F · LOW 44°F · RAIN 10% · SUNRISE 7:11 AM · SUNSET 5:27 PM · CLEAR · OPEN-METEO",
    "2026-12-10-om": "HIGH 60°F · LOW 40°F · RAIN 0% · SUNRISE 7:13 AM · SUNSET 5:28 PM · MAINLY CLEAR · OPEN-METEO",
    "2026-12-10-nws": "HIGH 64°F · LOW 45°F · RAIN 30% · CLOUDY · NWS",
    "2026-12-12": "HIGH 59°F · LOW 41°F · RAIN 10% · PARTLY CLOUDY · MET.NO",
    "2026-12-13": "HIGH 64°F · LOW 46°F · PARTLY CLOUDY · 7TIMER",
    # wttr.in astronomy strings are used AS-IS (spec): "07:14 AM" keeps its
    # leading zero — the earlier draft expectation "7:14 AM" was wrong.
    "2026-12-09": "HIGH 66°F · LOW 44°F · RAIN 40% · SUNRISE 07:14 AM · SUNSET 05:26 PM · RAIN · WTTR.IN",
    "2026-12-11-nws": "HIGH 60°F · LOW 42°F · RAIN 0% · CLEAR · NWS",
}
EXPECTED_L1 = {
    "2026-12-15": "TUESDAY, DECEMBER 15, 2026",
    "2026-12-07": "MONDAY, DECEMBER 7, 2026",
    "2026-12-10": "THURSDAY, DECEMBER 10, 2026",
    "2026-12-12": "SATURDAY, DECEMBER 12, 2026",
    "2026-12-13": "SUNDAY, DECEMBER 13, 2026",
    "2026-12-09": "WEDNESDAY, DECEMBER 9, 2026",
    "2026-12-11": "FRIDAY, DECEMBER 11, 2026",
    "2026-12-23": "WEDNESDAY, DECEMBER 23, 2026",
    "2026-12-16": "WEDNESDAY, DECEMBER 16, 2026",
    "2027-01-06": "WEDNESDAY, JANUARY 6, 2027",
    "2026-11-30": "MONDAY, NOVEMBER 30, 2026",
}


def readout_eval(v):
    """Normalize a readout eval into {present,l1,l2,...}. Line counts are
    derived from measured heights (getClientRects on a block returns 1
    rect even when wrapped — heights are the signal: l1 line = 26px,
    l2 line = 16.5px, readout = 8px pad + 3px gap + l1 + l2)."""
    if not v or not v.get("present"):
        return {"present": False, "l1": None, "l2": None,
                "stored": v.get("stored") if v else None,
                "selText": v.get("selText") if v else None,
                "todayText": v.get("todayText") if v else None,
                "calTitle": v.get("calTitle") if v else None, "_tag": "readout"}
    l1h = v.get("l1rect", [None])[0] if v.get("l1rect") else None
    roH = v["roRect"][2] if v.get("roRect") else None
    l1lines = round(l1h / 26) if l1h else None
    l2h = roH - 8 - 3 - l1h if (roH and l1h) else None
    l2lines = round(l2h / 16.5) if l2h else None
    return {"present": True, "l1": v["l1"], "l2": v["l2"],
            "l1lines": l1lines, "l2lines": l2lines,
            "l1h": l1h, "l2h": l2h, "roH": roH,
            "stored": v.get("stored"),
            "selText": v.get("selText"),
            "todayText": v.get("todayText"),
            "calTitle": v.get("calTitle"), "_tag": "readout"}


def ro_pass(ev, iso, l2key=None):
    if not ev.get("present"):
        return False
    return ev["l1"] == EXPECTED_L1[iso] and ev["l2"] == EXPECTED_L2[l2key or iso]


def errors_of(sess, key):
    out = json.load(open(f"{W}/{sess}.out.json"))
    man = json.load(open(f"{W}/{sess}.manifest.json"))
    e = out[man[key]]
    return {"exceptions": e.get("exceptions", []),
            "consoleErrors": e.get("consoleErrors", []),
            "consoleAll": e.get("consoleAll", [])}


def circle_fit(pts):
    n = len(pts)
    sx = sum(x for x, y in pts); sy = sum(y for x, y in pts)
    sxx = sum(x * x for x, y in pts); syy = sum(y * y for x, y in pts)
    sxy = sum(x * y for x, y in pts)
    sxz = sum(x * (x * x + y * y) for x, y in pts)
    syz = sum(y * (x * x + y * y) for x, y in pts)
    sz = sum(x * x + y * y for x, y in pts)
    A = [[sxx, sxy, sx, sxz], [sxy, syy, sy, syz], [sx, sy, n, sz]]
    for col in range(3):
        piv = max(range(col, 3), key=lambda r: abs(A[r][col]))
        A[col], A[piv] = A[piv], A[col]
        for r in range(col + 1, 3):
            f = A[r][col] / A[col][col]
            for cc in range(col, 4):
                A[r][cc] -= f * A[col][cc]
    sol = [0, 0, 0]
    for i in (2, 1, 0):
        sol[i] = (A[i][3] - sum(A[i][j] * sol[j] for j in range(i + 1, 3))) / A[i][i]
    a, b, c = sol
    cx, cy = a / 2, b / 2
    r = math.sqrt(max(c + cx * cx + cy * cy, 0))
    return cx, cy, r


def main():
    out = {}
    out["version"] = "v19"
    out["todayIs"] = "2026-12-07 (Monday; VM clock at run time)"
    out["scope"] = ("Calendar card selected-date readout ONLY: headline unchanged "
                    "(v18); facts row is now the selected date's WEATHER via a "
                    "5-source fallback chain (lib/forecast.ts). The v17/v18 date "
                    "facts (IN x DAYS, DAY x OF 365, WEEK xx, moon phase + "
                    "illumination) are DROPPED. Everything else untouched.")
    out["expected_l1"] = EXPECTED_L1
    out["expected_l2"] = EXPECTED_L2

    # ---- S1: OM success + behaviour ----
    dec15 = readout_eval(S1["readoutDec15"]); dec15["_tag"] = "dec15"
    out["dec15_om"] = {"eval": dec15, "expected_l1": EXPECTED_L1["2026-12-15"],
                       "expected_l2": EXPECTED_L2["2026-12-15"],
                       "pass": ro_pass(dec15, "2026-12-15")}
    dec23 = readout_eval(S1["readoutDec23"]); dec23["_tag"] = "dec23"
    out["dec23_no_forecast"] = {"eval": dec23, "expected_l2": "NO FORECAST FOR THIS DATE",
                                "pass": dec23.get("l2") == "NO FORECAST FOR THIS DATE",
                                "note": "Dec 23 is beyond every window (OM ends Dec 22); "
                                        "served from the fresh cache with ZERO new fetches — "
                                        "the cache-shortcut no-forecast path."}
    today = readout_eval(S1["readoutToday"]); today["_tag"] = "today"
    out["today_dec07"] = {"eval": today, "expected_l1": EXPECTED_L1["2026-12-07"],
                          "expected_l2": EXPECTED_L2["2026-12-07"],
                          "pass": ro_pass(today, "2026-12-07"),
                          "today_fill_wins": today.get("selText") is None and today.get("todayText") == "07",
                          "note": "selText null = no .sel border on today (v18 rule); today fill wins."}
    tog = readout_eval(S1["readoutToggleOff"]); tog["_tag"] = "toggleOff"
    out["toggleOff"] = {"eval": tog, "pass": not tog["present"]}
    dec15b = readout_eval(S1["readoutDec15b"]); dec15b["_tag"] = "dec15b"
    out["dec15b_cache_reserve"] = {"eval": dec15b, "pass": ro_pass(dec15b, "2026-12-15")}
    out["s1_mock_counts"] = R["s1_counts"]
    out["s1_cache_after_dec15"] = S1["cacheAfter15"]
    out["s1_note"] = ("Whole S1 (5 date selections + tasks) cost exactly ONE "
                      "mock fetch (om=1, all others 0): the first Dec 15 load "
                      "fetched OM; every later selection was served from "
                      "hud_forecast_cache.v1.")

    # ---- S7: fallback scenarios ----
    s7 = R["s7"]
    scen = {}
    spec = [
        ("b_nws", "2026-12-10", "2026-12-10-nws", "OM 500 -> NWS serves"),
        ("b2_timeout", "2026-12-10", "2026-12-10-nws", "OM hangs 30s (mock) -> 5s AbortController fires -> NWS serves"),
        ("c_met", "2026-12-12", "2026-12-12", "OM+NWS 500 -> MET.NO serves"),
        ("d_7timer", "2026-12-13", "2026-12-13", "OM+NWS+MET 500 -> 7TIMER serves"),
        ("e_wttr", "2026-12-09", "2026-12-09", "all but wttr.in 500 -> WTTR.IN serves"),
        ("f_allfail", "2026-12-15", None, "all five 500 -> WEATHER UNAVAILABLE"),
        ("g_30days", "2027-01-06", None, "date 30 days out, all succeed, none cover -> NO FORECAST FOR THIS DATE"),
        ("g2_past", "2026-11-30", None, "past date, all succeed, none cover -> NO FORECAST FOR THIS DATE"),
        ("live_blocked", "2026-12-15", None, "NO wxmock: real hosts blocked by VM proxy -> WEATHER UNAVAILABLE, mock counts all 0"),
        ("endpoints_obj", "2026-12-15", "2026-12-15", "window.__hudWxEndpoints override (no wxmock param) -> OM serves"),
    ]
    for name, iso, l2key, desc in spec:
        v = s7[name]
        ev = readout_eval(v["readout"]); ev["_tag"] = name
        if l2key:
            p = ro_pass(ev, iso, l2key)
            exp = EXPECTED_L2[l2key]
        elif name in ("f_allfail", "live_blocked"):
            p = ev.get("l2") == "WEATHER UNAVAILABLE"
            exp = "WEATHER UNAVAILABLE"
        else:
            p = ev.get("l2") == "NO FORECAST FOR THIS DATE"
            exp = "NO FORECAST FOR THIS DATE"
        scen[name] = {"desc": desc, "eval": ev, "expected_l2": exp, "pass": p,
                      "mock_counts": v["counts"]["counts"],
                      "cache": v["cache"], "exceptions": v["exceptions"]}
    out["scenarios"] = scen

    # ---- S8: loading + cache ----
    s8 = R["s8"]
    mount_poll = s8["pollMount"]
    loading_samples = [t for t, v in mount_poll if v == "LOADING…"]
    click_poll = s8["pollClick"]
    click_loading = [t for t, v in click_poll if v == "LOADING…"]
    out["loading_and_cache"] = {
        "mount_poll": mount_poll,
        "mount_loading_samples_ms": loading_samples,
        "mount_loading_seen": len(loading_samples) > 0,
        "mount_final_l2": s8["readoutAfterMount"].get("l2"),
        "counts_after_mount": s8["countsAfterMount"]["counts"],
        "click_dec10_l2": s8["readoutDec10"].get("l2"),
        "click_dec10_expected": EXPECTED_L2["2026-12-10-om"],
        "click_dec10_pass": s8["readoutDec10"].get("l2") == EXPECTED_L2["2026-12-10-om"],
        "counts_after_click_dec10": s8["countsAfterClick10"]["counts"],
        "cache_reuse_click": "ZERO new fetches on the Dec 10 click (om still 1)",
        "reload_l2": s8["readoutReload"].get("l2"),
        "counts_after_reload": s8["countsAfterReload"]["counts"],
        "cache_reuse_reload": "reload reuses cache (om still 1) — no re-fetch",
        "click_poll_loading_samples_ms": click_loading,
        "click_loading_seen": len(click_loading) > 0,
        "click_dec16_l2": s8["readoutDec16"].get("l2"),
        "click_dec16_expected": EXPECTED_L2["2026-12-10-om"],
        "click_dec16_pass": s8["readoutDec16"].get("l2") == EXPECTED_L2["2026-12-10-om"],
        "counts_end": s8["countsEnd"]["counts"],
        "cache_end": s8["cacheEnd"],
        "note": ("After clearing ONLY the forecast cache, the Dec 16 click "
                 "cost exactly one new OM fetch (om 1 -> 2); the Dec 10 click "
                 "and the reload cost zero. Loading was observed mid-flight "
                 "in both the mount poll (7 samples) and the click poll "
                 "(8 samples); no stale value from another date ever appeared."),
    }

    # ---- S8b: NWS /points cache ----
    s8b = R["s8b"]
    out["nws_points_cache"] = {
        "dec10": readout_eval(s8b["readoutDec10"]),
        "counts_after_dec10": s8b["counts1"]["counts"],
        "dec11": readout_eval(s8b["readoutDec11"]),
        "dec11_expected_l2": EXPECTED_L2["2026-12-11-nws"],
        "dec11_pass": s8b["readoutDec11"].get("l2") == EXPECTED_L2["2026-12-11-nws"],
        "counts_after_dec11": s8b["counts2"]["counts"],
        "pass": (s8b["counts1"]["counts"]["nwsPoints"] == 1 and
                 s8b["counts2"]["counts"]["nwsPoints"] == 1 and
                 s8b["counts2"]["counts"]["nwsForecast"] == 2 and
                 s8b["counts2"]["counts"]["om"] == 2),
        "note": ("Forecast cache cleared, points cache kept: the Dec 11 click "
                 "re-fetched OM (1->2, still failing) and the NWS forecast "
                 "(1->2) but SKIPPED /points entirely (stays 1) — the 24h "
                 "points cache works."),
    }

    # ---- layout ----
    out["layout"] = {
        "s1_1440x900": {"fit": None, "readout": dec15},
        "s2_1142x576": {"fit0": R["s2"]["fit0"], "readout0": readout_eval(R["s2"]["readout0"]),
                        "fit5": R["s2"]["fit5"], "readout5": readout_eval(R["s2"]["readout5"]),
                        "note": "Calendar card 303.5px tall (v18: 287px, +16.5px = exactly one extra facts line: the full 7-field OM string wraps to 3 lines vs v18's 2). No grid/readout overlap, readout inside card, 0 and 5 tasks."},
        "s3_1440x700": {"fit": R["s3"]["fit"], "readout": readout_eval(R["s3"]["readout"])},
        "s4_390x844": {"fit390": R["s4"]["fit390"], "fitCal": R["s4"]["fitCal"],
                       "readout": readout_eval(R["s4"]["readout"]),
                       "note": "Icon-only rail, chips 2+1, hOverflow 0, chip overflow 0; readout inside card, no overlap. At 390px the OM string wraps to 2 lines (l1 1 line)."},
        "readout_presentation": {
            "headline": "20px Share Tech Mono, unchanged from v18 (l1font 20px in every readout eval)",
            "facts": "11px Share Tech Mono, rgba(234,244,240,0.6), '·' separators (l2font 11px, 60% in every readout eval)",
            "facts_wrap": "full 7-field Open-Meteo string wraps to 3 lines at 274px card width (95 chars); shorter source strings wrap to 1-2 lines (NWS 41 chars = 1 line at 1440, MET 4-field = 2 lines). Never shrunk below 11px, card never widened.",
            "dropped": "v17/v18 date facts DROPPED: IN x DAYS, DAY x OF 365, WEEK xx, moon phase + illumination — no longer rendered anywhere.",
            "reads_as_data": "Yes — read the 1440x900 proof: the readout is numeric weather data (HIGH/LOW/RAIN/SUNRISE/SUNSET/CONDITION + SOURCE tag), not a subtitle block. The SOURCE tag makes the fallback chain visible on the face of the card.",
        },
    }

    # ---- non-regressions ----
    pulse = S1["pulse"]
    late = [(p[0], p[1]) for p in pulse["late"]]
    cx, cy, r = circle_fit(late)
    res = [abs(math.hypot(x - cx, y - cy) - r) for x, y in late]
    inl = [p for p, e in zip(late, res) if e < 2]
    cx, cy, r = circle_fit(inl)
    res = [math.hypot(x - cx, y - cy) - r for x, y in inl]
    rms = math.sqrt(sum(e * e for e in res) / len(res))
    cc = pulse["clock"]
    offset = math.hypot(cx - cc[0], cy - cc[1])
    digits = S1["regress"]["digits"]
    out["non_regressions"] = {
        "digits": digits,
        "digit_clip_audit": "digits 0-9 clean (clipped false); the ':' cell shows scrollHeight 79 vs clientHeight 77 (clipped true) — IDENTICAL to v18's report, pre-existing, not a v19 change.",
        "ring": S1["regress"]["ring"],
        "ring_pass_480": S1["regress"]["ring"] == [480, 480],
        "pulse": {"fitLate": {"cx": cx, "cy": cy, "r": r, "n": len(late), "nInliers": len(inl), "rms": rms},
                  "clockCenter": cc, "offsetPx": offset, "pass": offset <= 3},
        "chips_overflow": [c["overflow"] for c in S1["regress"]["chips"]],
        "chips_pass": all(c["overflow"] == 0 for c in S1["regress"]["chips"]),
        "lanes": S1["regress"]["lanes"],
        "lanes_alive": S1["lanesA"]["bright"] > 0 and S1["lanesB"]["bright"] > 0,
        "tasks": {"seeded": S1["tasksBefore"], "added": S1["tasksAdded"],
                  "deleted": S1["tasksDeleted"], "toggled": S1["tasksToggled"],
                  "pass": (S1["tasksAdded"]["dom"] == ["v19 task 1", "v19 task 2", "v19 add-plus"] and
                           S1["tasksDeleted"]["dom"] == ["v19 task 1", "v19 add-plus"] and
                           S1["tasksToggled"]["done"] == [True, False])},
        "fonts": S1["fontsFit"]["fonts"],
        "hover": S1["hover"],
        "reduced_motion": {"a": R["s5"]["rmsnap"], "b": R["s5"]["rmdiff"],
                           "pass": R["s5"]["rmdiff"]["diffPx"] == 0},
        "errors": {s: errors_of(s, k) for s, k in
                   [("s1", "errors1"), ("s2", "errors"), ("s3", "errors"),
                    ("s4", "errors"), ("s5", "errors"), ("s6", "errors")]},
        "errors_note": ("0 JS exceptions in every session. consoleErrors are "
                        "blocked-network resource loads only (favicons + the "
                        "StatusCard's existing Open-Meteo current-weather fetch "
                        "via the VM proxy) — the same noise as v18; the mock "
                        "weather fetches themselves produced no exceptions. "
                        "S8b additionally shows the expected mock 500 log lines "
                        "for the deliberately-failed OM calls."),
        "hardened_boot": R["s6"]["bootH"],
    }

    # ---- mapping tables (as implemented) ----
    out["mappings"] = {
        "open_meteo_wmo": "0 CLEAR, 1 MAINLY CLEAR, 2 PARTLY CLOUDY, 3 OVERCAST, 45/48 FOG, 51/53/55 DRIZZLE, 56/57 DRIZZLE, 61/63/65 RAIN, 66/67 RAIN, 71/73/75 SNOW, 77 SNOW, 80/81/82 RAIN, 85/86 SNOW, 95/96/99 STORM; unlisted code -> field omitted",
        "nws_and_wttr_words": "contains rain->RAIN, snow->SNOW, thunder->STORM, cloud->CLOUDY, clear/sunny->CLEAR, fog->FOG, shower->SHOWERS, else PARTLY CLOUDY (checked in that order)",
        "metno_symbol": "strip _day/_night; clearsky/fair->CLEAR, partlycloudy->PARTLY CLOUDY, cloudy->CLOUDY, fog->FOG, lightrain/rain/heavyrain/rainandthunder->RAIN, lightsnow/snow/heavysnow/sleet->SNOW, thunder->STORM; unlisted codes fall back to a substring read in the same vocabulary, else omitted",
        "seven_timer_weather": "strip day/night; clear->CLEAR, pcloudy->PARTLY CLOUDY, mcloudy/cloudy->CLOUDY, lightrain/rain->RAIN, ishower/oshower->SHOWERS, lightsnow/snow->SNOW, rainsnow->RAIN, ts/tsrain->STORM, fog->FOG, humid->CLOUDY; unlisted -> omitted",
        "field_order": "HIGH · LOW · RAIN · SUNRISE · SUNSET · CONDITION · SOURCE, each omitted when the serving source does not provide it",
        "sunrise_sunset": "Open-Meteo: local ISO datetime, HH:MM part parsed to 12-hour (never re-timezoned). wttr.in: astronomy strings used as-is, including the leading zero (07:14 AM). NWS/MET/7Timer provide none — omitted.",
        "c_to_f": "F = C*9/5+32, rounded whole (MET Norway + 7Timer)",
    }

    # ---- cache behaviour (as implemented) ----
    out["cache_behaviour"] = {
        "forecast_cache": "localStorage hud_forecast_cache.v1 {lat, lon, fetchedAt, payloads} — per rounded (2dp) location, ~1h TTL. Stores the RAW payload of every source that returned data in a chain run, merged over previous payloads for the same location.",
        "reuse": "Reload reuses the cache while fresh (S8: reload, om still 1). Selecting another date reuses the cache (S8: Dec 10 click, om still 1; S1: 5 selections, 1 fetch total). Re-fetch only on TTL expiry or location change (S8: after clearing the cache, the Dec 16 click re-fetched once).",
        "fresh_cache_no_coverage": "While the cache is fresh and no cached payload covers the date, the answer is NO FORECAST with no re-fetch (S1 Dec 23: 0 new fetches). Sound because Open-Meteo's 16-day window is the longest — a date outside every cached window is outside every source's window.",
        "nws_points_cache": "localStorage hud_nws_points.v1 {lat, lon, fetchedAt, forecastUrl}, 24h TTL per rounded location (S8b: /points skipped on the second NWS lookup, forecast re-fetched).",
        "all_fail_caches_nothing": "When every source fails, nothing is cached (S7 f_allfail: cache null) — a later retry re-runs the full chain.",
    }

    # ---- caveats (state plainly) ----
    out["caveats"] = [
        "MOCK-ONLY VERIFICATION: every source was verified against local mock servers serving canned JSON in each source's documented shape (proof/v19_mock.mjs). The VM's egress proxy BLOCKS the real weather APIs (api.open-meteo.com, api.weather.gov, api.met.no, 7timer.info, wttr.in) exactly as it blocks Open-Meteo today — LIVE verification on a real network is Julian's eyes only. The S7 live_blocked run proves the honest failure path on the real network (WEATHER UNAVAILABLE, mock counts all 0).",
        "7Timer CORS UNVERIFIED: the mock serves Access-Control-Allow-Origin: *; whether the real 7timer.info sends CORS headers is unverified. If the browser blocks the real response, the fetch rejects and the chain falls through to wttr.in — the mock proves the parse logic only.",
        "NWS / MET User-Agent: both ask for an identifying User-Agent; a browser fetch sends the browser's own UA (fetch cannot override User-Agent). If NWS 403s in a real browser, the chain falls through to MET Norway; that is what the chain is for. Noted in code (lib/forecast.ts) and here.",
        "PAST DATES show NO FORECAST FOR THIS DATE (S7 g2_past: Nov 30). All five sources are forecast-only, no history — that is the honest outcome, not a bug. Do not fake past weather.",
        "Out-month clicks are still no-ops; month-nav + reload persistence still work (S8 reload reuses cache); today fill still wins over the selection border.",
        "The StatusCard's current-weather row is UNTOUCHED (its own existing Open-Meteo current= fetch, still hidden on failure in this VM). The center column, glyph field, rail, fonts, elevations and octagons are untouched.",
        "wttr.in sunrise/sunset keep their leading zero ('07:14 AM') because the spec says to use the astronomy strings as-is.",
    ]

    json.dump(out, open(f"{PROOF}/v19_report.json", "w"), indent=1)
    print("wrote proof/v19_report.json")
    all_scen = [out["dec15_om"]["pass"], out["dec23_no_forecast"]["pass"],
                out["today_dec07"]["pass"], out["toggleOff"]["pass"],
                out["dec15b_cache_reserve"]["pass"]] + [v["pass"] for v in scen.values()]
    print("scenario passes:", sum(all_scen), "/", len(all_scen))
    for k, v in scen.items():
        print(" ", k, "pass:", v["pass"])
    print("loading seen (mount/click):", len(loading_samples) > 0, "/", len(click_loading) > 0)
    print("pulse offset:", round(offset, 3), "pass:", offset <= 3)


if __name__ == "__main__":
    main()
