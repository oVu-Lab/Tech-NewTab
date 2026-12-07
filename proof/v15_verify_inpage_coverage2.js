// In-page COVERAGE grid test v2 (v15) — strided scan.
// v1's full 1.3M-px JS loop blocked rAF ~400ms per frame, so the 6
// snapshots were only ~100ms apart in ANIMATION time (residues clustered,
// union undercounted). This version strides 2px in x and y (4x fewer
// iterations, ~100ms/scan), so snapshots are ~400ms apart in animation
// time and the union approaches the protocol's intent. A 5x11 glyph
// contains ~15 stride points, so stride 2 misses essentially no glyph.
// Thresholds identical to v1 (G>=64 / B>=64 ~ 0.15 opacity).
(async () => {
  const cv = document.getElementById('bg-canvas');
  const ctx = cv.getContext('2d');
  const W = cv.width, H = cv.height;
  const sx = W / 1440, sy = H / 900;
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  for (let k = 0; k < 300; k++) {
    const ph = Date.now() % 10000;
    if (ph >= 2000 && ph <= 4500) break;
    await sleep(100);
  }
  const covered = new Set();
  const perFrame = [];
  for (let f = 0; f < 6; f++) {
    const t0 = Date.now();
    const d = ctx.getImageData(0, 0, W, H).data;
    const scanStart = Date.now();
    let nPx = 0;
    const cellsThis = new Set();
    for (let y = 0; y < H; y += 2) {
      const row = y * W * 4;
      for (let x = 0; x < W; x += 2) {
        const i = row + x * 4, r = d[i], g = d[i + 1], b = d[i + 2];
        const isGlyph = (g >= 64 && g - r > 40 && b - r > 15) || (b >= 64 && b - g > 15 && g - r > 10);
        if (!isGlyph) continue;
        nPx++;
        const cx = Math.min(11, Math.floor((x / sx) / 120));
        const cy = Math.min(7, Math.floor((y / sy) / 112.5));
        covered.add(cy * 12 + cx);
        cellsThis.add(cy * 12 + cx);
      }
    }
    const scanMs = Date.now() - scanStart;
    perFrame.push({ frame: f, wall: t0, phase: t0 % 10000, scanMs, nPx, nCells: cellsThis.size });
    if (f < 5) await sleep(Math.max(0, 500 - (Date.now() - t0)));
  }
  const cells = [...covered].sort((a, b) => a - b);
  return { coveredCount: cells.length, coveredCells: cells, perFrame,
    flow: cv.dataset.bgFlow, geom: cv.dataset.bgGeom, bar: 53, total: 96, stride: 2 };
})()
