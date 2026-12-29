// Shared drawing helpers. Runs inside the page. Everything random is seeded.
'use strict';

function rng(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const between = (r, a, b) => a + (b - a) * r();
const TAU = Math.PI * 2;

// Smooth value noise in [-1, 1], and a sum of octaves of it.
function noise(seed) {
  const r = rng(seed);
  const n = 256;
  const table = new Float32Array(n * n).map(() => r() * 2 - 1);
  const at = (x, y) => table[((y & 255) << 8) | (x & 255)];
  return (x, y) => {
    const ix = Math.floor(x), iy = Math.floor(y);
    let fx = x - ix, fy = y - iy;
    fx = fx * fx * (3 - 2 * fx);
    fy = fy * fy * (3 - 2 * fy);
    const top = at(ix, iy) + (at(ix + 1, iy) - at(ix, iy)) * fx;
    const low = at(ix, iy + 1) + (at(ix + 1, iy + 1) - at(ix, iy + 1)) * fx;
    return top + (low - top) * fy;
  };
}
function fbm(seed, octaves) {
  const layers = [];
  for (let i = 0; i < octaves; i++) layers.push(noise(seed + i * 101));
  return (x, y) => {
    let sum = 0, amp = 1, total = 0, f = 1;
    for (const layer of layers) {
      sum += layer(x * f, y * f) * amp;
      total += amp;
      amp *= 0.55;
      f *= 2.03;
    }
    return sum / total;
  };
}

function canvas(w, h) {
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  return [c, c.getContext('2d', { willReadFrequently: true })];
}

// Changes every pixel of a rectangle: fn(x, y, data, offset).
function pixels(ctx, x, y, w, h, fn) {
  const img = ctx.getImageData(x, y, w, h);
  const d = img.data;
  for (let j = 0; j < h; j++) {
    for (let i = 0; i < w; i++) fn(x + i, y + j, d, (j * w + i) * 4);
  }
  ctx.putImageData(img, x, y);
}

// A surface lit from the right: a height field whose slopes toward the light
// are brighter, plus a slow change of tone. Alpha 0 pixels stay as they are.
function surface(ctx, x, y, w, h, o) {
  const fine = fbm(o.seed, 3), coarse = fbm(o.seed + 7, 4);
  const sx = o.scaleX || o.scale || 2.2, sy = o.scaleY || o.scale || 2.2;
  pixels(ctx, x, y, w, h, (px, py, d, k) => {
    if (!d[k + 3]) return;
    const slope = fine((px + 0.8) / sx, py / sy) - fine((px - 0.8) / sx, py / sy);
    const tone = coarse(px / (o.blotch || 90), py / (o.blotch || 90));
    const m = 1 - slope * (o.relief ?? 0.16) + tone * (o.tone ?? 0.05);
    d[k] *= m;
    d[k + 1] *= m;
    d[k + 2] *= m;
  });
}

// Oblique light from the right over the whole picture.
function rightLight(ctx, w, h, strong = 0.2) {
  ctx.save();
  const g = ctx.createLinearGradient(0, 0, w, h * 0.18);
  g.addColorStop(0, `rgba(8,10,28,${strong * 1.3})`);
  g.addColorStop(0.55, 'rgba(20,14,20,0)');
  g.addColorStop(1, `rgba(255,224,170,${strong * 0.6})`);
  ctx.globalCompositeOperation = 'source-atop';
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, w, h);
  ctx.restore();
}

function path(ctx, d) {
  return new Path2D(d);
}

function poly(points) {
  const p = new Path2D();
  points.forEach(([x, y], i) => (i ? p.lineTo(x, y) : p.moveTo(x, y)));
  p.closePath();
  return p;
}

function linear(ctx, x0, y0, x1, y1, stops) {
  const g = ctx.createLinearGradient(x0, y0, x1, y1);
  stops.forEach((s, i) => g.addColorStop(i / (stops.length - 1), s));
  return g;
}

// Right-to-left text, shaped by the browser.
function text(ctx, value, x, y, size, family, color, align = 'center', weight = 400) {
  ctx.save();
  ctx.direction = 'rtl';
  ctx.textAlign = align;
  ctx.textBaseline = 'alphabetic';
  ctx.font = `${weight} ${size}px ${family}`;
  ctx.fillStyle = color;
  ctx.fillText(value, x, y);
  ctx.restore();
}

// A wooden board: base colour with long grain along x (or y).
function wood(ctx, x, y, w, h, seed, base, vertical = false) {
  const warp = fbm(seed, 3), pore = noise(seed + 3);
  pixels(ctx, x, y, w, h, (px, py, d, k) => {
    const along = vertical ? py : px, across = vertical ? px : py;
    const bend = warp(along / 190, across / 55) * 3.4;
    const ring = Math.sin(across / 6.5 + bend * 3.1) * 0.5 + 0.5;
    const line = Math.pow(ring, 5);
    const streak = warp(along / 70 + 9, across / 3.5);
    const m = 1 - line * 0.24 + streak * 0.13 + pore(along / 7, across / 1.3) * 0.05;
    d[k] = base[0] * m;
    d[k + 1] = base[1] * m;
    d[k + 2] = base[2] * m;
    d[k + 3] = 255;
  });
}

// Draws with a soft shadow falling to the left, as the light is on the right.
function cast(ctx, shape, fill, dx = -14, dy = 8, blur = 22, alpha = 0.55) {
  ctx.save();
  ctx.shadowColor = `rgba(0,0,0,${alpha})`;
  ctx.shadowOffsetX = dx;
  ctx.shadowOffsetY = dy;
  ctx.shadowBlur = blur;
  ctx.fillStyle = fill;
  ctx.fill(shape);
  ctx.restore();
}
