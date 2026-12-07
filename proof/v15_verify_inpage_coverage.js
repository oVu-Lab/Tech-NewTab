// In-page COVERAGE grid test (v15, judge round 13).
// 12x8 grid of 120x112.5px cells over 1440x900 (96 cells). A cell counts
// if at least one glyph-opacity pixel (>=~0.15 opacity, hero or system
// colour) appears in it at least once across a 3s, 6-frame capture at
// 500ms intervals. Measured on CANVAS pixels in a pulse-free window
// (the 10s pulse ring would otherwise count as coverage).
// Threshold calibration: bg fill at capture time is ~hsl(198,36%,10%),
// RGB ~(17,30,36). Teal (0,255,194) at opacity a over bg gives
// G = a*255 + (1-a)*30; a=0.15 -> G~64. Blue (46,143,255) gives
// B = a*255 + (1-a)*36; a=0.15 -> B~69. So G>=64 / B>=64 with the
// dominance checks below approximates the >=0.15 opacity bar. Guide
// strokes (0.04 opacity) read G~39 and stay below the threshold.
// The synchronous getImageData scan blocks rAF ~350ms per frame, so
// spawns stall during scans; the 6-frame union is what counts.
(async () => {
  const cv = document.getElementById('bg-canvas');
  const ctx = cv.getContext('2d');
  const W = cv.width, H = cv.height;
  const sx = W / 1440, sy = H / 900; // backing-store scale (dpr)
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  // wait for a pulse-free start: pulse fires at phase 0, lasts 1400ms;
  // start at phase >=2000 so all 6 frames (2000..4500) are pulse-free.
  for (let k = 0; k < 300; k++) {
    const ph = Date.now() % 10000;
    if (ph >= 2000 && ph <= 4500) break;
    await sleep(100);
  }
  const covered = new Set();
  const perFrame = [];
  let bgG = null;
  for (let f = 0; f < 6; f++) {
    const t0 = Date.now();
    const d = ctx.getImageData(0, 0, W, H).data;
    if (bgG === null) {
      // sample the bg fill away from any lane (top-left corner area)
      let s = 0, n = 0;
      for (let y = 10; y < 40; y++) for (let x = 10; x < 40; x++) { s += d[(y * W + x) * 4 + 1]; n++; }
      bgG = Math.round(s / n);
    }
    let nPx = 0;
    const cellsThis = new Set();
    for (let y = 0; y < H; y++) {
      for (let x = 0; x < W; x++) {
        const i = (y * W + x) * 4, r = d[i], g = d[i + 1], b = d[i + 2];
        const isGlyph = (g >= 64 && g - r > 40 && b - r > 15) || (b >= 64 && b - g > 15 && g - r > 10);
        if (!isGlyph) continue;
        nPx++;
        const cx = Math.min(11, Math.floor((x / sx) / 120));
        const cy = Math.min(7, Math.floor((y / sy) / 112.5));
        covered.add(cy * 12 + cx);
        cellsThis.add(cy * 12 + cx);
      }
    }
    perFrame.push({ frame: f, wall: t0, nPx, nCells: cellsThis.size });
    if (f < 5) await sleep(Math.max(0, 500 - (Date.now() - t0)));
  }
  const cells = [...covered].sort((a, b) => a - b);
  return { coveredCount: cells.length, coveredCells: cells, perFrame,
    bgGreenSample: bgG, W, H, flow: cv.dataset.bgFlow,
    geom: cv.dataset.bgGeom, bar: 53, total: 96 };
})()
