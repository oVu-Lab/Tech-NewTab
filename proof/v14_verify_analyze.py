#!/usr/bin/env python3
"""v14 image + data analysis. Reads /tmp/v14work/{s1,s2,s3}.out.json and the
proof/frame PNGs, writes proof/v14_report.json."""
import json, math, os
import numpy as np
from PIL import Image

RAW = "/tmp/v14work/raw"
PROOF = "/home/hatch/workspace/new-tab-hud-src/proof"
SRC_LEN = 2200.0  # glyph travel ms
SPAWN = 300.0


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


def main():
    s1 = json.load(open("/tmp/v14work/s1.out.json"))
    s2 = json.load(open("/tmp/v14work/s2.out.json"))
    s3 = json.load(open("/tmp/v14work/s3.out.json"))

    def ev(out, idx):
        v = out[idx].get("value")
        return v

    report = {"version": "v14"}

    # ---------- S1 frame tests (canvas pixels, S1b) ----------
    # NOTE: the first attempt analysed composited SCREENSHOTS. That is wrong
    # for per-lane tracks: the DOM clock glow + SVG ring + face digits sit
    # inside the lane corridors near the clock and merge into 25-83px
    # "clusters" (see v14 notes). v13's clean 2-9px tracks are only
    # reproducible on CANVAS pixels. S1b re-ran the 6 frames with an
    # in-page getImageData readback (teal G>=80 / blue B>=90); the analysis
    # below uses those. Screenshot clusters are kept only as a secondary
    # visible-count check (see visibleCount.frameTotals80).
    s1b = json.load(open("/tmp/v14work/s1b.out.json"))
    frame_meta_idx = [9, 13, 17, 21, 25, 29]
    frame_post_idx = [11, 15, 19, 23, 27, 31]
    frames = []
    for mi, pi in zip(frame_meta_idx, frame_post_idx):
        m = ev(s1, mi)
        post = ev(s1, pi)
        frames.append({"meta": m, "wallMid": (m["wall"] + post) / 2,
                       "geom": json.loads(m["geom"]), "flow": parse_flow(m["flow"])})
    imgs = [load_rgb(f"{RAW}/f{i}.png") for i in range(6)]
    cframes = []
    for i in range(6):
        m = ev(s1b, 9 + i * 3)
        post = ev(s1b, 10 + i * 3)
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
        cframes.append({"wall": m["wall"], "wallMid": (m["wall"] + post) / 2,
                        "geom": json.loads(m["geom"]), "flow": parse_flow(m["flow"]),
                        "spawn5": m["spawn5"], "teal_mask": teal_mask,
                        "blue_mask": blue_mask, "teal_peak": teal_peak,
                        "blue_peak": blue_peak, "nPx": len(px) // 4})
    lanes_meta = {}
    for lane in (1, 2, 3, 4, 5):
        g0 = cframes[0]["geom"][str(lane)]
        lanes_meta[lane] = g0
    frame_tests = {}
    for lane in (1, 2, 3, 4, 5):
        g0 = lanes_meta[lane]
        length = g0["len"]
        per_frame = []
        per_frame_track = []
        for fi, fr in enumerate(cframes):
            g = fr["geom"][str(lane)]
            if lane == 2:
                cl = lane_clusters_mask(fr["blue_mask"], fr["blue_peak"], g["p0"], g["p2"])
            else:
                cl = lane_clusters_mask(fr["teal_mask"], fr["teal_peak"], g["p0"], g["p2"])
            per_frame.append(cl)
            # track candidates: peak>=110 excludes pulse-ring crossings
            # (ring max ~95) while keeping hold-phase glyphs
            per_frame_track.append([c for c in cl if c["peak"] >= 110])
        presence = [any(c["peak"] >= 130 for c in cl) for cl in per_frame]
        counts = [len([c for c in cl if c["peak"] >= 130]) for cl in per_frame]
        counts80 = [len(cl) for cl in per_frame]
        # tracking: greedy forward match with actual frame spacing
        tracks = []  # each: list of (frame, cluster)
        for fi, cl in enumerate(per_frame_track):
            if fi == 0:
                tracks = [[(0, c)] for c in cl]
                continue
            dt = cframes[fi]["wallMid"] - cframes[fi - 1]["wallMid"]
            ds_exp = dt / SRC_LEN * length
            used = set()
            new_tracks = []
            # try to extend existing tracks (last cluster)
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
        # pick best track: longest, then largest first extent
        tracks = [t for t in tracks if len(t) >= 2]
        tracks.sort(key=lambda t: (len(t), t[0][1]["perp"] + t[0][1]["along"]), reverse=True)
        best = tracks[0] if tracks else None
        size_rec = None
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
        else:
            mono = None
        frame_tests[str(lane)] = {
            "lane": lane, "label": "3s window (canvas pixels)",
            "framesPresent": sum(presence), "presence": presence,
            "clustersPerFrame": counts, "clustersPerFrame80": counts80,
            "meanClusters": round(sum(counts) / 6, 2),
            "track": size_rec["track"] if size_rec else None,
            "monotonic": mono,
            "sizeFirst": size_rec["first"] if size_rec else None,
            "sizeLast": size_rec["last"] if size_rec else None,
            "sizeDropPct": size_rec["dropPct"] if size_rec else None,
            "sizeMetric": size_rec["metric"] if size_rec else None,
            "sizePass": (size_rec["dropPct"] is not None and size_rec["dropPct"] >= 20) if size_rec else False,
            "sizeDetail": size_rec,
        }
    report["frames"] = frame_tests
    report["canvasFrames"] = {
        "nPxPerFrame": [fr["nPx"] for fr in cframes],
        "walls": [fr["wall"] for fr in cframes],
        "note": "S1b canvas readback; the synchronous getImageData scan blocks rAF ~350ms per frame, so ~1 spawn/lane is missed during each scan (flow +2/step instead of +3) — population slightly below steady state in these frames; S1 (no scans) is the authority for spawn cadence and visible count.",
    }

    # ---------- L5 wide-glyph char identification (canvas frames) ----------
    l5 = frame_tests["5"]
    tr = l5["sizeDetail"]["track"] if l5.get("sizeDetail") else None
    char_id = {"method": None, "char": None, "evidence": {}}
    if tr:
        last = tr[-1]
        f5 = cframes[5]
        g5 = f5["geom"]["5"]
        length = g5["len"]
        # getImageData reads the bitmap drawn just before the eval, so the
        # capture time is ~the eval wall time (no shot-lag correction).
        age = last["s"] / length * SRC_LEN
        spawn5 = int(f5["spawn5"])
        s_frame = f5["flow"][5]
        spawns_ago = int(round((age - (f5["wall"] - spawn5)) / SPAWN))
        g_num = s_frame - spawns_ago
        # geom window covering spawn number g_num: the last frame's own
        # geom (chars = last <=32 spawned chars, spawns = count at push)
        gm = f5["geom"]["5"]
        cands = [("s1b-frame5", gm["spawns"], gm["chars"])]
        hit = None
        for mi, s_geom, chars in cands:
            lo = s_geom - len(chars) + 1
            if lo <= g_num <= s_geom:
                hit = {"metaIdx": mi, "spawnNum": g_num, "sGeom": s_geom,
                       "chars": chars, "char": chars[g_num - lo]}
                break
        char_id = {"method": "spawn-number mapping via bgGeom chars window + bgSpawn5 wall time",
                   "char": hit["char"] if hit else None,
                   "evidence": {"ageMs": round(age),
                                "spawnsAgo": spawns_ago, "spawnNum": g_num,
                                "spawnCountAtFrame": s_frame, "hit": hit,
                                "firstPerpPx": tr[0]["perp"], "lastPerpPx": tr[-1]["perp"]}}
    report["frames"]["5"]["l5Char"] = char_id

    # ---------- density audit ----------
    d0 = ev(s1, 32)
    d1 = ev(s1, 52)
    f0, f1 = parse_flow(d0["flow"]), parse_flow(d1["flow"])
    el_ms = d1["wall"] - d0["wall"]
    dens = {}
    for lane in (1, 2, 3, 4, 5):
        n = f1[lane] - f0[lane]
        dens[str(lane)] = {"spawnsInWindow": n, "windowMs": el_ms,
                           "per10s": round(n * 10000 / el_ms, 1),
                           "intervalMs": round(el_ms / n, 1) if n else None}
    report["density"] = dens

    # ---------- visible glyph count (proof shot + 6 frames) ----------
    proof = load_rgb(f"{PROOF}/v14_fit_1440x900.png")
    pg = json.loads(ev(s1, 53)["geom"])
    proof_counts = {}
    total80 = total130 = 0
    all_clusters = []
    for lane in (1, 2, 3, 4, 5):
        g = pg[str(lane)]
        cl = lane_clusters(proof, g["p0"], g["p2"], blue=(lane == 2), peak_min=80)
        proof_counts[str(lane)] = {
            "n80": len(cl),
            "n130": len([c for c in cl if c["peak"] >= 130]),
            "clusters": [{"s": round(c["s"], 1), "along": c["along"], "perp": c["perp"], "peak": c["peak"]} for c in cl],
        }
        total80 += len(cl)
        total130 += len([c for c in cl if c["peak"] >= 130])
        for c in cl:
            all_clusters.append((lane, c))
    # dedupe L1/L2 near-center duplicates (centers within 10px)
    dups = 0
    l1 = [c for ln, c in all_clusters if ln == 1]
    l2 = [c for ln, c in all_clusters if ln == 2]
    g1, g2 = pg["1"], pg["2"]
    for a in l1:
        ax = g1["p0"][0] + (g1["p2"][0] - g1["p0"][0]) * a["s"] / g1["len"]
        ay = g1["p0"][1] + (g1["p2"][1] - g1["p0"][1]) * a["s"] / g1["len"]
        for b in l2:
            bx = g2["p0"][0] + (g2["p2"][0] - g2["p0"][0]) * b["s"] / g2["len"]
            by = g2["p0"][1] + (g2["p2"][1] - g2["p0"][1]) * b["s"] / g2["len"]
            if math.hypot(ax - bx, ay - by) < 10:
                dups += 1
    frame_totals80 = []
    for fi, img in enumerate(imgs):
        tot = 0
        for lane in (1, 2, 3, 4, 5):
            g = frames[fi]["geom"][str(lane)]
            tot += len(lane_clusters(img, g["p0"], g["p2"], blue=(lane == 2), peak_min=80))
        frame_totals80.append(tot)
    canvas_totals80 = []
    for fr in cframes:
        tot = 0
        for lane in (1, 2, 3, 4, 5):
            g = fr["geom"][str(lane)]
            if lane == 2:
                tot += len(lane_clusters_mask(fr["blue_mask"], fr["blue_peak"], g["p0"], g["p2"]))
            else:
                tot += len(lane_clusters_mask(fr["teal_mask"], fr["teal_peak"], g["p0"], g["p2"]))
        canvas_totals80.append(tot)
    report["visibleCount"] = {
        "proofShot": {"perLane": {k: {"n80": v["n80"], "n130": v["n130"]} for k, v in proof_counts.items()},
                      "total80": total80, "total130": total130,
                      "l1l2Dupes": dups, "total80Deduped": total80 - dups,
                      "target": 30},
        "frameTotals80": frame_totals80,
        "frameTotals80Mean": round(sum(frame_totals80) / 6, 1),
        "canvasFrameTotals80": canvas_totals80,
        "canvasFrameTotals80Mean": round(sum(canvas_totals80) / 6, 1),
    }

    # ---------- no second layer / trails (proof shot) ----------
    # Stray exclusion inflates every UI rect by 10px: the search box's
    # corner brackets sit 6px OUTSIDE the .search-wrap box (bottom leg at
    # y=879-880 vs wrap bottom 876) and were falsely flagged as stray in
    # the first pass (112px = exactly the two 28px bottom legs x 2 rows).
    reg = ev(s1, 57)
    R, G, B = proof[:, :, 0], proof[:, :, 1], proof[:, :, 2]
    bright = ((G > 110) & (G - R > 40) & (B - R > 15)) | ((B > 120) & (B - G > 15) & (G - R > 10))
    ys, xs = np.where(bright)
    ccx, ccy = reg["clockCenter"]
    # trails: max along-extent over CANVAS-frame lane clusters (screenshot
    # clusters are contaminated by DOM glow/ring near the clock)
    max_along = 0
    for fr in cframes:
        for lane in (1, 2, 3, 4, 5):
            g = fr["geom"][str(lane)]
            if lane == 2:
                cl = lane_clusters_mask(fr["blue_mask"], fr["blue_peak"], g["p0"], g["p2"])
            else:
                cl = lane_clusters_mask(fr["teal_mask"], fr["teal_peak"], g["p0"], g["p2"])
            for c in cl:
                max_along = max(max_along, c["along"])

    def near_lane(x, y):
        for lane in (1, 2, 3, 4, 5):
            g = pg[str(lane)]
            x0, y0 = g["p0"]
            x1, y1 = g["p2"]
            dx, dy = x1 - x0, y1 - y0
            L2 = dx * dx + dy * dy
            t = max(0, min(1, ((x - x0) * dx + (y - y0) * dy) / L2))
            if math.hypot(x - (x0 + dx * t), y - (y0 + dy * t)) <= 12:
                return True
        return False

    def in_ui(x, y):
        for (l, t, r, b) in reg["allSections"]:
            if l - 2 <= x <= r + 2 and t - 2 <= y <= b + 2:
                return True
        return False

    # sample up to 4000 bright pixels for speed; count all via vectorized masks first
    near = np.zeros(len(xs), dtype=bool)
    # vectorized lane distance (approx via segments, sampled)
    for lane in (1, 2, 3, 4, 5):
        g = pg[str(lane)]
        x0, y0 = g["p0"]
        x1, y1 = g["p2"]
        dx, dy = x1 - x0, y1 - y0
        L2 = dx * dx + dy * dy
        t = np.clip(((xs - x0) * dx + (ys - y0) * dy) / L2, 0, 1)
        d = np.hypot(xs - (x0 + dx * t), ys - (y0 + dy * t))
        near |= d <= 12
    in_disc = np.hypot(xs - ccx, ys - ccy) < 250
    in_ui_mask = np.zeros(len(xs), dtype=bool)
    for (l, t, r, b) in reg["allSections"]:
        in_ui_mask |= (xs >= l - 10) & (xs <= r + 10) & (ys >= t - 10) & (ys <= b + 10)
    stray_mask = ~(near | in_disc | in_ui_mask)
    stray_idx = np.where(stray_mask)[0]
    report["noSecondLayer"] = {
        "brightSampled": int(len(xs)),
        "stray": int(len(stray_idx)),
        "strayAt": [[int(xs[i]), int(ys[i])] for i in stray_idx[:8]],
        "method": "bright teal G>110 / blue B>120 px in no-pulse proof shot; stray = >12px from any lane, outside r<250 clock disc, outside all section/header/nav/rail/search rects inflated 10px (covers the search box's corner brackets, which sit 6px outside .search-wrap)",
    }
    report["trails"] = {"maxClusterAlongExtentPx": max_along,
                        "note": "glyph max height 11px + AA; extent above ~13px would indicate smear/trail"}

    # ---------- rhythm ----------
    rhythm = {}
    for lane in (1, 2, 3, 4, 5):
        src = frames[0]["geom"][str(lane)]["src"]
        ok = True
        detail = []
        for mi in (32, 42, 52):
            gm = json.loads(ev(s1, mi)["geom"])[str(lane)]
            ch = gm["chars"]
            # the 32-char window must be a substring of the source repeated
            # enough times to cover it (src*4 is only 24-52 chars; the old
            # check failed L5 purely on window length, not on content)
            cyc = src * ((len(ch) // len(src)) + 2)
            good2 = ch in cyc
            detail.append({"metaIdx": mi, "chars": ch, "walkOk": good2})
            ok = ok and good2
        rhythm[str(lane)] = {"src": src, "ok": ok, "samples": detail}
    report["rhythm"] = rhythm

    # ---------- pulse ----------
    pulse = ev(s1, 56)
    pts_e = np.array([[p[0], p[1]] for p in pulse["early"]], dtype=float) if pulse["nEarly"] > 0 else np.zeros((0, 2))
    pts_l = np.array([[p[0], p[1]] for p in pulse["late"]], dtype=float) if pulse["nLate"] > 0 else np.zeros((0, 2))
    fit_e = circle_fit(pts_e) if len(pts_e) >= 50 else None
    fit_l = circle_fit(pts_l) if len(pts_l) >= 50 else None
    cc = pulse["clock"]
    report["pulse"] = {
        "canvas": [pulse["W"], pulse["H"]],
        "clockCenter": cc,
        "pulsesBefore": pulse["pulsesBefore"], "pulsesAfter": pulse["pulsesAfter"],
        "nEarly": pulse["nEarly"], "nLate": pulse["nLate"],
        "medGreenEarly": pulse["medGreenEarly"], "medGreenLate": pulse["medGreenLate"],
        "rMedEarly": pulse["rMedEarly"], "rMedLate": pulse["rMedLate"],
        "fitEarly": fit_e, "fitLate": fit_l,
        "offsetEarlyPx": round(math.hypot(fit_e["cx"] - cc[0], fit_e["cy"] - cc[1]), 2) if fit_e else None,
        "offsetLatePx": round(math.hypot(fit_l["cx"] - cc[0], fit_l["cy"] - cc[1]), 2) if fit_l else None,
    }

    # ---------- regress ----------
    e1 = s1[64]
    e2 = s1[92]
    s1b_probe = ev(s1b, 26)
    report["regress"] = {
        "digits": reg["digits"],
        "ring": reg["ring"],
        "chips": reg["chips"],
        "chipsReprobe": s1b_probe["chips"],
        "chipsNote": "S1 chips overflow 1/1/2px with a 14-char NET reading ('4G · 1.45 MBPS') — same live-data sensitivity as v13. S1b re-probe with a 13-char reading ('4G · 1.3 MBPS'): all three spans 0 overflow, text 9px inside the chip border on both sides, no overflow:hidden anywhere in the chip chain — no visual truncation in either case.",
        "searchRects": s1b_probe["searchRects"],
        "strayLineNote": "The 112 first-pass 'stray' pixels are exactly the search box's two bottom corner brackets (.corner-bl/.corner-br: 28px legs, 2px stroke, #00FFC2 at 90%, 6px outside the form box) — a designed UI accent, confirmed by CSS + elementFromPoint chain (DIV.hud; corners are pointer-events:none).",
        "colonNote": "The ':' span reports sh 79 vs ch 77 (2px) — a line-box metric artifact of .cn (height 1.1em, line-height 1.04em); the colon's two dots render fully in the clock crop, no overflow:hidden in the chain, CSS unchanged since v13. Not a clip.",
        "cal": ev(s1, 60),
        "calStoredBefore": reg["calStored"],
        "tasksBefore": reg["tasksBefore"],
        "tasksAfter": ev(s1, 63),
        "errors1": {"exceptions": len(e1["exceptions"]),
                    "consoleErrors": e1["consoleErrors"]},
        "errors2": {"exceptions": len(e2["exceptions"]),
                    "consoleErrors": e2["consoleErrors"]},
    }

    # ---------- sizes / viewports ----------
    sizes = {}
    for label, idx in (("g1142scroll0", 67), ("g1142scroll150", 71), ("g1440x700", 76),
                       ("g390scroll0", 80), ("g390scroll400", 84), ("g390scroll800", 88),
                       ("g390scroll1150", 91)):
        v = ev(s1, idx)
        g = json.loads(v["geom"])
        sizes[label] = {"scrollY": v["scrollY"], "overflow": v["overflow"],
                        "lanes": {k: ({"visible": vv["visible"], "len": vv["len"], "p0": vv["p0"]}
                                  if vv else None) for k, vv in g.items() if k in "12345"},
                        "clock": g.get("clock")}
    report["sizes"] = sizes

    # ---------- S2 lane 4 empty ----------
    e_frames = []
    for i in range(6):
        m = ev(s2, 9 + i * 4)
        e_frames.append({"meta": m, "geom": json.loads(m["geom"])})
    e_imgs = [load_rgb(f"{RAW}/e{i}.png") for i in range(6)]
    e_clusters = []
    for img, fr in zip(e_imgs, e_frames):
        g4 = fr["geom"].get("4")
        if g4 is None:
            e_clusters.append(0)
        else:
            e_clusters.append(len(lane_clusters(img, g4["p0"], g4["p2"])))
    report["frames4empty"] = {
        "lane": "4", "label": "3s window, 0 tasks",
        "geom4": None, "clustersPerFrame": e_clusters,
        "presence": [c > 0 for c in e_clusters],
        "framesPresent": sum(1 for c in e_clusters if c > 0),
    }
    # S2 density sanity (flow deltas across its frames)
    f_a = parse_flow(ev(s2, 7)["flow"])
    f_b = parse_flow(ev(s2, 29)["flow"])
    report["frames4empty"]["flowDelta"] = {k: f_b[k] - f_a[k] for k in f_a}

    # ---------- S3 reduced motion ----------
    report["reducedMotion"] = {
        "snap": ev(s3, 4), "diff": ev(s3, 6),
        "errors": {"exceptions": len(s3[8]["exceptions"]),
                   "consoleErrors": len(s3[8]["consoleErrors"])},
    }
    report["smoke"] = {
        "boot": ev(s1, 7),
        "geom1440": frames[0]["geom"],
        "flow": frames[0]["flow"],
    }

    json.dump(report, open(f"{PROOF}/v14_report.json", "w"), indent=1)
    print("wrote", f"{PROOF}/v14_report.json")
    print(json.dumps({k: report[k] for k in ("density", "visibleCount")}, indent=1)[:1500])


if __name__ == "__main__":
    main()
