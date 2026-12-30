// The two folio pictures: one set of shapes, with the differences listed in
// docs/narrative/case-01-media.md. SPOILERS.
'use strict';

const FOLIO = {
  w: 720,
  h: 1012,
  page: { x: 16, y: 23, w: 688, h: 966 },
  // Every pixel that differs between before and after lies in one of these.
  regions: {
    rg_stain: [262, 398, 204, 172],
    rg_tear: [404, 0, 74, 80],
    rg_gold: [478, 137, 118, 118],
    rg_border: [62, 734, 48, 66],
  },
  hole: { x: 86, y: 767, rx: 8, ry: 19, angle: 0.16 },
};

const INK = '#2b1a12';
const GOLD = '#c99a3c';

// A petal from its base to a broad, slightly notched tip.
function petal(ctx, cx, cy, angle, len, width, colors, r) {
  ctx.save();
  ctx.translate(cx, cy);
  ctx.rotate(angle);
  const p = new Path2D();
  const j = () => between(r, 0.92, 1.08);
  p.moveTo(0, 0);
  p.bezierCurveTo(len * 0.25, -width * 0.55, len * 0.78 * j(), -width * 0.82 * j(), len, -width * 0.28);
  p.quadraticCurveTo(len * 0.94, -width * 0.05, len * 1.04, width * 0.06);
  p.quadraticCurveTo(len * 0.96, width * 0.22, len * j(), width * 0.34);
  p.bezierCurveTo(len * 0.74, width * 0.82 * j(), len * 0.25, width * 0.55, 0, 0);
  ctx.fillStyle = linear(ctx, 0, 0, len, 0, colors);
  ctx.fill(p);
  ctx.strokeStyle = 'rgba(122,22,42,0.55)';
  ctx.lineWidth = 1;
  ctx.stroke(p);
  // Pardaz: the miniature painter's fine strokes, denser toward the heart.
  ctx.clip(p);
  ctx.strokeStyle = 'rgba(135,18,48,0.38)';
  ctx.lineWidth = 0.7;
  for (let i = 0; i < len * 0.7; i++) {
    const t = Math.pow(r(), 1.8) * len * 0.72;
    const s = between(r, -0.5, 0.5) * width * (0.25 + t / len);
    ctx.beginPath();
    ctx.moveTo(t, s);
    ctx.lineTo(t + between(r, 2, 6), s * 1.06);
    ctx.stroke();
  }
  ctx.strokeStyle = 'rgba(255,240,232,0.75)';
  ctx.lineWidth = 1.3;
  ctx.beginPath();
  ctx.moveTo(len * 0.93, -width * 0.3);
  ctx.quadraticCurveTo(len * 1.03, 0, len * 0.92, width * 0.3);
  ctx.stroke();
  ctx.restore();
}

function rose(ctx, x, y, radius, turn, seed) {
  const r = rng(seed);
  const ring = (count, len, width, shift, colors, squash, dy) => {
    for (let i = 0; i < count; i++) {
      const a = turn + shift + (i * TAU) / count + between(r, -0.12, 0.12);
      ctx.save();
      ctx.translate(x, y + dy);
      ctx.scale(1, squash);
      petal(ctx, 0, 0, a, radius * len * between(r, 0.93, 1.07), radius * width, colors, r);
      ctx.restore();
    }
  };
  ring(7, 1.0, 0.95, 0, ['#9c1f3d', '#d7607a', '#f2c3c2'], 0.9, 0);
  ring(6, 0.8, 0.8, 0.45, ['#8c1534', '#cc4a68', '#eeb0b4'], 0.86, -radius * 0.03);
  ring(6, 0.6, 0.66, 0.1, ['#791030', '#bd3456', '#e8969f'], 0.8, -radius * 0.07);
  // The cup of inner petals.
  for (let i = 0; i < 5; i++) {
    const w = radius * (0.42 - i * 0.055);
    const cy = y - radius * 0.12 - i * radius * 0.045;
    const p = new Path2D();
    p.moveTo(x - w, cy);
    p.bezierCurveTo(x - w, cy + w * 0.95, x + w, cy + w * 0.95, x + w, cy);
    p.bezierCurveTo(x + w * 0.5, cy + w * 0.45, x - w * 0.5, cy + w * 0.3, x - w, cy);
    ctx.fillStyle = linear(ctx, x, cy, x, cy + w, ['#f0b6b8', '#b32a4c', '#751030']);
    ctx.fill(p);
    ctx.strokeStyle = 'rgba(100,14,36,0.7)';
    ctx.lineWidth = 0.9;
    ctx.stroke(p);
  }
  for (let i = 0; i < 26; i++) {
    const a = between(r, 0, TAU), d = Math.sqrt(r()) * radius * 0.13;
    ctx.fillStyle = i % 3 ? '#e8b64a' : '#fbe3a0';
    ctx.beginPath();
    ctx.arc(x + Math.cos(a) * d, y - radius * 0.2 + Math.sin(a) * d * 0.55, 1.5, 0, TAU);
    ctx.fill();
  }
}

function bud(ctx, x, y, size, angle, seed) {
  const r = rng(seed);
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(angle);
  for (const [a, l, c] of [[-0.28, 0.95, '#c73f60'], [0.28, 0.95, '#b02a4e'], [0, 1.12, '#d75a76']]) {
    petal(ctx, 0, 0, -Math.PI / 2 + a, size * l, size * 0.55, ['#741030', c, '#efb3b6'], r);
  }
  for (const a of [-0.55, 0, 0.55]) {
    leaf(ctx, 0, 4, -Math.PI / 2 + a, size * (a ? 0.95 : 0.6), size * 0.18, seed + 5, false);
  }
  ctx.fillStyle = '#3f5a2a';
  ctx.beginPath();
  ctx.ellipse(0, 6, size * 0.2, size * 0.16, 0, 0, TAU);
  ctx.fill();
  ctx.restore();
}

// A serrated leaf with a lit half, a midrib and veins.
function leaf(ctx, x, y, angle, len, width, seed, veins = true) {
  const r = rng(seed);
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(angle);
  const half = (s) => {
    const pts = [];
    const teeth = veins ? 11 : 5;
    for (let i = 0; i <= teeth; i++) {
      const t = i / teeth;
      const w = Math.sin(Math.PI * Math.pow(t, 0.8)) * width;
      pts.push([t * len, s * w]);
      if (i < teeth) pts.push([(t + 0.6 / teeth) * len, s * w * 0.9 + s * 0.4]);
    }
    return pts;
  };
  const whole = poly([...half(-1), ...half(1).reverse()]);
  const dark = between(r, 0, 1) > 0.5;
  ctx.fillStyle = linear(ctx, 0, 0, len, 0, dark ? ['#23401f', '#3c6130', '#668240'] : ['#31501f', '#587832', '#96984a']);
  ctx.fill(whole);
  ctx.save();
  ctx.clip(whole);
  ctx.fillStyle = 'rgba(12,30,14,0.28)';
  ctx.fillRect(0, 0, len, width * 1.2);
  ctx.restore();
  ctx.strokeStyle = 'rgba(22,34,12,0.8)';
  ctx.lineWidth = 0.9;
  ctx.stroke(whole);
  ctx.strokeStyle = 'rgba(214,206,124,0.8)';
  ctx.lineWidth = 1.1;
  ctx.beginPath();
  ctx.moveTo(0, 0);
  ctx.quadraticCurveTo(len * 0.5, -width * 0.09, len * 0.92, 0);
  if (veins) {
    for (let t = 0.16; t < 0.8; t += 0.14) {
      for (const s of [-1, 1]) {
        ctx.moveTo(t * len, -width * 0.04);
        ctx.quadraticCurveTo((t + 0.1) * len, s * width * 0.3, (t + 0.17) * len, s * width * 0.62);
      }
    }
  }
  ctx.stroke();
  ctx.restore();
}

function stem(ctx, pts, width) {
  const p = new Path2D();
  p.moveTo(...pts[0]);
  p.bezierCurveTo(...pts[1], ...pts[2], ...pts[3]);
  ctx.lineCap = 'round';
  ctx.strokeStyle = '#3d2817';
  ctx.lineWidth = width;
  ctx.stroke(p);
  ctx.save();
  ctx.translate(width * 0.18, -1);
  ctx.strokeStyle = '#8b6436';
  ctx.lineWidth = width * 0.36;
  ctx.stroke(p);
  ctx.restore();
  // Thorns.
  const [a, b, c, d] = pts;
  for (let t = 0.18; t < 0.9; t += 0.17) {
    const u = 1 - t;
    const at = (i) => u * u * u * a[i] + 3 * u * u * t * b[i] + 3 * u * t * t * c[i] + t * t * t * d[i];
    const s = Math.round(t * 100) % 2 ? 1 : -1;
    ctx.fillStyle = '#5c3218';
    ctx.fill(poly([[at(0), at(1) - 3], [at(0) + s * (width / 2 + 6), at(1) - 5], [at(0), at(1) + 4]]));
  }
}

function nightingale(ctx, x, y) {
  const r = rng(77);
  ctx.save();
  ctx.translate(x, y);
  ctx.scale(1.12, 1.12);
  const shape = (d, fill, line = 'rgba(46,24,12,0.9)') => {
    const p = new Path2D(d);
    ctx.fillStyle = fill;
    ctx.fill(p);
    ctx.strokeStyle = line;
    ctx.lineWidth = 1;
    ctx.stroke(p);
    return p;
  };
  // Legs.
  ctx.strokeStyle = '#3a2314';
  ctx.lineWidth = 2.6;
  ctx.beginPath();
  for (const lx of [-6, 14]) {
    ctx.moveTo(lx, 30);
    ctx.lineTo(lx - 3, 50);
    ctx.lineTo(lx - 12, 55);
    ctx.moveTo(lx - 3, 50);
    ctx.lineTo(lx + 6, 57);
  }
  ctx.stroke();
  // Tail.
  for (const [i, c] of [['#4a2a18', 0], ['#6c3a1e', 1], ['#854a26', 2]].map((v) => [v[1], v[0]])) {
    shape(`M 30 ${4 + i * 6} C 62 ${2 + i * 9} 92 ${-6 + i * 13} ${116 - i * 5} ${-14 + i * 17} C ${100 - i * 4} ${4 + i * 14} 68 ${28 + i * 3} 28 ${24 + i * 2} Z`, c);
  }
  // Body, facing left.
  const body = shape('M -44 -22 C -20 -38 26 -22 46 6 C 38 30 8 40 -16 34 C -40 26 -54 2 -44 -22 Z',
    linear(ctx, 10, -30, -20, 38, ['#7c4827', '#a7713f', '#e8d3ae', '#f4e8cc']));
  ctx.save();
  ctx.clip(body);
  ctx.strokeStyle = 'rgba(90,50,24,0.55)';
  ctx.lineWidth = 0.8;
  for (let i = 0; i < 190; i++) {
    const px = between(r, -48, 46), py = between(r, -26, 38);
    ctx.beginPath();
    ctx.moveTo(px, py);
    ctx.quadraticCurveTo(px + 4, py + 1, px + 7, py + 4);
    ctx.stroke();
  }
  ctx.restore();
  // Under tail, red.
  shape('M 22 27 C 34 24 44 26 54 31 C 42 40 30 39 20 34 Z', '#a9402a');
  // Head.
  shape('M -52 -36 C -52 -58 -22 -62 -12 -42 C -8 -28 -22 -14 -38 -16 C -48 -18 -53 -26 -52 -36 Z',
    linear(ctx, -20, -60, -40, -14, ['#4d2a17', '#79482a', '#ead6b0']));
  shape('M -52 -40 C -60 -44 -68 -52 -73 -59 C -61 -56 -52 -52 -44 -47 Z', '#3a2a20');
  shape('M -51 -36 C -57 -37 -62 -41 -66 -44 C -58 -44 -52 -43 -48 -41 Z', '#8a6a48');
  ctx.fillStyle = '#f6ead0';
  ctx.beginPath();
  ctx.arc(-34, -40, 6, 0, TAU);
  ctx.fill();
  ctx.fillStyle = '#150b06';
  ctx.beginPath();
  ctx.arc(-35, -40, 4, 0, TAU);
  ctx.fill();
  ctx.fillStyle = '#fff';
  ctx.beginPath();
  ctx.arc(-33.6, -41.6, 1.3, 0, TAU);
  ctx.fill();
  // Wing with rows of feathers.
  for (let i = 0; i < 6; i++) {
    shape(`M ${-14 + i * 5} ${-8 + i * 5} C ${16 + i * 3} ${-14 + i * 5} ${44 + i * 4} ${-4 + i * 4} ${74 - i * 3} ${8 + i * 5} C ${40} ${8 + i * 5} ${8 + i * 2} ${8 + i * 4} ${-14 + i * 5} ${-8 + i * 5} Z`,
      i % 2 ? '#8d5a30' : '#5e3620', 'rgba(244,226,184,0.75)');
  }
  shape('M -20 -14 C 0 -26 24 -18 30 -4 C 14 6 -8 4 -20 -14 Z', '#6b3d22', 'rgba(244,226,184,0.7)');
  ctx.restore();
}

function butterfly(ctx, x, y) {
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(-0.35);
  for (const s of [-1, 1]) {
    ctx.save();
    ctx.scale(s, 1);
    const up = new Path2D('M 1 -2 C 10 -34 40 -34 34 -12 C 30 0 14 2 1 2 Z');
    const low = new Path2D('M 1 1 C 16 0 30 8 24 22 C 16 32 4 18 1 4 Z');
    ctx.fillStyle = '#d98a2b';
    ctx.fill(up);
    ctx.fillStyle = '#b5532a';
    ctx.fill(low);
    ctx.strokeStyle = '#2d180c';
    ctx.lineWidth = 2;
    ctx.stroke(up);
    ctx.stroke(low);
    ctx.fillStyle = '#f7e2ad';
    for (const [dx, dy] of [[24, -22], [28, -13], [18, 16]]) {
      ctx.beginPath();
      ctx.arc(dx, dy, 2.4, 0, TAU);
      ctx.fill();
    }
    ctx.restore();
  }
  ctx.fillStyle = '#2d180c';
  ctx.beginPath();
  ctx.ellipse(0, 2, 3, 15, 0, 0, TAU);
  ctx.fill();
  ctx.strokeStyle = '#2d180c';
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(0, -10);
  ctx.quadraticCurveTo(-6, -26, -13, -28);
  ctx.moveTo(0, -10);
  ctx.quadraticCurveTo(6, -26, 13, -28);
  ctx.stroke();
  ctx.restore();
}

function smallFlower(ctx, x, y, size, color, turn = 0) {
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(turn);
  ctx.fillStyle = color;
  for (let i = 0; i < 5; i++) {
    ctx.rotate(TAU / 5);
    ctx.beginPath();
    ctx.ellipse(size * 0.6, 0, size * 0.55, size * 0.38, 0, 0, TAU);
    ctx.fill();
  }
  ctx.fillStyle = '#f3d27a';
  ctx.beginPath();
  ctx.arc(0, 0, size * 0.28, 0, TAU);
  ctx.fill();
  ctx.restore();
}

// The gilded corner: dx, dy point from the corner into the field.
function spandrel(ctx, x, y, dx, dy, gold = GOLD) {
  ctx.save();
  ctx.translate(x, y);
  ctx.scale(dx, dy);
  const p = new Path2D('M 0 0 L 106 0 C 100 14 84 10 76 22 C 70 34 82 46 66 56 C 58 62 46 52 36 62 C 26 72 36 88 20 92 C 10 95 12 102 0 106 Z');
  ctx.fillStyle = gold;
  ctx.fill(p);
  ctx.strokeStyle = '#2a3f7a';
  ctx.lineWidth = 3;
  ctx.stroke(p);
  ctx.save();
  ctx.clip(p);
  ctx.strokeStyle = 'rgba(110,62,16,0.9)';
  ctx.lineWidth = 1.6;
  ctx.beginPath();
  ctx.moveTo(4, 92);
  ctx.bezierCurveTo(20, 44, 2, 30, 40, 30);
  ctx.bezierCurveTo(70, 30, 50, 4, 94, 6);
  ctx.moveTo(30, 33);
  ctx.bezierCurveTo(40, 46, 54, 40, 58, 30);
  ctx.moveTo(10, 62);
  ctx.bezierCurveTo(24, 66, 26, 54, 34, 50);
  ctx.stroke();
  ctx.restore();
  smallFlower(ctx, 34, 30, 12, '#2a4a8c');
  smallFlower(ctx, 72, 13, 7, '#a82f46', 0.4);
  smallFlower(ctx, 13, 70, 7, '#a82f46', 1.1);
  for (const [a, b] of [[56, 34], [20, 46], [50, 12], [12, 22], [86, 8], [8, 88]]) {
    smallFlower(ctx, a, b, 3.4, '#fdf0c4');
  }
  ctx.restore();
}

function borderBand(ctx, outer, width) {
  const inner = { x: outer.x + width, y: outer.y + width, w: outer.w - 2 * width, h: outer.h - 2 * width };
  ctx.fillStyle = '#24427c';
  ctx.fillRect(outer.x, outer.y, outer.w, outer.h);
  // A gold vine along the four sides, with small leaves and flowers.
  const side = (x0, y0, angle, length) => {
    ctx.save();
    ctx.translate(x0, y0);
    ctx.rotate(angle);
    const mid = width / 2;
    const step = 68;
    const count = Math.round((length - width) / step);
    const s = (length - width) / count;
    ctx.strokeStyle = GOLD;
    ctx.lineWidth = 1.8;
    ctx.beginPath();
    ctx.moveTo(mid, mid);
    for (let i = 0; i < count; i++) {
      const a = mid + i * s;
      ctx.quadraticCurveTo(a + s / 2, mid + (i % 2 ? 16 : -16), a + s, mid);
    }
    ctx.stroke();
    for (let i = 0; i < count; i++) {
      const a = mid + i * s + s / 2;
      const d = i % 2 ? 1 : -1;
      // Leaves curling off the vine.
      ctx.fillStyle = GOLD;
      for (const [off, turn] of [[-18, -0.7], [17, 0.6]]) {
        ctx.save();
        ctx.translate(a + off, mid + d * 6);
        ctx.rotate(turn * d);
        ctx.beginPath();
        ctx.moveTo(0, 0);
        ctx.quadraticCurveTo(6, d * 9, 15, d * 8);
        ctx.quadraticCurveTo(9, d * 1, 0, 0);
        ctx.fill();
        ctx.restore();
      }
      smallFlower(ctx, a, mid - d * 10, 7, i % 2 ? '#e9ddc0' : '#c9566a', i);
    }
    for (let i = 0; i <= count; i++) smallFlower(ctx, mid + i * s, mid, 4.5, '#d9b35c', i);
    ctx.restore();
  };
  side(outer.x, outer.y, 0, outer.w);
  side(outer.x + outer.w, outer.y, Math.PI / 2, outer.h);
  side(outer.x + outer.w, outer.y + outer.h, Math.PI, outer.w);
  side(outer.x, outer.y + outer.h, -Math.PI / 2, outer.h);
  const rule = (o, color, w) => {
    ctx.strokeStyle = color;
    ctx.lineWidth = w;
    ctx.strokeRect(outer.x - o, outer.y - o, outer.w + 2 * o, outer.h + 2 * o);
    ctx.strokeRect(inner.x + o, inner.y + o, inner.w - 2 * o, inner.h - 2 * o);
  };
  rule(2, GOLD, 4);
  rule(6, INK, 1.2);
  rule(10, GOLD, 2);
  rule(13, '#8e2f2c', 1.4);
}

function painting(ctx, field) {
  const { x, y, w, h } = field;
  ctx.save();
  ctx.beginPath();
  ctx.rect(x, y, w, h);
  ctx.clip();
  ctx.fillStyle = linear(ctx, x, y, x, y + h, ['#ead9b2', '#eedfba', '#e6d0a2']);
  ctx.fillRect(x, y, w, h);
  // Ground with tufts and little flowers.
  const r = rng(31);
  const ground = new Path2D(`M ${x} ${y + h} L ${x} ${y + h - 96} C ${x + 120} ${y + h - 140} ${x + 190} ${y + h - 70} ${x + 290} ${y + h - 104} C ${x + 380} ${y + h - 132} ${x + 420} ${y + h - 90} ${x + w} ${y + h - 112} L ${x + w} ${y + h} Z`);
  ctx.fillStyle = linear(ctx, x, y + h - 130, x, y + h, ['rgba(128,128,70,0.55)', 'rgba(178,150,92,0.2)']);
  ctx.fill(ground);
  ctx.lineWidth = 1.3;
  for (let i = 0; i < 70; i++) {
    const gx = between(r, x + 14, x + w - 14), gy = between(r, y + h - 96, y + h - 62);
    ctx.strokeStyle = r() > 0.5 ? '#4f6030' : '#6f7436';
    for (let j = -2; j <= 2; j++) {
      ctx.beginPath();
      ctx.moveTo(gx, gy);
      ctx.quadraticCurveTo(gx + j * 2, gy - 9, gx + j * 5, gy - 13 + Math.abs(j) * 2);
      ctx.stroke();
    }
    if (i % 9 === 0) smallFlower(ctx, gx + 8, gy - 16, 5, i % 2 ? '#3c58a0' : '#b8324c', i);
  }

  // Stems.
  stem(ctx, [[322, 830], [300, 700], [372, 640], [352, 530]], 13);
  stem(ctx, [[352, 532], [338, 470], [366, 450], [360, 414]], 8);
  stem(ctx, [[344, 590], [300, 520], [250, 440], [240, 318]], 7);
  stem(ctx, [[351, 540], [392, 440], [420, 330], [448, 258]], 6);
  stem(ctx, [[322, 728], [280, 690], [230, 690], [214, 646]], 6);
  stem(ctx, [[314, 772], [380, 700], [470, 690], [560, 650]], 8);
  stem(ctx, [[248, 392], [222, 366], [196, 372], [176, 346]], 3.5);
  stem(ctx, [[354, 505], [420, 500], [460, 420], [530, 392]], 4.5);
  stem(ctx, [[454, 446], [500, 462], [522, 488], [548, 494]], 2.5);
  stem(ctx, [[414, 340], [380, 296], [352, 280], [344, 244]], 3.5);

  // Leaves: base, angle, length, width.
  const leaves = [
    [348, 545, 3.45, 100, 30], [356, 520, -0.35, 112, 32], [352, 470, 3.9, 92, 27],
    [368, 438, -0.95, 94, 28], [300, 514, 2.6, 82, 24], [268, 450, 3.7, 78, 23],
    [262, 440, -0.5, 66, 19], [240, 370, 2.3, 68, 20], [242, 352, -0.85, 62, 18],
    [398, 418, 0.2, 72, 21], [418, 345, -2.45, 66, 19], [424, 330, -0.15, 74, 22],
    [344, 278, -2.6, 46, 14], [186, 352, 3.6, 44, 13], [330, 728, 2.95, 96, 28],
    [330, 690, -0.25, 92, 27], [262, 690, 2.2, 66, 20], [246, 688, -1.0, 56, 17],
    [334, 740, 0.45, 88, 26], [512, 668, -0.9, 58, 18], [538, 658, 0.6, 52, 16],
    [552, 653, -0.3, 40, 12], [318, 790, 3.6, 70, 22],
    [458, 440, -2.2, 46, 14], [470, 428, 0.45, 56, 17], [506, 398, -1.9, 42, 13],
    [510, 473, 0.95, 40, 12], [210, 356, -1.9, 40, 12], [396, 672, 2.3, 58, 18],
  ];
  leaves.forEach(([lx, ly, a, len, wd], i) => leaf(ctx, lx, ly, a, len, wd, 200 + i));

  bud(ctx, 448, 260, 40, 0.3, 41);
  bud(ctx, 534, 390, 30, 1.0, 47);
  bud(ctx, 552, 494, 22, 1.7, 49);
  bud(ctx, 176, 348, 30, -0.75, 43);
  bud(ctx, 344, 244, 27, -0.1, 45);
  rose(ctx, 236, 300, 66, 0.5, 51);
  rose(ctx, 214, 630, 58, 1.4, 53);
  rose(ctx, 364, 394, 108, 0.15, 57);
  nightingale(ctx, 450, 622);
  butterfly(ctx, 424, 184);
  ctx.restore();
}

// `before` chooses the listed differences and nothing else. The older page is
// the newer one with the listed regions taken from its own drawing, so not one
// pixel outside them can differ, not even by the rasteriser's rounding.
function folio(before) {
  const clean = drawFolio(false);
  if (!before) return clean;
  const worn = drawFolio(true);
  const ctx = clean.getContext('2d');
  for (const [x, y, w, h] of Object.values(FOLIO.regions)) ctx.drawImage(worn, x, y, w, h, x, y, w, h);
  return clean;
}

// `mark` false leaves out the flat dark mark of the newer page: seen across a
// room the painting must not show it.
function drawFolio(before, mark = true) {
  const { w, h, page, regions, hole } = FOLIO;
  const [c, ctx] = canvas(w, h);
  // Dark cloth under the page.
  ctx.fillStyle = '#1b2023';
  ctx.fillRect(0, 0, w, h);
  surface(ctx, 0, 0, w, h, { seed: 5, scale: 1.6, relief: 0.5, tone: 0.2 });

  const [leafCanvas, p] = canvas(w, h);
  p.fillStyle = '#d3b783';
  p.fillRect(page.x, page.y, page.w, page.h);
  // Zarafshan: flecks of gold on the margin.
  const r = rng(13);
  for (let i = 0; i < 2600; i++) {
    const fx = between(r, page.x, page.x + page.w), fy = between(r, page.y, page.y + page.h);
    p.fillStyle = r() > 0.4 ? 'rgba(164,116,32,0.75)' : 'rgba(250,224,140,0.85)';
    const s = between(r, 0.6, 2.1);
    p.fillRect(fx, fy, s * between(r, 0.8, 1.8), s);
  }
  const outer = { x: page.x + 46, y: page.y + 50, w: page.w - 92, h: page.h - 100 };
  borderBand(p, outer, 52);
  const field = { x: outer.x + 68, y: outer.y + 68, w: outer.w - 136, h: outer.h - 136 };
  p.fillStyle = '#e8d6ae';
  p.fillRect(field.x - 1, field.y - 1, field.w + 2, field.h + 2);
  painting(p, field);
  spandrel(p, field.x, field.y, 1, 1);
  // rg_gold: only this corner's gold changes, in tone alone.
  spandrel(p, field.x + field.w, field.y, -1, 1, before ? '#8a7449' : GOLD);
  spandrel(p, field.x, field.y + field.h, 1, -1);
  spandrel(p, field.x + field.w, field.y + field.h, -1, -1);
  p.strokeStyle = '#8e2f2c';
  p.lineWidth = 1.6;
  p.strokeRect(field.x, field.y, field.w, field.h);

  // The signature, in its own cartouche at the foot.
  const sx = w / 2, sy = field.y + field.h - 28;
  const cartouche = new Path2D(`M ${sx - 96} ${sy} q 12 -26 34 -24 l 124 0 q 22 -2 34 24 q -12 26 -34 24 l -124 0 q -22 2 -34 -24 Z`);
  p.fillStyle = '#f0e3c0';
  p.fill(cartouche);
  p.strokeStyle = GOLD;
  p.lineWidth = 3;
  p.stroke(cartouche);
  text(p, 'رقم: فرهمند', sx, sy + 9, 29, 'Gulzar', '#120c09');

  // Age: browned edges and a few pale foxing spots.
  p.save();
  const age = p.createRadialGradient(w / 2, h / 2, 260, w / 2, h / 2, 640);
  age.addColorStop(0, 'rgba(120,80,30,0)');
  age.addColorStop(1, 'rgba(110,68,24,0.32)');
  p.globalCompositeOperation = 'source-atop';
  p.fillStyle = age;
  p.fillRect(0, 0, w, h);
  p.restore();

  // rg_stain: brown water with a darker tide line.
  if (before) {
    const [x0, y0, sw, sh] = regions.rg_stain;
    const edge = fbm(91, 4), blot = fbm(92, 4);
    pixels(p, x0, y0, sw, sh, (px, py, d, k) => {
      const dx = (px - 364) / 72, dy = (py - 484) / 62;
      const dist = Math.hypot(dx, dy) * 1.04 + edge(px / 30, py / 30) * 0.42;
      if (dist >= 1) return;
      const rim = Math.exp(-Math.pow((dist - 0.9) / 0.06, 2));
      const a = Math.min(0.9, 0.5 + blot(px / 26, py / 26) * 0.22 + rim * 0.34) * Math.min(1, (1 - dist) / 0.04);
      d[k] *= 1 - a * (1 - 0.55);
      d[k + 1] *= 1 - a * (1 - 0.36);
      d[k + 2] *= 1 - a * (1 - 0.18);
    });
  }

  // rg_border in the print: the outline and dark tone, flat on the paper.
  const grain = holeShape(hole);
  if (!before && mark) {
    p.fillStyle = '#1d130d';
    p.fill(grain);
  }

  // Paper fibres and the light, the same in both pictures.
  surface(p, page.x, page.y, page.w, page.h, { seed: 21, scaleX: 3.2, scaleY: 2.2, relief: 0.1, tone: 0.07 });
  rightLight(p, w, h, 0.17);

  if (before) wormhole(p, hole, grain);
  if (before) tearFlaps(p, page);

  // The sheet and its shadow on the cloth; the tear is cut out of it.
  const sheet = new Path2D();
  sheet.moveTo(page.x, page.y);
  if (before) {
    for (const [tx, ty] of TEAR) sheet.lineTo(tx, ty);
  }
  sheet.lineTo(page.x + page.w, page.y);
  sheet.lineTo(page.x + page.w, page.y + page.h);
  sheet.lineTo(page.x, page.y + page.h);
  sheet.closePath();
  cast(ctx, sheet, '#8a7450', -9, 6, 12, 0.6);
  ctx.save();
  ctx.clip(sheet);
  ctx.drawImage(leafCanvas, 0, 0);
  ctx.restore();
  return c;
}

// The torn line, from the top edge down and back.
const TEAR = [[432, 23], [437, 34], [435, 42], [441, 52], [439, 61], [443, 70], [444, 60], [447, 50], [445, 40], [450, 31], [452, 23]];

// Both sides of the tear curl up: the light catches them, and they throw
// shadow to the left.
function tearFlaps(p, page) {
  const top = page.y;
  p.save();
  p.filter = 'blur(2.5px)';
  p.fillStyle = 'rgba(30,18,6,0.62)';
  p.fill(poly([[432, top], [413, top + 6], [420, 44], [441, 70], [439, 52], [435, 40]]));
  p.fill(poly([[443, 70], [434, 52], [439, 40], [446, 48]]));
  p.restore();
  const left = poly([[432, top], [437, 34], [435, 42], [441, 52], [439, 61], [443, 70], [427, 45], [423, 26], [422, top]]);
  p.fillStyle = linear(p, 422, 0, 442, 0, ['#c2a672', '#97794a']);
  p.fill(left);
  const right = poly([[452, top], [450, 31], [445, 40], [447, 50], [444, 60], [443, 70], [455, 48], [460, 28], [462, top]]);
  p.fillStyle = linear(p, 446, 0, 466, 0, ['#ecd9a9', '#cfb27c']);
  p.fill(right);
  p.strokeStyle = 'rgba(255,244,216,0.8)';
  p.lineWidth = 1.4;
  p.beginPath();
  TEAR.forEach(([x, y], i) => (i ? p.lineTo(x, y) : p.moveTo(x, y)));
  p.stroke();
}

// A rice grain.
function holeShape({ x, y, rx, ry, angle }) {
  const p = new Path2D();
  p.ellipse(x, y, rx, ry, angle, 0, TAU);
  return p;
}

// A real hole, lit from the right: its right wall is in shadow, and the far
// (left) wall faces the light.
function wormhole(p, hole, shape) {
  const { x, y, rx, ry, angle } = hole;
  p.save();
  p.fillStyle = '#1d130d';
  p.fill(shape);
  p.clip(shape);
  p.filter = 'blur(2px)';
  p.fillStyle = '#030100';
  p.beginPath();
  p.ellipse(x + rx * 0.55, y, rx * 0.8, ry * 1.02, angle, 0, TAU);
  p.fill();
  p.restore();
  p.save();
  p.lineCap = 'round';
  // The lit wall and lip on the left edge.
  p.strokeStyle = '#f7e6bc';
  p.lineWidth = 3.6;
  p.beginPath();
  p.ellipse(x + 0.6, y, rx - 0.4, ry - 0.6, angle, Math.PI * 0.66, Math.PI * 1.34);
  p.stroke();
  // The right edge throws its shadow inward and is dark on the lip.
  p.strokeStyle = 'rgba(8,8,22,0.9)';
  p.lineWidth = 3.4;
  p.beginPath();
  p.ellipse(x, y, rx + 0.4, ry, angle, -Math.PI * 0.4, Math.PI * 0.4);
  p.stroke();
  p.restore();
}
