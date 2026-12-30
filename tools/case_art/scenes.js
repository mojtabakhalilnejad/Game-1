// The empty frame, the tile and the camera still.
'use strict';
var DRAW = window.DRAW || (window.DRAW = {});

DRAW.photo_before = () => folio(true);
DRAW.photo_after = () => folio(false);

function screw(ctx, x, y) {
  const disc = new Path2D();
  disc.arc(x, y, 11, 0, TAU);
  cast(ctx, disc, '#7c6436', -4, 3, 5, 0.6);
  ctx.fillStyle = linear(ctx, x + 10, y - 8, x - 10, y + 8, ['#f3dda0', '#a9864a', '#57431f']);
  ctx.fill(disc);
  ctx.strokeStyle = '#3a2b12';
  ctx.lineWidth = 1.2;
  ctx.stroke(disc);
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(0.6);
  ctx.fillStyle = '#2a1d0a';
  ctx.fillRect(-8, -2, 16, 3.6);
  ctx.fillStyle = 'rgba(255,232,170,0.7)';
  ctx.fillRect(-8, 1.6, 16, 1.2);
  ctx.restore();
}

DRAW.empty_frame = () => {
  const W = 960, H = 720;
  const [c, ctx] = canvas(W, H);
  // Plaster wall.
  ctx.fillStyle = '#9c8a72';
  ctx.fillRect(0, 0, W, H);
  surface(ctx, 0, 0, W, H, { seed: 101, scale: 3.4, relief: 0.2, tone: 0.11, blotch: 150 });

  const f = { x: 236, y: 38, w: 488, h: 644 }, band = 66;
  cast(ctx, poly([[f.x, f.y], [f.x + f.w, f.y], [f.x + f.w, f.y + f.h], [f.x, f.y + f.h]]), '#3b2415', -30, 18, 34, 0.62);

  // Four mitred rails.
  const [wc, w] = canvas(W, H);
  const rails = [
    { shape: [[f.x, f.y], [f.x + f.w, f.y], [f.x + f.w - band, f.y + band], [f.x + band, f.y + band]], vertical: false, seed: 111, light: 0.02 },
    { shape: [[f.x, f.y + f.h], [f.x + f.w, f.y + f.h], [f.x + f.w - band, f.y + f.h - band], [f.x + band, f.y + f.h - band]], vertical: false, seed: 113, light: -0.12 },
    { shape: [[f.x, f.y], [f.x + band, f.y + band], [f.x + band, f.y + f.h - band], [f.x, f.y + f.h]], vertical: true, seed: 117, light: -0.2 },
    { shape: [[f.x + f.w, f.y], [f.x + f.w - band, f.y + band], [f.x + f.w - band, f.y + f.h - band], [f.x + f.w, f.y + f.h]], vertical: true, seed: 119, light: 0.14 },
  ];
  for (const rail of rails) {
    wood(w, f.x, f.y, f.w, f.h, rail.seed, [122, 72, 36], rail.vertical);
    ctx.save();
    ctx.clip(poly(rail.shape));
    ctx.drawImage(wc, 0, 0);
    ctx.fillStyle = rail.light > 0 ? `rgba(255,216,160,${rail.light})` : `rgba(10,4,0,${-rail.light})`;
    ctx.fillRect(0, 0, W, H);
    ctx.restore();
    ctx.strokeStyle = 'rgba(25,10,2,0.75)';
    ctx.lineWidth = 1.4;
    ctx.stroke(poly(rail.shape));
  }
  // Mouldings: a bead outside and a step inside, lit from the right.
  const moulding = (inset, width) => {
    const a = f.x + inset, b = f.y + inset, cw = f.w - 2 * inset, ch = f.h - 2 * inset;
    const side = (pts, color) => {
      ctx.fillStyle = color;
      ctx.fill(poly(pts));
    };
    side([[a, b], [a + cw, b], [a + cw - width, b + width], [a + width, b + width]], 'rgba(255,214,160,0.22)');
    side([[a, b + ch], [a + cw, b + ch], [a + cw - width, b + ch - width], [a + width, b + ch - width]], 'rgba(20,8,0,0.45)');
    side([[a, b], [a + width, b + width], [a + width, b + ch - width], [a, b + ch]], 'rgba(20,8,0,0.38)');
    side([[a + cw, b], [a + cw - width, b + width], [a + cw - width, b + ch - width], [a + cw, b + ch]], 'rgba(255,220,170,0.34)');
  };
  moulding(0, 9);
  moulding(12, 6);
  moulding(band - 14, 14);

  // Backing board behind whole glass.
  const g = { x: f.x + band, y: f.y + band, w: f.w - 2 * band, h: f.h - 2 * band };
  ctx.fillStyle = '#8f7350';
  ctx.fillRect(g.x, g.y, g.w, g.h);
  surface(ctx, g.x, g.y, g.w, g.h, { seed: 131, scaleX: 4, scaleY: 1.8, relief: 0.2, tone: 0.1, blotch: 60 });
  // Where the 32 by 45 page lay: the board kept its colour.
  const ph = 432, pw = Math.round((ph * 32) / 45);
  const px = Math.round(g.x + (g.w - pw) / 2), py = Math.round(g.y + (g.h - ph) / 2);
  ctx.fillStyle = 'rgba(232,206,160,0.42)';
  ctx.fillRect(px, py, pw, ph);
  ctx.strokeStyle = 'rgba(70,46,22,0.5)';
  ctx.lineWidth = 2;
  ctx.strokeRect(px - 1, py - 1, pw + 2, ph + 2);
  // The rail's shadow on the board, and the glass.
  ctx.save();
  ctx.beginPath();
  ctx.rect(g.x, g.y, g.w, g.h);
  ctx.clip();
  ctx.fillStyle = linear(ctx, g.x + g.w, 0, g.x + g.w - 34, 0, ['rgba(20,10,0,0.55)', 'rgba(20,10,0,0)']);
  ctx.fillRect(g.x, g.y, g.w, g.h);
  ctx.fillStyle = linear(ctx, 0, g.y, 0, g.y + 24, ['rgba(20,10,0,0.45)', 'rgba(20,10,0,0)']);
  ctx.fillRect(g.x, g.y, g.w, 24);
  const sheen = ctx.createLinearGradient(g.x, g.y + g.h, g.x + g.w, g.y + g.h * 0.45);
  for (const [at, alpha] of [[0, 0], [0.36, 0], [0.5, 0.1], [0.62, 0.02], [0.72, 0.13], [0.9, 0], [1, 0]]) {
    sheen.addColorStop(at, `rgba(214,232,240,${alpha})`);
  }
  ctx.fillStyle = sheen;
  ctx.fillRect(g.x, g.y, g.w, g.h);
  ctx.restore();

  const inset = 31;
  screw(ctx, f.x + inset, f.y + inset);
  screw(ctx, f.x + f.w - inset, f.y + inset);
  screw(ctx, f.x + inset, f.y + f.h - inset);
  screw(ctx, f.x + f.w - inset, f.y + f.h - inset);
  rightLight(ctx, W, H, 0.3);
  return c;
};

// The painting in its frame on the museum wall, seen from across the room, as it
// was before that night. The frame is the empty one with the page in its place.
DRAW.painting_wall = () => {
  const W = 960, H = 720;
  const [c, ctx] = canvas(W, H);
  // Deep green plaster above a wooden dado, and a tiled floor.
  ctx.fillStyle = '#4d6459';
  ctx.fillRect(0, 0, W, H);
  surface(ctx, 0, 0, W, H, { seed: 201, scale: 4, relief: 0.1, tone: 0.07, blotch: 170 });
  wood(ctx, 0, 530, W, 112, 203, [96, 58, 32]);
  ctx.fillStyle = 'rgba(255,220,170,0.3)';
  ctx.fillRect(0, 530, W, 7);
  ctx.fillStyle = 'rgba(15,6,0,0.5)';
  ctx.fillRect(0, 537, W, 7);
  ctx.fillStyle = '#8a6a50';
  ctx.fillRect(0, 642, W, H - 642);
  ctx.strokeStyle = 'rgba(40,22,12,0.55)';
  ctx.lineWidth = 2;
  for (let x = -480; x <= 1440; x += 120) {
    ctx.beginPath();
    ctx.moveTo(480 + (x - 480) * 0.72, 642);
    ctx.lineTo(x, H);
    ctx.stroke();
  }
  ctx.fillStyle = 'rgba(20,8,0,0.45)';
  ctx.fillRect(0, 636, W, 8);

  // A warm lamp above the picture.
  const lamp = ctx.createRadialGradient(480, 30, 20, 480, 210, 380);
  lamp.addColorStop(0, 'rgba(255,226,170,0.42)');
  lamp.addColorStop(1, 'rgba(255,226,170,0)');
  ctx.fillStyle = lamp;
  ctx.fillRect(0, 0, W, 530);

  // Frame and page, at the proportions of the empty frame (32 by 45).
  const [fc, f] = canvas(488, 644);
  f.drawImage(DRAW.empty_frame(), 236, 38, 488, 644, 0, 0, 488, 644);
  const page = drawFolio(false, false), p = FOLIO.page;
  f.drawImage(page, p.x, p.y, p.w, p.h, 91, 106, 307, 432);
  const w = 318, h = Math.round((w * 644) / 488), x = 480 - w / 2, y = 70;
  cast(ctx, poly([[x, y], [x + w, y], [x + w, y + h], [x, y + h]]), '#3b2415', -20, 14, 26, 0.6);
  ctx.drawImage(fc, x, y, w, h);
  // The lamp itself.
  ctx.fillStyle = '#b08a44';
  ctx.fillRect(476, 24, 8, 30);
  const hood = new Path2D();
  hood.roundRect(410, 40, 140, 18, 9);
  cast(ctx, hood, linear(ctx, 0, 40, 0, 58, ['#f0d695', '#9a7433']), -8, 8, 10, 0.5);

  // Two posts and a red rope keep visitors at a distance.
  ctx.lineCap = 'round';
  ctx.strokeStyle = '#7d1f28';
  ctx.lineWidth = 11;
  ctx.beginPath();
  ctx.moveTo(196, 556);
  ctx.quadraticCurveTo(480, 652, 764, 556);
  ctx.stroke();
  for (const px of [196, 764]) {
    ctx.fillStyle = 'rgba(10,4,0,0.45)';
    ctx.beginPath();
    ctx.ellipse(px - 14, 688, 46, 9, 0, 0, TAU);
    ctx.fill();
    ctx.fillStyle = linear(ctx, px - 30, 0, px + 30, 0, ['#5c4620', '#c6a35c', '#f3dda0']);
    ctx.fillRect(px - 7, 552, 14, 132);
    ctx.beginPath();
    ctx.ellipse(px, 686, 34, 10, 0, 0, TAU);
    ctx.fill();
    ctx.beginPath();
    ctx.arc(px, 548, 14, 0, TAU);
    ctx.fill();
  }
  rightLight(ctx, W, H, 0.2);
  return c;
};

// An eight-pointed star.
function star(ctx, x, y, radius, fill, inner = 0.72) {
  const pts = [];
  for (let i = 0; i < 16; i++) {
    const a = (i * TAU) / 16, d = i % 2 ? radius * inner : radius;
    pts.push([x + Math.cos(a) * d, y + Math.sin(a) * d]);
  }
  ctx.fillStyle = fill;
  ctx.fill(poly(pts));
}

function bricks(ctx, W, H, seed, base, mortar) {
  const r = rng(seed);
  ctx.fillStyle = mortar;
  ctx.fillRect(0, 0, W, H);
  const bw = 92, bh = 34;
  for (let row = 0; row * bh < H; row++) {
    for (let x = row % 2 ? -bw / 2 : 0; x < W; x += bw) {
      const m = between(r, 0.82, 1.14);
      ctx.fillStyle = `rgb(${base[0] * m},${base[1] * m},${base[2] * m})`;
      ctx.fillRect(x + 2, row * bh + 2, bw - 5, bh - 5);
      ctx.fillStyle = 'rgba(30,14,6,0.4)';
      ctx.fillRect(x + 2, row * bh + bh - 5, bw - 5, 2);
      ctx.fillStyle = 'rgba(30,14,6,0.3)';
      ctx.fillRect(x + 2, row * bh + 2, 2, bh - 5);
    }
  }
  surface(ctx, 0, 0, W, H, { seed, scale: 2.4, relief: 0.32, tone: 0.12, blotch: 70 });
}

DRAW.tile = (words) => {
  const W = 800, H = 600;
  const [c, ctx] = canvas(W, H);
  bricks(ctx, W, H, 141, [168, 112, 74], '#c3ad8b');

  // The head of the wooden door below the tile.
  const arch = new Path2D('M 160 600 L 160 590 C 190 520 300 496 400 474 C 500 496 610 520 640 590 L 640 600 Z');
  cast(ctx, arch, '#2b1a0e', -12, -2, 14, 0.6);
  const [wc, w] = canvas(W, H);
  wood(w, 0, 470, W, 130, 151, [88, 52, 28], true);
  ctx.save();
  ctx.clip(arch);
  ctx.drawImage(wc, 0, 0);
  ctx.strokeStyle = 'rgba(20,8,0,0.7)';
  ctx.lineWidth = 3;
  for (let x = 200; x < 640; x += 50) {
    ctx.beginPath();
    ctx.moveTo(x, 470);
    ctx.lineTo(x, 600);
    ctx.stroke();
  }
  ctx.restore();
  ctx.strokeStyle = '#d0b389';
  ctx.lineWidth = 10;
  ctx.stroke(arch);

  const T = { x: 60, y: 34, w: 680, h: 420 };
  cast(ctx, poly([[T.x - 10, T.y - 10], [T.x + T.w + 10, T.y - 10], [T.x + T.w + 10, T.y + T.h + 10], [T.x - 10, T.y + T.h + 10]]), '#d8c49a', -18, 12, 18, 0.62);

  const [tc, t] = canvas(W, H);
  t.fillStyle = '#153f86';
  t.fillRect(T.x, T.y, T.w, T.h);
  // Border: turquoise band with alternating stars and dots.
  t.strokeStyle = '#2b9c9a';
  t.lineWidth = 38;
  t.strokeRect(T.x + 19, T.y + 19, T.w - 38, T.h - 38);
  const bead = (x, y, i) => {
    if (i % 2) {
      star(t, x, y, 9, '#e6b84a', 0.5);
    } else {
      star(t, x, y, 16, '#f1ead6', 0.7);
      star(t, x, y, 8, '#153f86', 0.7);
    }
  };
  for (let i = 0; i <= 20; i++) {
    bead(T.x + 19 + (i * (T.w - 38)) / 20, T.y + 19, i);
    bead(T.x + 19 + (i * (T.w - 38)) / 20, T.y + T.h - 19, i);
  }
  for (let i = 1; i < 12; i++) {
    bead(T.x + 19, T.y + 19 + (i * (T.h - 38)) / 12, i);
    bead(T.x + T.w - 19, T.y + 19 + (i * (T.h - 38)) / 12, i);
  }
  t.lineWidth = 4;
  t.strokeStyle = '#f1ead6';
  t.strokeRect(T.x + 42, T.y + 42, T.w - 84, T.h - 84);
  t.lineWidth = 2;
  t.strokeStyle = '#e6b84a';
  t.strokeRect(T.x + 50, T.y + 50, T.w - 100, T.h - 100);
  // Scrolls with blossoms in the corners and beside the year.
  for (const [cx, cy, dx, dy] of [[118, 92, 1, 1], [682, 92, -1, 1], [118, 396, 1, -1], [682, 396, -1, -1]]) {
    t.strokeStyle = '#3db8ac';
    t.lineWidth = 3;
    t.beginPath();
    t.moveTo(cx - 20 * dx, cy + 46 * dy);
    t.bezierCurveTo(cx + 6 * dx, cy + 20 * dy, cx - 6 * dx, cy - 6 * dy, cx + 22 * dx, cy - 6 * dy);
    t.bezierCurveTo(cx + 46 * dx, cy - 6 * dy, cx + 40 * dx, cy + 20 * dy, cx + 66 * dx, cy - 14 * dy);
    t.stroke();
    smallFlower(t, cx, cy, 16, '#f1ead6', 0.3);
    smallFlower(t, cx + 42 * dx, cy + 8 * dy, 8, '#d5637a', 1);
  }
  for (const [cx, dx] of [[186, 1], [614, -1]]) {
    smallFlower(t, cx, 356, 24, '#f1ead6', 0.2);
    for (const a of [-2.3, -0.8, 0.8, 2.3]) leaf(t, cx + Math.cos(a) * 24, 356 + Math.sin(a) * 24, a, 34, 9, 160 + a * 10, false);
  }

  const comma = words.tileAll.indexOf('،') + 1;
  const first = words.tileAll.slice(0, comma);
  const rest = words.tileAll.slice(comma).trim();
  const last = rest.lastIndexOf(' ');
  const second = rest.slice(0, last), year = rest.slice(last + 1);
  const letter = (value, y, size, color) => {
    text(t, value, 396, y + 3, size, 'Lalezar', 'rgba(4,14,40,0.75)');
    text(t, value, 400, y, size, 'Lalezar', color);
  };
  letter(first, 160, 72, '#fbf6e6');
  letter(second, 238, 52, '#fbf6e6');
  letter(year, 392, 164, '#ffd368');

  // Glaze: uneven cobalt, crazing, and the seams of the square tiles.
  surface(t, T.x, T.y, T.w, T.h, { seed: 171, scale: 34, relief: 0.35, tone: 0.16, blotch: 46 });
  const r = rng(173);
  t.lineWidth = 0.6;
  for (let i = 0; i < 150; i++) {
    let x = between(r, T.x, T.x + T.w), y = between(r, T.y, T.y + T.h);
    t.strokeStyle = r() > 0.5 ? 'rgba(235,240,255,0.16)' : 'rgba(0,6,30,0.26)';
    t.beginPath();
    t.moveTo(x, y);
    for (let j = 0; j < 4; j++) {
      x += between(r, -13, 13);
      y += between(r, -13, 13);
      t.lineTo(x, y);
    }
    t.stroke();
  }
  // Seams run between the lines of lettering, never through a digit's middle.
  const xs = [T.x, T.x + 86, T.x + 256, T.x + 424, T.x + 594, T.x + T.w];
  const ys = [T.y, T.y + 56, T.y + 222, T.y + T.h - 32, T.y + T.h];
  t.lineWidth = 2;
  for (const x of xs.slice(1, -1)) {
    t.fillStyle = 'rgba(12,16,32,0.55)';
    t.fillRect(x - 1, T.y, 2, T.h);
    t.fillStyle = 'rgba(255,255,255,0.22)';
    t.fillRect(x + 1, T.y, 1.4, T.h);
  }
  for (const y of ys.slice(1, -1)) {
    t.fillStyle = 'rgba(12,16,32,0.55)';
    t.fillRect(T.x, y - 1, T.w, 2);
    t.fillStyle = 'rgba(255,255,255,0.18)';
    t.fillRect(T.x, y + 1, T.w, 1.4);
  }
  // Highlights of the glaze toward the light.
  t.save();
  t.globalCompositeOperation = 'screen';
  for (let i = 0; i < xs.length - 1; i++) {
    for (let j = 0; j < ys.length - 1; j++) {
      const gx = xs[i + 1] - between(r, 12, 34), gy = ys[j] + between(r, 10, 26);
      const g = t.createRadialGradient(gx, gy, 0, gx, gy, between(r, 26, 58));
      g.addColorStop(0, 'rgba(170,205,255,0.24)');
      g.addColorStop(1, 'rgba(170,205,255,0)');
      t.fillStyle = g;
      t.fillRect(xs[i], ys[j], xs[i + 1] - xs[i], ys[j + 1] - ys[j]);
    }
  }
  t.restore();
  ctx.drawImage(tc, 0, 0);
  ctx.strokeStyle = '#b99c6a';
  ctx.lineWidth = 6;
  ctx.strokeRect(T.x - 4, T.y - 4, T.w + 8, T.h + 8);
  rightLight(ctx, W, H, 0.24);
  return c;
};

DRAW.camera_still = (words) => {
  const W = 960, H = 720;
  const [c, ctx] = canvas(W, H);
  // Seen from across the alley, by the camera's own faint light.
  bricks(ctx, W, H, 181, [142, 136, 128], '#5c5a58');
  ctx.fillStyle = '#343434';
  ctx.fill(poly([[0, 618], [W, 596], [W, H], [0, H]]));
  surface(ctx, 0, 596, W, H - 596, { seed: 183, scale: 5, relief: 0.5, tone: 0.25 });
  // Arched doorway, dark inside, one leaf open inward.
  ctx.save();
  ctx.translate(-150, 0);
  const door = new Path2D('M 318 622 L 318 250 C 318 172 396 128 480 112 C 564 128 642 172 642 250 L 642 610 Z');
  ctx.strokeStyle = '#8f8a82';
  ctx.lineWidth = 34;
  ctx.stroke(door);
  ctx.fillStyle = '#0b0b0c';
  ctx.fill(door);
  const [wc, w] = canvas(W, H);
  wood(w, 318, 100, 140, 540, 187, [112, 104, 96], true);
  ctx.save();
  ctx.clip(door);
  ctx.clip(poly([[318, 100], [414, 176], [414, 590], [318, 624]]));
  ctx.drawImage(wc, 0, 0);
  ctx.strokeStyle = 'rgba(0,0,0,0.7)';
  ctx.lineWidth = 5;
  for (const [y0, y1] of [[240, 372], [400, 560]]) ctx.strokeRect(336, y0, 58, y1 - y0);
  ctx.restore();
  // A tile panel over the door, too dim and soft to read: no lettering.
  ctx.save();
  ctx.filter = 'blur(2px)';
  ctx.fillStyle = '#62666a';
  ctx.fillRect(402, 34, 156, 62);
  ctx.strokeStyle = '#8a8f92';
  ctx.lineWidth = 3;
  ctx.strokeRect(408, 40, 144, 50);
  ctx.restore();
  // Step.
  ctx.fillStyle = '#77736d';
  ctx.fill(poly([[296, 612], [664, 604], [672, 634], [288, 644]]));
  ctx.restore();

  // A figure with no features, mid step, coming out; in front of the wall on
  // the right so that the case reads against it.
  const soft = (blur, draw) => {
    ctx.save();
    ctx.filter = `blur(${blur}px)`;
    draw();
    ctx.restore();
  };
  soft(16, () => {
    ctx.fillStyle = 'rgba(0,0,0,0.6)';
    ctx.beginPath();
    ctx.ellipse(670, 652, 180, 22, -0.03, 0, TAU);
    ctx.fill();
  });
  const figure = (dx, alpha) => soft(3.2, () => {
    ctx.translate(598 + dx, 646);
    ctx.scale(1.08, 1.08);
    ctx.translate(-540, -646);
    ctx.fillStyle = `rgba(12,12,14,${alpha})`;
    ctx.strokeStyle = `rgba(12,12,14,${alpha})`;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    // Legs.
    ctx.lineWidth = 40;
    ctx.beginPath();
    ctx.moveTo(534, 440);
    ctx.lineTo(505, 540);
    ctx.lineTo(486, 640);
    ctx.moveTo(548, 440);
    ctx.lineTo(580, 535);
    ctx.lineTo(592, 626);
    ctx.stroke();
    // Body and head.
    ctx.fill(new Path2D('M 498 292 C 505 258 580 256 590 294 C 598 340 578 400 574 462 L 510 464 C 512 400 492 340 498 292 Z'));
    ctx.beginPath();
    ctx.ellipse(540, 224, 33, 39, -0.08, 0, TAU);
    ctx.fill();
    ctx.lineWidth = 26;
    ctx.beginPath();
    ctx.moveTo(540, 250);
    ctx.lineTo(542, 278);
    // The far arm.
    ctx.moveTo(505, 290);
    ctx.lineTo(480, 366);
    ctx.lineTo(474, 430);
    ctx.stroke();
  });
  figure(-13, 0.22);
  figure(0, 0.97);
  // The flat case, far larger than the page, and the arm that holds it.
  soft(1.6, () => {
    ctx.save();
    ctx.translate(748, 450);
    ctx.rotate(-0.06);
    const flat = new Path2D();
    flat.roundRect(-104, -78, 208, 156, 16);
    cast(ctx, flat, linear(ctx, -104, 0, 104, 0, ['#232325', '#3b3b3e']), -14, 7, 14, 0.7);
    ctx.strokeStyle = 'rgba(200,198,192,0.75)';
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(-92, -77);
    ctx.lineTo(90, -77);
    ctx.quadraticCurveTo(103, -76, 103, -62);
    ctx.lineTo(103, 66);
    ctx.stroke();
    // Zip and handle.
    ctx.strokeStyle = 'rgba(12,12,14,0.9)';
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(-102, -52);
    ctx.lineTo(102, -52);
    ctx.stroke();
    ctx.lineWidth = 9;
    ctx.beginPath();
    ctx.moveTo(-30, -78);
    ctx.bezierCurveTo(-26, -110, 24, -110, 28, -78);
    ctx.stroke();
    ctx.restore();
  });
  soft(2.4, () => {
    ctx.strokeStyle = '#0c0c0e';
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    ctx.lineWidth = 28;
    ctx.beginPath();
    ctx.moveTo(636, 262);
    ctx.lineTo(712, 310);
    ctx.lineTo(743, 344);
    ctx.stroke();
  });

  // Faint light from beside the lens, a soft picture, sensor noise.
  const glow = ctx.createRadialGradient(660, 390, 100, 540, 390, 660);
  glow.addColorStop(0, 'rgba(0,0,0,0)');
  glow.addColorStop(0.55, 'rgba(0,0,0,0.3)');
  glow.addColorStop(1, 'rgba(0,0,0,0.86)');
  ctx.fillStyle = glow;
  ctx.fillRect(0, 0, W, H);
  const [sc, s] = canvas(W, H);
  s.filter = 'blur(1.3px)';
  s.drawImage(c, 0, 0);
  const r = rng(191);
  const grain = new Float32Array((W / 2) * (H / 2)).map(() => r() - 0.5);
  pixels(s, 0, 0, W, H, (x, y, d, k) => {
    const n = grain[(y >> 1) * (W / 2) + (x >> 1)] * 17;
    const line = y % 4 < 2 ? 1 : 0.93;
    const v = ((0.3 * d[k] + 0.6 * d[k + 1] + 0.1 * d[k + 2]) * 1.04 + 5 + n) * line;
    d[k] = v * 0.9;
    d[k + 1] = v;
    d[k + 2] = v * 0.97;
    d[k + 3] = 255;
  });
  // The stamp the recorder burns into the frame.
  s.fillStyle = 'rgba(0,0,0,0.72)';
  s.fillRect(18, 648, 424, 56);
  text(s, `${words.stampDay} ${words.stampTime}`, 230, 687, 33, 'Vazirmatn', '#f2f4ee', 'center', 500);
  return sc;
};
