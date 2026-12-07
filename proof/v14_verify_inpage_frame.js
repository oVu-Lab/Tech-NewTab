// In-page canvas frame capture. Returns live geom/flow/spawn walls plus ALL
// bright canvas pixels (teal G>=80 / blue B>=90) as a flat array
// [x, y, peak, isBlue, ...]. Canvas pixels only — no DOM glow/ring/digits,
// so lane tracks are contamination-free.
(() => {
  const cv = document.getElementById('bg-canvas');
  const ctx = cv.getContext('2d');
  const W = cv.width, H = cv.height;
  const d = ctx.getImageData(0, 0, W, H).data;
  const px = [];
  for (let y = 0; y < H; y++) {
    for (let x = 0; x < W; x++) {
      const i = (y * W + x) * 4, r = d[i], g = d[i + 1], b = d[i + 2];
      if (g >= 80 && g - r > 40 && b - r > 15) px.push(x, y, g, 0);
      else if (b >= 90 && b - g > 15 && g - r > 10) px.push(x, y, b, 1);
    }
  }
  return { wall: Date.now(), W, H, geom: cv.dataset.bgGeom, flow: cv.dataset.bgFlow,
    spawn1: cv.dataset.bgSpawn1, spawn2: cv.dataset.bgSpawn2, spawn3: cv.dataset.bgSpawn3,
    spawn4: cv.dataset.bgSpawn4, spawn5: cv.dataset.bgSpawn5, px };
})()
