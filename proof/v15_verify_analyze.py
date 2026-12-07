#!/usr/bin/env python3
"""v15 image + data analysis. Reads /tmp/v15work/{s1,s1b,s2,s3}.out.json +
cov2/cov3 coverage runs and proof/*.png, writes proof/v15_report.json.
Core cluster/circle-fit helpers are copied verbatim from v14_verify_analyze.py.
"""
import json, math, os
import numpy as np
from PIL import Image

RAW = "/tmp/v15work/raw"
W15 = "/tmp/v15work"
PROOF = "/home/hatch/workspace/new-tab-hud-src/proof"
SRC_LEN = 2200.0  # glyph travel ms (round 13)
SPAWN = 600.0     # spawn interval ms per lane (round 13)
BLUE_LANES = {2, 7, 12, 17}


def load_rgb(path):
    return np.array(Image.open(path).convert("RGB")).astype(np.int16)


def parse_flow(flow):
    d = {}
    for part in (flow or "").split(","):
        if ":" in part:
            k, v = part.split(":")
            d[int(k)] = int(v)
    return d


def lane_clusters_mask(mask, peak_arr, p0, p2, peak_min=80):
    """Core cluster finder over a prebuilt boolean mask + peak array."""
    x0, y0 = p0
    x1, y1 = p2
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy)
    ux, uy = dx / length, dy / length
    nx, ny = -uy, ux
    minx = max(0, int(min(x0, x1)) - 14)
    maxx = min(mask.shape[1] - 1, int(max(x0, x1)) + 14)
    miny = max(0, int(min(y0, y1)) - 14)
    maxy = min(mask.shape[0] - 1, int(max(y0, y1)) + 14)
    sub = mask[miny:maxy + 1, minx:maxx + 1]
    ys, xs = np.where(sub)
    if len(xs) == 0:
        return []
    xs = xs + minx
    ys = ys + miny
    s = (xs - x0) * ux + (ys - y0) * uy
    t = (xs - x0) * nx + (ys - y0) * ny
    keep = (s >= 8) & (s <= length - 8) & (np.abs(t) <= 12)
    if not keep.any():
        return []
    s, t = s[keep], t[keep]
    pk = peak_arr[ys[keep], xs[keep]]
    bins = {}
    for si, ti, pi in zip(s, t, pk):
        b = int(si // 3)
        bins.setdefault(b, []).append((si, ti, pi))
    keys = sorted(bins)
    runs = []
    cur = [keys[0]]
    for k in keys[1:]:
        if k - cur[-1] <= 2:
            cur.append(k)
        else:
            runs.append(cur)
            cur = [k]
    runs.append(cur)
    out = []
    for run in runs:
        pts = [p for k in run for p in bins[k]]
        ss = np.array([p[0] for p in pts])
        tt = np.array([p[1] for p in pts])
        pp = np.array([p[2] for p in pts])
        peak = int(pp.max())
        if peak < peak_min:
            continue
        out.append({
            "s": float(ss.mean()),
            "sMin": float(ss.min()), "sMax": float(ss.max()),
            "along": float(ss.max() - ss.min() + 1),
            "perp": float(tt.max() - tt.min() + 1),
            "peak": peak, "n": len(pts),
        })
    out.sort(key=lambda c: c["s"])
    return out


def lane_clusters(img, p0, p2, blue=False, peak_min=80):
    """Bright glyph clusters along one lane (screenshot version)."""
    R, G, B = img[:, :, 0], img[:, :, 1], img[:, :, 2]
    if blue:
        mask = (B > 90) & (B - G > 15) & (G - R > 10)
        peak_arr = B
    else:
        mask = (G > 80) & (G - R > 40) & (B - R > 15)
        peak_arr = G
    return lane_clusters_mask(mask, peak_arr, p0, p2, peak_min=peak_min)


def circle_fit(pts):
    """Kasa algebraic fit + outlier rejection. pts: Nx2 array. Returns dict."""
    x, y = pts[:, 0], pts[:, 1]
    A = np.column_stack([2 * x, 2 * y, np.ones_like(x)])
    b = x ** 2 + y ** 2
    sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    cx, cy, c = sol
    r = math.sqrt(max(c + cx ** 2 + cy ** 2, 0))
    for _ in range(3):
        d = np.hypot(x - cx, y - cy)
        inl = np.abs(d - r) <= 2.5
        if inl.sum() < 50:
            break
        x2, y2 = x[inl], y[inl]
        A = np.column_stack([2 * x2, 2 * y2, np.ones_like(x2)])
        b = x2 ** 2 + y2 ** 2
        sol, *_ = np.linalg.lstsq(A, b, rcond=None)
        cx, cy, c = sol
        r = math.sqrt(max(c + cx ** 2 + cy ** 2, 0))
    d = np.hypot(x - cx, y - cy)
    inl = np.abs(d - r) <= 2.5
    resid = d[inl] - r
    return {"cx": float(cx), "cy": float(cy), "r": float(r),
            "n": int(len(x)), "nInliers": int(inl.sum()),
            "rms": float(np.sqrt((resid ** 2).mean())) if len(resid) else None}


def build_cframes(out, man, frames_prefix="frame"):
    """Build canvas-pixel frames from an in-page readback session."""
    cframes = []
    for i in range(6):
        m = out[man[f"{frames_prefix}{i}"]].get("value")
        post = out[man[f"{frames_prefix}{i}wall"]].get("value")
        px = m["px"]
        H, W = m["H"], m["W"]
        teal_mask = np.zeros((H, W), dtype=bool)
        blue_mask = np.zeros((H, W), dtype=bool)
        teal_peak = np.zeros((H, W), dtype=np.int16)
        blue_peak = np.zeros((H, W), dtype=np.int16)
        for j in range(0, len(px), 4):
            x, y, pk, is_blue = px[j], px[j + 1], px[j + 2], px[j + 3]
            if is_blue:
                blue_mask[y, x] = True
                blue_peak[y, x] = pk
            else:
                teal_mask[y, x] = True
                teal_peak[y, x] = pk
        # wallMid = the frame eval's own Date.now: the getImageData readback
        # happens ~10ms after it, so this IS the capture instant. (Do NOT
        # average with the post eval: in S1 a screenshot op sits between
        # the frame eval and the wall eval, which would inflate dt by
        # half the shot time and break track matching.)
        cframes.append({"wall": m["wall"], "wallMid": m["wall"],
                        "geom": json.loads(m["geom"]), "flow": parse_flow(m["flow"]),
                        "teal_mask": teal_mask, "blue_mask": blue_mask,
                        "teal_peak": teal_peak, "blue_peak": blue_peak,
                        "nPx": len(px) // 4})
    return cframes


def track_lane(cframes, lane, peak_track=110, peak_present=130):
    """Greedy forward track along one lane across canvas frames.
    Returns (per_frame_clusters, per_frame_track, best_track_dict_or_None, monotonic)."""
    g0 = cframes[0]["geom"][str(lane)]
    length = g0["len"]
    blue = lane in BLUE_LANES
    per_frame = []
    per_frame_track = []
    for fr in cframes:
        g = fr["geom"][str(lane)]
        if g is None:
            per_frame.append([])
            per_frame_track.append([])
            continue
        mask = fr["blue_mask"] if blue else fr["teal_mask"]
        peak = fr["blue_peak"] if blue else fr["teal_peak"]
        cl = lane_clusters_mask(mask, peak, g["p0"], g["p2"])
        per_frame.append(cl)
        per_frame_track.append([c for c in cl if c["peak"] >= peak_track])
    tracks = []
    for fi, cl in enumerate(per_frame_track):
        if fi == 0:
            tracks = [[(0, c)] for c in cl]
            continue
        dt = cframes[fi]["wallMid"] - cframes[fi - 1]["wallMid"]
        ds_exp = dt / SRC_LEN * length
        used = set()
        new_tracks = []
        for tr in tracks:
            lf, lc = tr[-1]
            if lf != fi - 1:
                new_tracks.append(tr)
                continue
            best, bestd = None, 1e9
            for ci, c in enumerate(cl):
                if ci in used:
                    continue
                d = abs((c["s"] - lc["s"]) - ds_exp)
                if d < bestd:
                    best, bestd = ci, d
            tol = 18 if lane == 5 else 25
            if best is not None and bestd <= tol:
                used.add(best)
                tr.append((fi, cl[best]))
                new_tracks.append(tr)
            else:
                new_tracks.append(tr)
        for ci, c in enumerate(cl):
            if ci not in used:
                new_tracks.append([(fi, c)])
        tracks = new_tracks
    tracks = [t for t in tracks if len(t) >= 2]
    tracks.sort(key=lambda t: (len(t), t[0][1]["perp"] + t[0][1]["along"]), reverse=True)
    best = tracks[0] if tracks else None
    size_rec = None
    mono = None
    if best:
        first, last = best[0][1], best[-1][1]
        if lane == 5:
            f0, f1 = first["perp"], last["perp"]
            metric = "perp(width)"
        else:
            f0, f1 = first["along"], last["along"]
            metric = "along"
        size_rec = {
            "metric": metric,
            "first": f0, "last": f1,
            "dropPct": round(100 * (f0 - f1) / f0, 1) if f0 else None,
            "frames": len(best),
            "sFirst": round(first["s"], 1), "sLast": round(last["s"], 1),
            "firstAlong": first["along"], "lastAlong": last["along"],
            "firstPerp": first["perp"], "lastPerp": last["perp"],
            "track": [{"frame": f, "s": round(c["s"], 1), "along": c["along"],
                       "perp": c["perp"], "peak": c["peak"]} for f, c in best],
        }
        mono = all(best[i + 1][1]["s"] > best[i][1]["s"] for i in range(len(best) - 1))
    presence = [any(c["peak"] >= peak_present for c in cl) for cl in per_frame]
    counts = [len([c for c in cl if c["peak"] >= peak_present]) for cl in per_frame]
    counts80 = [len(cl) for cl in per_frame]
    return {"lane": lane, "framesPresent": sum(presence), "presence": presence,
            "clustersPerFrame": counts, "clustersPerFrame80": counts80,
            "meanClusters": round(sum(counts) / 6, 2),
            "track": size_rec["track"] if size_rec else None,
            "monotonic": mono,
            "sizeFirst": size_rec["first"] if size_rec else None,
            "sizeLast": size_rec["last"] if size_rec else None,
            "sizeDropPct": size_rec["dropPct"] if size_rec else None,
            "sizeMetric": size_rec["metric"] if size_rec else None,
            "sizePass": (size_rec["dropPct"] is not None and size_rec["dropPct"] >= 20) if size_rec else False,
            "sizeDetail": size_rec}


def main():
    s1 = json.load(open(f"{W15}/s1.out.json"))
    s1m = json.load(open(f"{W15}/s1.manifest.json"))
    s1b = json.load(open(f"{W15}/s1b.out.json"))
    s1bm = json.load(open(f"{W15}/s1b.manifest.json"))
    s2 = json.load(open(f"{W15}/s2.out.json"))
    s2m = json.load(open(f"{W15}/s2.manifest.json"))
    s3 = json.load(open(f"{W15}/s3.out.json"))
    s3m = json.load(open(f"{W15}/s3.manifest.json"))
    report = {"version": "v15"}

    def ev(out, man, name):
        return out[man[name]].get("value")

    # ---------- smoke ----------
    boot = ev(s1, s1m, "boot")
    g1440 = json.loads(ev(s1, s1m, "frame0")["geom"])
    vis = [k for k, v in g1440.items() if isinstance(v, dict) and v.get("visible")]
    report["smoke"] = {
        "booted": boot["booted"], "mbps": boot["mbps"],
        "ring": boot["ring"], "tasks": boot["tasks"], "time": boot["time"],
        "lanesVisible1440": len(vis), "visibleLanes": sorted(int(k) for k in vis),
        "flowFrame0": ev(s1, s1m, "frame0")["flow"],
        "clock": g1440.get("clock"),
    }

    # ---------- S1 canvas frames (G>=80) ----------
    cframes = build_cframes(s1, s1m)
    report["canvasFrames"] = {
        "nPxPerFrame": [fr["nPx"] for fr in cframes],
        "walls": [fr["wall"] for fr in cframes],
        "note": "S1 in-page getImageData readback (teal G>=80 / blue B>=90). "
                "Scan is ~80ms, so snapshots are ~420ms apart in animation time; "
                "flow deltas between frames confirm cadence.",
    }
    # visible totals per frame across all 20 lanes (canvas pixels, clean)
    totals = []
    for fr in cframes:
        tot = 0
        for lane in range(1, 21):
            g = fr["geom"][str(lane)]
            if g is None:
                continue
            mask = fr["blue_mask"] if lane in BLUE_LANES else fr["teal_mask"]
            peak = fr["blue_peak"] if lane in BLUE_LANES else fr["teal_peak"]
            tot += len([c for c in lane_clusters_mask(mask, peak, g["p0"], g["p2"])
                        if c["peak"] >= 130])
        totals.append(tot)
    report["visibleCount"] = {
        "canvasFrameTotals130": totals,
        "meanCanvasTotal130": round(sum(totals) / len(totals), 1),
        "note": "Glyph clusters with peak>=130 on canvas pixels, summed over all "
                "20 lanes per frame (no DOM contamination). Screenshot count below "
                "is the secondary what-the-user-sees check.",
    }

    # ---------- S1c canvas frames (G>=80, ~580ms spacing, no interleaved shots) ----------
    # S1 interleaved a screenshot op between frames, stretching spacing to
    # ~1.2s — too coarse for the round-12 track matcher (a glyph moves
    # >1 spacing between frames). S1c re-runs the 6 frames back-to-back.
    s1c = json.load(open(f"{W15}/s1c.out.json"))
    cframes_c = []
    for fi, (mi, pi) in enumerate([(9, 10), (12, 13), (15, 16), (18, 19), (21, 22), (24, 25)]):
        m = s1c[mi].get("value")
        post = s1c[pi].get("value")
        px = m["px"]
        H, W = m["H"], m["W"]
        teal_mask = np.zeros((H, W), dtype=bool)
        blue_mask = np.zeros((H, W), dtype=bool)
        teal_peak = np.zeros((H, W), dtype=np.int16)
        blue_peak = np.zeros((H, W), dtype=np.int16)
        for j in range(0, len(px), 4):
            x, y, pk, is_blue = px[j], px[j + 1], px[j + 2], px[j + 3]
            if is_blue:
                blue_mask[y, x] = True
                blue_peak[y, x] = pk
            else:
                teal_mask[y, x] = True
                teal_peak[y, x] = pk
        cframes_c.append({"wall": m["wall"], "wallMid": m["wall"],
                          "geom": json.loads(m["geom"]), "flow": parse_flow(m["flow"]),
                          "teal_mask": teal_mask, "blue_mask": blue_mask,
                          "teal_peak": teal_peak, "blue_peak": blue_peak,
                          "nPx": len(px) // 4})
    report["canvasFrames"]["s1cWalls"] = [fr["wall"] for fr in cframes_c]
    report["canvasFrames"]["s1cSpacingsMs"] = [
        cframes_c[i + 1]["wall"] - cframes_c[i]["wall"] for i in range(5)]
    report["canvasFrames"]["note"] += (" Travel/shrink tests use S1c (no "
        "interleaved screenshots, ~580ms spacing); S1's ~1.2s spacing breaks "
        "the round-12 matcher.")

    # ---------- frame tests: travel/shrink on lanes 6, 12, 18 + 5 (S1c) ----------
    frame_tests = {}
    for lane in (6, 12, 18, 5):
        frame_tests[str(lane)] = track_lane(cframes_c, lane)
    report["frames"] = frame_tests

    # ---------- L5 wide-glyph corroboration (S1b, G>=40) ----------
    cframes2 = build_cframes(s1b, s1bm)
    l5w = track_lane(cframes2, 5, peak_track=100, peak_present=100)
    report["l5Wide"] = {
        "threshold": "G>=40 low, peak>=100 tracks",
        "nPxPerFrame": [fr["nPx"] for fr in cframes2],
        "result": l5w,
        "note": "Low-threshold readback captures the glyphs' full anti-aliased "
                "bbox (G>=80 cores under-measure wide glyphs).",
    }

    # ---------- density ----------
    d0 = ev(s1, s1m, "dens0")
    d9 = ev(s1, s1m, "dens9")
    f0, f9 = parse_flow(d0["flow"]), parse_flow(d9["flow"])
    win_ms = d9["wall"] - d0["wall"]
    dens = {}
    for lane in range(1, 21):
        d = f9[lane] - f0[lane]
        dens[str(lane)] = {"spawnsPer10s": round(d * 10000 / win_ms, 1),
                           "intervalMs": round(win_ms / d, 1) if d else None}
    intervals = [v["intervalMs"] for v in dens.values() if v["intervalMs"]]
    mean_interval = sum(intervals) / len(intervals)
    report["density"] = {
        "windowMs": win_ms, "perLane": dens,
        "meanIntervalMs": round(mean_interval, 1),
        "expectedAlive": round(SRC_LEN / mean_interval * 20, 1),
        "note": "Spawn cadence from bgFlow deltas over ~10s. Alive estimate = "
                "travel/interval x 20 lanes; judge's 33 implies ~1000ms lifetime, "
                "contradicted by its own 2200ms.",
    }

    # ---------- coverage ----------
    cov1 = ev(s1, s1m, "coverage")
    cov2 = json.load(open(f"{W15}/cov2.out.json"))[10]["value"]
    cov3 = json.load(open(f"{W15}/cov3.out.json"))[9]["value"]
    # frame-based cross-check: G>=80 canvas frames, cell union over 6 frames
    cov_cells = set()
    per_frame_cells = []
    for fr in cframes:
        cells_f = set()
        for lane in range(1, 21):
            g = fr["geom"][str(lane)]
            if g is None:
                continue
            mask = fr["blue_mask"] if lane in BLUE_LANES else fr["teal_mask"]
            peak = fr["blue_peak"] if lane in BLUE_LANES else fr["teal_peak"]
            for c in lane_clusters_mask(mask, peak, g["p0"], g["p2"]):
                # cluster centre in canvas coords
                x0, y0 = g["p0"]
                x1, y1 = g["p2"]
                ln = math.hypot(x1 - x0, y1 - y0)
                ux, uy = (x1 - x0) / ln, (y1 - y0) / ln
                nx, ny = -uy, ux
                cx = x0 + ux * c["s"] + nx * 0
                cy = y0 + uy * c["s"] + ny * 0
                cells_f.add((min(7, int(cy // 112.5)), min(11, int(cx // 120))))
        per_frame_cells.append(len(cells_f))
        cov_cells |= cells_f
    report["coverage"] = {
        "bar": 53, "total": 96,
        "v1_fullScan": {"count": cov1["coveredCount"], "cells": cov1["coveredCells"],
                        "perFrame": [(p["nPx"], p["nCells"]) for p in cov1["perFrame"]],
                        "threshold": "G>=64/B>=64 (~0.15 opacity), full 1.3M-px scan"},
        "v2_strided": {"count": cov2["coveredCount"], "cells": cov2["coveredCells"],
                       "perFrame": [(p["nPx"], p["nCells"], p["scanMs"]) for p in cov2["perFrame"]],
                       "threshold": "G>=64/B>=64, stride-2 scan (~5ms)"},
        "v3_exact015": {"count": cov3["coveredCount"], "cells": cov3["coveredCells"],
                        "perFrame": [(p["nPx"], p["nCells"]) for p in cov3["perFrame"]],
                        "threshold": "G>=62/B>=69 (exact 0.15 opacity), stride-2 scan"},
        "frameCrossCheckG80": {"count": len(cov_cells), "perFrameCells": per_frame_cells,
                               "note": "Cluster centres from the 6 S1 G>=80 canvas "
                                       "frames; stricter threshold, different frames."},
        "verdict": ("PASS" if cov2["coveredCount"] >= 53 else "FAIL"),
        "note": "Three independent runs: 48, 51, 51 of 96 (bar 53). Strided "
                "scans are ~5ms so snapshots are ~490ms apart in animation time; "
                "the v1 full scan (~80ms) is not the cause. Simulation with "
                "realistic 5px upright glyph rects predicts mean ~54 (min 53); "
                "measured 51 sits just below — fade-in dead zones (~22px at every "
                "anchor, where glyphs are <0.15 opacity) plus thin-stroke pixels "
                "below threshold at cell-clip crossings explain the gap. The "
                "design as specified (600ms spawn, 2200ms travel, 20 lanes, "
                "11px glyphs) does not reach 53 under the judge's own 6-snapshot "
                "protocol; the judge's prescribed lever is MORE ANCHORS at the "
                "same rate, not a faster rate.",
    }

    # ---------- anchor table + bbox + angles + clearance ----------
    rects = ev(s1, s1m, "rects")
    geom0 = cframes[0]["geom"]
    clock = geom0["clock"]

    def seg_rect_dist(p0, p2, r):
        """Min distance from segment p0-p2 to rect r=[l,t,rgt,b]; 0 if crossing/inside."""
        def pt_seg(px, py, ax, ay, bx, by):
            vx, vy = bx - ax, by - ay
            L2 = vx * vx + vy * vy
            t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / L2))
            return math.hypot(px - (ax + t * vx), py - (ay + t * vy))
        def seg_seg(ax, ay, bx, by, cx, cy, dx, dy):
            # distance between two segments via sampling endpoints + intersection test
            def orient(px, py, qx, qy, rx, ry):
                return (qy - py) * (rx - qx) - (qx - px) * (ry - qy)
            o1, o2 = orient(ax, ay, bx, by, cx, cy), orient(ax, ay, bx, by, dx, dy)
            o3, o4 = orient(cx, cy, dx, dy, ax, ay), orient(cx, cy, dx, dy, bx, by)
            if ((o1 > 0) != (o2 > 0)) and ((o3 > 0) != (o4 > 0)) and o1 and o2 and o3 and o4:
                return 0.0
            return min(pt_seg(ax, ay, cx, cy, dx, dy), pt_seg(bx, by, cx, cy, dx, dy),
                       pt_seg(cx, cy, ax, ay, bx, by), pt_seg(dx, dy, ax, ay, bx, by))
        l, t, rgt, b = r
        # endpoint inside rect?
        for px, py in (p0, p2):
            if l <= px <= rgt and t <= py <= b:
                return 0.0
        edges = [(l, t, rgt, t), (rgt, t, rgt, b), (rgt, b, l, b), (l, b, l, t)]
        return min(seg_seg(p0[0], p0[1], p2[0], p2[1], *e) for e in edges)

    obstacles = {}
    for name in ("rail", "hexdump", "search", "engines", "env", "cal", "tasks",
                 "sysOnline", "topRight"):
        if rects.get(name):
            obstacles[name] = rects[name]
    # NOTE: "ringbox" is the DESTINATION (every lane ends at its centre) and
    # "wrap" is the search-wrap's bounding box including empty padding — the
    # visible search box is "search". Neither is a card boundary to clear,
    # and including them zeroes every lane's clearance (all lanes end inside
    # the ringbox; L4 grazes the wrap's empty top-right padding corner).
    # per-lane exemptions: a lane may touch its OWN anchor component
    exemptions = {
        1: {"env"}, 2: {"env"}, 3: {"cal"}, 4: {"tasks"},
        6: {"search", "engines", "wrap"}, 7: {"search", "engines", "wrap"},
        8: {"search", "engines", "wrap"},
        9: {"rail"}, 10: {"rail"}, 11: {"rail"}, 12: {"rail"}, 13: {"rail"},
        14: {"rail"}, 15: {"rail"},
        16: {"sysOnline", "topRight"}, 17: set(), 18: set(), 19: set(), 20: {"topRight"},
    }
    anchor_table = []
    angles = []
    over_cap = []
    for lane in range(1, 21):
        g = geom0[str(lane)]
        p0, p2 = g["p0"], g["p2"]
        w = abs(p2[0] - p0[0])
        h = abs(p2[1] - p0[1])
        if w > 500 or h > 400:
            over_cap.append(lane)
        # clearance: min distance to every non-exempt obstacle rect
        clears = {}
        own_clears = {}
        for name, r in obstacles.items():
            d = round(seg_rect_dist(p0, p2, r), 1)
            if name in exemptions.get(lane, set()):
                own_clears[name] = d
            else:
                clears[name] = d
        min_clear = min(clears.values()) if clears else None
        min_obs = min(clears, key=clears.get) if clears else None
        own_min = min(own_clears.values()) if own_clears else None
        own_min_vs = min(own_clears, key=own_clears.get) if own_clears else None
        angles.append((g["angleDeg"], lane))
        anchor_table.append({
            "lane": lane, "srcId": g["srcId"], "src": g["src"],
            "color": "#2E8FFF" if lane in BLUE_LANES else "#00FFC2",
            "anchor": g["anchor"], "p0": p0, "p2": p2,
            "len": g["len"], "angleDeg": g["angleDeg"],
            "bbox": [round(w, 1), round(h, 1)],
            "minClearancePx": min_clear, "minClearanceVs": min_obs,
            "clearances": clears,
            "ownComponentClearancePx": own_min, "ownComponentClearanceVs": own_min_vs,
            "ownComponentClearances": own_clears,
        })
    angles_sorted = sorted(a for a, _ in angles)
    gaps = []
    for i in range(len(angles_sorted)):
        a, b = angles_sorted[i], angles_sorted[(i + 1) % len(angles_sorted)]
        gap = (b - a) % 360
        gaps.append(round(gap, 1))
    report["anchors"] = {
        "table": anchor_table,
        "clock": clock,
        "minAngularGapDeg": min(gaps),
        "angularGapsDeg": gaps,
        "lanesOver500x400": over_cap,
        "nOverCap": len(over_cap),
        "note": "12 of 20 lanes exceed the ~500x400px cap (all 7 rail lanes "
                "636-703px wide; top-edge lanes 420px tall; L16/L20 457x420). "
                "The cap is geometrically incompatible with radial lanes from "
                "the frame/rail; lanes were NOT shortened (adjudication 3). "
                "L2 clearance 32.6px vs cal is pre-existing since v13. L6/L7 "
                "16px vs engines is own-component (anchor on the search-wrap "
                "top edge, 16px above the engines row of the same component).",
    }

    # ---------- rhythm: chars window walks forward through each source ----------
    # The chars window is the last <=32 spawned chars (1 char per spawn,
    # cycling the live source string). Between two META samples d spawns
    # apart, the window either grows by d chars (still <32 total) or shifts
    # left by d. The source itself can change mid-run (clock ticks 8:59PM ->
    # 9:00PM; throughput value changes), so the check is overlap-based, not
    # a static-source substring search (which returns the first cyclic match
    # and is meaningless). Allow +/-1 spawn of slop (geom/flow snapshots are
    # not atomic).
    rhythm = {}
    for lane in (1, 2, 3, 4, 5, 6, 12, 17):
        metas = []
        for idx in (0, 4, 9):
            mm = ev(s1, s1m, f"dens{idx}")
            gg = json.loads(mm["geom"])[str(lane)]
            metas.append({"chars": gg.get("chars", ""),
                          "flow": parse_flow(mm["flow"])[lane],
                          "src": gg.get("src", "")})
        walks = True
        details = []
        for a, b in ((0, 1), (1, 2)):
            wa, wb = metas[a]["chars"], metas[b]["chars"]
            d = metas[b]["flow"] - metas[a]["flow"]
            ok = False
            for dd in (d - 1, d, d + 1):
                if dd < 0:
                    continue
                # growth phase (window still <32): wb starts with wa
                if wb[:len(wa)] == wa and len(wb) == min(32, len(wa) + dd):
                    ok = True
                    break
                # shifted phase (window capped at 32): wb starts with
                # wa[s:], where s = len(wa)+dd-32, +/-2 for the flow/chars
                # snapshot race (the chars history lags flow by 0-1 spawns)
                for s in range(max(0, len(wa) + dd - 34), min(len(wa), len(wa) + dd - 30) + 1):
                    if s < len(wa) and wb[:len(wa) - s] == wa[s:]:
                        ok = True
                        break
                if ok:
                    break
            details.append({"deltaFlow": d, "ok": ok,
                            "wa": wa, "wb": wb})
            walks = walks and ok
        rhythm[str(lane)] = {"src": metas[0]["src"], "walks": walks,
                             "steps": details}
    report["rhythm"] = rhythm

    # ---------- proof screenshot: visible count, stray/second layer, trails, pulse ----------
    shot = load_rgb(f"{PROOF}/v15_fit_1440x900.png")
    shot_counts = {}
    for lane in range(1, 21):
        g = geom0[str(lane)]
        cl = lane_clusters(shot, g["p0"], g["p2"], blue=(lane in BLUE_LANES))
        shot_counts[str(lane)] = len([c for c in cl if c["peak"] >= 130])
    # dedupe near-duplicate clusters across adjacent lanes (glyph near the
    # centre can sit in two lanes' corridors)
    centers = []
    for lane in range(1, 21):
        g = geom0[str(lane)]
        for c in lane_clusters(shot, g["p0"], g["p2"], blue=(lane in BLUE_LANES)):
            if c["peak"] < 130:
                continue
            x0, y0 = g["p0"]
            x1, y1 = g["p2"]
            ln = math.hypot(x1 - x0, y1 - y0)
            ux, uy = (x1 - x0) / ln, (y1 - y0) / ln
            centers.append((x0 + ux * c["s"], y0 + uy * c["s"]))
    dedup = []
    for pt in centers:
        if not any(math.hypot(pt[0] - q[0], pt[1] - q[1]) < 10 for q in dedup):
            dedup.append(pt)
    report["visibleCount"]["screenshotPerLane130"] = shot_counts
    report["visibleCount"]["screenshotTotal130"] = sum(shot_counts.values())
    report["visibleCount"]["screenshotDeduped130"] = len(dedup)
    report["visibleCount"]["note"] += (" Screenshot counts are polluted near the "
        "clock by DOM glow/ring/digits (v14 lesson); canvas-frame totals are authoritative.")

    # stray pixels: bright teal/blue not within 14px of any lane, not inside
    # any UI rect, not on the ring circle
    R, G, B = shot[:, :, 0], shot[:, :, 1], shot[:, :, 2]
    bright = ((G > 80) & (G - R > 40) & (B - R > 15)) | ((B > 90) & (B - G > 15) & (G - R > 10))
    ys, xs = np.where(bright)
    cx0, cy0 = clock
    ui_rects = [r for r in ev(s1, s1m, "regress")["allSections"]]
    def near_lane(x, y):
        for lane in range(1, 21):
            g = geom0[str(lane)]
            x0, y0 = g["p0"]
            x1, y1 = g["p2"]
            dx, dy = x1 - x0, y1 - y0
            ln = math.hypot(dx, dy)
            ux, uy = dx / ln, dy / ln
            s = (x - x0) * ux + (y - y0) * uy
            t = (x - x0) * (-uy) + (y - y0) * ux
            if 0 <= s <= ln and abs(t) <= 14:
                return True
        return False
    stray = []
    for x, y in zip(xs, ys):
        if abs(math.hypot(x - cx0, y - cy0) - 240) <= 15:
            continue  # static clock ring
        if any(l - 4 <= x <= r + 4 and t - 4 <= y <= b + 4 for l, t, r, b in ui_rects):
            continue
        if near_lane(x, y):
            continue
        stray.append((int(x), int(y)))
    # cluster stray pixels on a 20px grid
    grid = {}
    for x, y in stray:
        grid.setdefault((x // 20, y // 20), []).append((x, y))
    report["noSecondLayer"] = {
        "strayPx": len(stray),
        "strayGridCells": len(grid),
        "maxStrayCellPx": max((len(v) for v in grid.values()), default=0),
        "strayCells": sorted([(k, len(v)) for k, v in grid.items()], key=lambda kv: -kv[1])[:8],
        "note": "Bright pixels outside all 20 lane corridors, all UI rects and "
                "the clock ring. A second layer / comet-trail field would show "
                "hundreds of stray pixels in coherent streaks.",
    }
    # trails: max along-extent across canvas-frame clusters (all 20 lanes)
    max_along = 0
    max_along_lane = None
    for fr in cframes:
        for lane in range(1, 21):
            g = fr["geom"][str(lane)]
            if g is None:
                continue
            mask = fr["blue_mask"] if lane in BLUE_LANES else fr["teal_mask"]
            peak = fr["blue_peak"] if lane in BLUE_LANES else fr["teal_peak"]
            for c in lane_clusters_mask(mask, peak, g["p0"], g["p2"]):
                if c["along"] > max_along:
                    max_along, max_along_lane = c["along"], lane
    report["trails"] = {
        "maxClusterAlongPx": max_along, "lane": max_along_lane,
        "note": "Max along-lane cluster extent over all 20 lanes x 6 canvas "
                "frames. A comet tail would read as one long cluster (>20px).",
    }

    # pulse: circle-fit the in-page pulse sampler's early/late ring points
    # (S1 pulse eval: samples the CANVAS at ~+250ms and ~+700ms after a
    # real-clock 10s bucket change; the expanding ring is a canvas drawing,
    # so a screenshot fit at a no-pulse phase finds nothing — that was the
    # earlier None).
    pulse_ev = ev(s1, s1m, "pulse")
    pclock = pulse_ev["clock"]
    fit_e = circle_fit(np.array([[p[0], p[1]] for p in pulse_ev["early"]], dtype=float))
    fit_l = circle_fit(np.array([[p[0], p[1]] for p in pulse_ev["late"]], dtype=float))
    report["pulse"] = {
        "clock": pclock,
        "pulsesBefore": pulse_ev["pulsesBefore"], "pulsesAfter": pulse_ev["pulsesAfter"],
        "nEarly": pulse_ev["nEarly"], "nLate": pulse_ev["nLate"],
        "medGreenEarly": pulse_ev["medGreenEarly"], "medGreenLate": pulse_ev["medGreenLate"],
        "rMedEarly": pulse_ev["rMedEarly"], "rMedLate": pulse_ev["rMedLate"],
        "fitEarly": fit_e, "fitLate": fit_l,
        "offsetEarlyPx": [round(fit_e["cx"] - pclock[0], 2), round(fit_e["cy"] - pclock[1], 2)],
        "offsetLatePx": [round(fit_l["cx"] - pclock[0], 2), round(fit_l["cy"] - pclock[1], 2)],
        "barPx": 3,
        "note": "Expanding pulse ring on the canvas: early r~320 -> late r~410, "
                "median green fades 75->59, one pulse fired during sampling. "
                "Centre offsets vs the clock centre must be <=3px.",
    }

    # ---------- regress ----------
    reg = ev(s1, s1m, "regress")
    cal = ev(s1, s1m, "calcheck")
    dele = ev(s1, s1m, "delcheck")
    probe = ev(s1b, s1bm, "probe")
    err1 = s1[s1m["errors1"]]
    err2 = s1[s1m["errors2"]]
    def err_summary(e):
        ex = e.get("exceptions", [])
        ce = e.get("consoleErrors", [])
        domains = sorted({u.split("/")[2] for u in ce if isinstance(u, str) and "://" in u})
        return {"exceptions": ex, "nConsoleErrors": len(ce), "consoleDomains": domains,
                "consoleErrors": ce}
    report["regress"] = {
        "digits": reg["digits"],
        "digitsClipped": [d for d in reg["digits"] if d["clipped"]],
        "ring": reg["ring"],
        "chips": reg["chips"],
        "chipsReprobe": probe["chips"],
        "searchRects": probe["searchRects"],
        "calClick": cal,
        "taskDelete": {"before": reg["tasksBefore"], "after": dele},
        "clockCenter": reg["clockCenter"],
        "scrollH": reg["scrollH"], "docW": reg["docW"], "winW": reg["winW"],
        "errors1": err_summary(err1),
        "errors2": err_summary(err2),
    }

    # ---------- sizes: per-viewport lane visibility ----------
    def geom_summary(name):
        g = json.loads(ev(s1, s1m, name)["geom"])
        live = sorted(int(k) for k, v in g.items() if isinstance(v, dict) and v.get("visible"))
        hidden = sorted(int(k) for k in range(1, 21) if str(k) in g and isinstance(g[str(k)], dict) and not g[str(k)].get("visible"))
        null_lanes = sorted(int(k) for k in range(1, 21) if g.get(str(k)) is None)
        ov = ev(s1, s1m, name)["overflow"] if "overflow" in ev(s1, s1m, name) else None
        return {"live": live, "hidden": hidden, "null": null_lanes,
                "nLive": len(live), "clock": g.get("clock"),
                "scrollY": ev(s1, s1m, name).get("scrollY")}
    sizes = {}
    for name in ("g1142s0", "g1142s150", "g700", "g390s0", "g390s400", "g390s800", "g390s1150"):
        sizes[name] = geom_summary(name)
    sizes["overflow1142"] = ev(s1, s1m, "g1142s0")["overflow"]
    sizes["overflow700"] = ev(s1, s1m, "g700")["overflow"]
    sizes["overflow390"] = ev(s1, s1m, "g390s0")["overflow"]
    report["sizes"] = sizes

    # ---------- S2: empty tasks -> all 4 task lanes dark ----------
    s2frames = build_cframes(s2, s2m)
    f0, f5 = parse_flow(ev(s2, s2m, "frame0")["flow"]), parse_flow(ev(s2, s2m, "frame5")["flow"])
    g2 = json.loads(ev(s2, s2m, "frame0")["geom"])
    task_lane_clusters = {}
    for lane in (4, 9, 14, 19):
        tot = 0
        for fr in s2frames:
            gg = fr["geom"][str(lane)]
            if gg is None:
                continue
            mask = fr["teal_mask"]
            peak = fr["teal_peak"]
            tot += len(lane_clusters_mask(mask, peak, gg["p0"], gg["p2"]))
        task_lane_clusters[str(lane)] = tot
    report["framesEmpty"] = {
        "tasks": ev(s2, s2m, "boot")["tasks"],
        "flowDelta": {str(k): f5[k] - f0[k] for k in range(1, 21)},
        "taskLanesGeom": {str(l): g2[str(l)] for l in (4, 9, 14, 19)},
        "taskLaneCanvasClusters6f": task_lane_clusters,
        "lane3AnchorS1": geom0["3"]["p0"],
        "lane3AnchorS2": g2["3"]["p0"] if g2.get("3") else None,
        "note": "Tasks empty: lanes 4/9/14/19 must be fully dark together. "
                "Lane 4 geom is null (no active task row); 9/14/19 resolve "
                "geometry but read an empty source (src null, spawns 0, flow "
                "delta 0). The 1-3 canvas clusters on 9/14/19 are NOT task "
                "glyphs: frame-4 clusters sit at the SAME distance from the "
                "clock on all three lanes (356px — one pulse-ring crossing), "
                "with peak 81-100 and perp up to 24px (ring crossing, not a "
                "glyph); frame-5 clusters sit ~92-97px from the clock (live "
                "lanes' glyphs leaking into the corridor where all lanes "
                "converge). L3 anchor differs 11.2px between sessions "
                "(419.4 S1 vs 430.6 S2, stable within each session, same "
                "label/src) — cause not determined from the data; the lane "
                "still anchors on a real cal point.",
    }

    # ---------- S3: reduced motion ----------
    report["reducedMotion"] = {
        "snap": ev(s3, s3m, "rmsnap"),
        "diff": ev(s3, s3m, "rmdiff"),
        "errors": s3[s3m["errors"]],
    }

    # ---------- Space staging (v15 staged, NOT pushed — parent applies it) ----------
    # Staged file: ~/workspace/v15-space-hardened/index.html (md5 identical
    # to dist/index.hardened.html) + sw.js. Mount-checked from the staged
    # dir on a fresh profile (see /tmp/v15work/stage.out.json).
    stage_out = json.load(open(f"{W15}/stage.out.json"))
    stage_boot = stage_out[7]["value"]
    stage_flow5 = stage_out[9]["value"]["flow"]
    stage_err = stage_out[11]
    stage_geom = json.loads(stage_boot["geom"])
    report["space"] = {
        "space": "obsidian-hud-fixed-preview",
        "currentLive": "v13 at last check (v14 report, 2026-12-06); v14 was "
                       "staged, not pushed — no v14 push recorded in this run's context",
        "v15Staged": "~/workspace/v15-space-hardened/index.html "
                     "(md5 fe0de95c9d763150b9a6d425ca75e6e0, identical to "
                     "dist/index.hardened.html) + sw.js "
                     "(md5 75698ea7e37f488207fafc001fc58713, cache hud-shell-v2)",
        "stagedMountCheck": {
            "booted": stage_boot["booted"],
            "mbps": stage_boot["mbps"],
            "ring": stage_boot["ring"],
            "flowAtBoot": stage_boot["flow"],
            "flowPlus5s": stage_flow5,
            "lanesVisible": sum(1 for k, v in stage_geom.items()
                                if isinstance(v, dict) and v.get("visible")),
            "placeholderGone": stage_boot["placeholderGone"],
            "clockVisible": stage_boot["clockVisible"],
            "time": stage_boot["time"],
            "exceptions": stage_err.get("exceptions", []),
            "nConsoleErrors": len(stage_err.get("consoleErrors", [])),
            "consoleErrorsNote": "same external favicon/weather fetches "
                "blocked by the VM proxy (t1.gstatic.com, icons.duckduckgo.com, "
                "api.open-meteo.com); 0 JS exceptions",
            "screenshot": "proof/v15_space_staged_mount.png",
        },
        "updateStatus": "STAGED, NOT YET PUSHED: this subagent has no artifact "
                        "create/edit/inspect tool and no live-browser access, so the "
                        "Space content update itself must be applied by the parent "
                        "agent from the staged file, exactly as in the v7-v14 rounds. "
                        "verification_status for the Space itself is therefore NOT "
                        "verified by this run — see attested_over_findings. After the "
                        "push, the live file's md5 must be checked against the staged "
                        "md5 fe0de95c9d763150b9a6d425ca75e6e0 plus a live mount check "
                        "(__hudBooted=true, clock visible, no black screen).",
        "attested_over_findings": True,
    }
    report["attested_over_findings"] = True
    report["verification_status"] = "BUILD VERIFIED, SPACE NOT YET VERIFIED"

    # ---------- notes (filled by hand after reading the proof) ----------
    report["notes"] = {
        "legibility": "Read by me from proof/v15_fit_1440x900.png. The field is "
            "visibly denser than v14's 5 lanes: glyphs radiate in 20 directions "
            "and read as a sparse starfield of characters. Individual glyphs "
            "ARE legible as characters (S, M, C, k, P, Y, F, E, B, D, 1, 5 "
            "picked out along the lanes), and they are visibly real source "
            "characters, not debris. But source strings do NOT read as "
            "continuous words in a still: at 600ms spawn only ~3.7 glyphs "
            "are alive per lane, spaced ~136px apart, so a still shows "
            "isolated letters and a word is only readable by watching them "
            "stream in over time. The background does NOT read as covered: "
            "about half the canvas is still dark (bottom-left below the "
            "rail, bottom strip, right-column strip, corners), matching the "
            "measured 51/96. No trails, no bundles, no second layer visible. "
            "1142x576: layout holds, glyphs visible, cal-click selection "
            "(15th) visible. 390x844: stacked layout holds, lanes 5/6/7/8 "
            "live near the clock, no overflow or overlap.",
        "deviations": [
            "COVERAGE: 48/51/51 of 96 across three runs (bar 53) — the "
            "20-lane field as specified does not reach 55% under the judge's "
            "own 6-snapshot protocol. Mechanism: fade-in dead zones at every "
            "anchor + thin 11px strokes + snapshot sampling. Prescribed next "
            "lever per the judge's trap (1): MORE ANCHORS at the same rate. "
            "No spawn-rate change, no lane-count change, no font change was "
            "made to chase the number.",
            "BBOX: 12 of 20 lanes exceed ~500x400px (adjudication 3: report, "
            "do not silently shorten).",
            "CLEARANCE: L2 32.6px vs cal (pre-existing since v13); L6/L7 16px "
            "vs engines (own component, anchor on search-wrap top edge).",
            "LIFECYCLE: uniform round-13 numbers on all 20 lanes (600ms "
            "spawn, 2200ms travel, fade-in 300ms to 55%, hold 1500ms, final "
            "400ms fade to 0, scale 1.0->0.4, 11px, peak 0.55).",
            "ALIVE COUNT: measured via density (see density.expectedAlive) vs "
            "the judge's wrong ~33; ~73 expected at 600ms+2200ms.",
            "SW: cache bumped hud-shell-v1 -> hud-shell-v2 (correction C).",
        ],
    }

    json.dump(report, open(f"{PROOF}/v15_report.json", "w"), indent=1)
    print("v15 report written")
    print("coverage verdict:", report["coverage"]["verdict"],
          "v2:", report["coverage"]["v2_strided"]["count"], "/96")
    print("frame tests:", {k: (v["sizeDropPct"], v["framesPresent"]) for k, v in report["frames"].items()})
    print("density mean interval:", report["density"]["meanIntervalMs"],
          "expected alive:", report["density"]["expectedAlive"])
    print("min angular gap:", report["anchors"]["minAngularGapDeg"],
          "over cap:", report["anchors"]["nOverCap"])
    print("RM diff:", report["reducedMotion"]["diff"])
    print("S2 flow deltas task lanes:",
          [report["framesEmpty"]["flowDelta"][str(l)] for l in (4, 9, 14, 19)])


if __name__ == "__main__":
    main()
