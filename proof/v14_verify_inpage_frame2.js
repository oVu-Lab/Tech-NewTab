// In-page canvas frame capture, LOW threshold version (S1c).
// Teal G>=40 / blue B>=45: captures the glyphs' full anti-aliased bbox
// (the G>=80 core threshold under-measures wide glyphs: even "M" is only
// ~5px wide above G>=80). BG is a flat fill (G~25), guides ~34, so G>=40
// stays clean on the lanes; the pulse ring (<=94) is the only other
// feature and is excluded from tracks by the peak>=100 core rule.
(() => {
  const cv = document.getElementById('bg-canvas');
  const ctx = cv.getContext('2d');
  const W = cv.width, H = cv.height;
  const d = ctx.getImageData(0, 0, W, H).data;
  const px = [];
  for (let y = 0; y < H; y++) {
    for (let x = 0; x < W; x++) {
      const i = (y * W + x) * 4, r = d[i], g = d[i + 1], b = d[i + 2];
      if (g >= 40 && g - r > 25 && b - r > 10) px.push(x, y, g, 0);
      else if (b >= 45 && b - g > 10 && g - r > 5) px.push(x, y, b, 1);
    }
  }
  return { wall: Date.now(), W, H, geom: cv.dataset.bgGeom, flow: cv.dataset.bgFlow,
    spawn1: cv.dataset.bgSpawn1, spawn2: cv.dataset.bgSpawn2, spawn3: cv.dataset.bgSpawn3,
    spawn4: cv.dataset.bgSpawn4, spawn5: cv.dataset.bgSpawn5, px };
})()
