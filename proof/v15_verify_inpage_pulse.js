// In-page pulse sampler. Runs in the page via Runtime.evaluate (awaitPromise).
// Samples the canvas at ~+250ms and ~+700ms after a real-clock 10s bucket
// change, collecting off-lane teal ring pixels, and reports pulse firings.
// Returns {early, late, nEarly, nLate, clock, W, H, pulsesBefore, pulsesAfter,
// medGreenEarly, medGreenLate, rMedEarly, rMedLate}.
(async () => {
  const cv = document.getElementById('bg-canvas');
  const ctx = cv.getContext('2d');
  const W = cv.width, H = cv.height;
  const geom = JSON.parse(cv.dataset.bgGeom || '{}');
  const cc = geom.clock || [683, 420];
  const lanes = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20].map(id => geom[id]).filter(Boolean)
    .map(g => ({ x0: g.p0[0], y0: g.p0[1], x1: g.p2[0], y1: g.p2[1] }));
  function distToLanes(x, y) {
    let m = 1e9;
    for (const L of lanes) {
      const dx = L.x1 - L.x0, dy = L.y1 - L.y0, len2 = dx * dx + dy * dy;
      let t = ((x - L.x0) * dx + (y - L.y0) * dy) / len2;
      t = Math.max(0, Math.min(1, t));
      const d = Math.hypot(x - (L.x0 + dx * t), y - (L.y0 + dy * t));
      if (d < m) m = d;
    }
    return m;
  }
  function sample(gMin) {
    const img = ctx.getImageData(0, 0, W, H).data;
    const pts = [];
    for (let y = 0; y < H; y++) {
      for (let x = 0; x < W; x++) {
        const i = (y * W + x) * 4, r = img[i], g = img[i + 1], b = img[i + 2];
        if (g < gMin || g > 115 || g - r < 20 || b - r < 8) continue;
        const rr = Math.hypot(x - cc[0], y - cc[1]);
        if (rr < 200 || rr > 430) continue;
        if (distToLanes(x, y) < 12) continue;
        pts.push([x, y, g]);
      }
    }
    return pts;
  }
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  async function sampleAt(targetMs, gMin) {
    for (let k = 0; k < 240; k++) {
      const ph = Date.now() % 10000;
      if (ph >= targetMs - 60 && ph <= targetMs + 120) return sample(gMin);
      await sleep(40);
    }
    return null;
  }
  const med = a => {
    if (!a.length) return null;
    const s = [...a].sort((x, y) => x - y);
    return s[Math.floor(s.length / 2)];
  };
  const pulsesBefore = +(cv.dataset.bgPulse || 0);
  const early = await sampleAt(250, 42);
  const late = await sampleAt(700, 42);
  const pulsesAfter = +(cv.dataset.bgPulse || 0);
  const rMed = pts => pts ? med(pts.map(p => Math.hypot(p[0] - cc[0], p[1] - cc[1]))) : null;
  return {
    early: (early || []).slice(0, 6000), late: (late || []).slice(0, 6000),
    nEarly: early ? early.length : -1, nLate: late ? late.length : -1,
    clock: cc, W, H, pulsesBefore, pulsesAfter,
    medGreenEarly: early ? med(early.map(p => p[2])) : null,
    medGreenLate: late ? med(late.map(p => p[2])) : null,
    rMedEarly: rMed(early), rMedLate: rMed(late),
  };
})()
