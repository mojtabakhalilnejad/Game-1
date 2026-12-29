// The receipt, the courier slip and the note on the old backing.
'use strict';

// A table top under a paper.
function table(ctx, W, H, seed, base) {
  wood(ctx, 0, 0, W, H, seed, base, true);
  surface(ctx, 0, 0, W, H, { seed, scale: 3, relief: 0.12, tone: 0.12 });
}

// Lays a finished sheet on the table, slightly turned, with its shadow.
function lay(ctx, sheet, shape, turn, W, H) {
  const [c, s] = canvas(sheet.width, sheet.height);
  s.save();
  s.clip(shape);
  s.drawImage(sheet, 0, 0);
  s.restore();
  ctx.save();
  ctx.translate(W / 2, H / 2);
  ctx.rotate(turn);
  ctx.translate(-W / 2, -H / 2);
  cast(ctx, shape, '#777', -13, 9, 20, 0.62);
  ctx.drawImage(c, 0, 0);
  ctx.restore();
}

function dashes(s, x0, x1, y, color = 'rgba(40,36,44,0.6)') {
  s.strokeStyle = color;
  s.lineWidth = 2;
  s.setLineDash([9, 7]);
  s.beginPath();
  s.moveTo(x0, y);
  s.lineTo(x1, y);
  s.stroke();
  s.setLineDash([]);
}

DRAW.receipt = (words) => {
  const W = 600, H = 900;
  const [c, ctx] = canvas(W, H);
  table(ctx, W, H, 201, [70, 42, 26]);
  const [pc, p] = canvas(W, H);
  const left = 58, right = 542, top = 40, bottom = 856;
  p.fillStyle = '#ece8dc';
  p.fillRect(left, top, right - left, bottom - top);
  const ink = '#24222b';
  text(p, words.cafe, 300, 142, 62, 'Lalezar', ink);
  text(p, words.day, 300, 208, 34, 'Vazirmatn', ink);
  dashes(p, 96, 504, 254);
  text(p, words.tea, 300, 334, 46, 'Vazirmatn', ink, 'center', 500);
  text(p, words.cake, 300, 410, 46, 'Vazirmatn', ink, 'center', 500);
  dashes(p, 96, 504, 462);
  text(p, words.arrived, 300, 542, 46, 'Vazirmatn', ink, 'center', 700);
  text(p, words.paid, 300, 618, 46, 'Vazirmatn', ink, 'center', 700);
  dashes(p, 96, 504, 672);
  text(p, words.name, 300, 748, 38, 'Vazirmatn', ink, 'center', 500);
  // A little star where a shop would put its mark.
  for (const x of [270, 300, 330]) star(p, x, 806, 8, 'rgba(36,34,43,0.7)', 0.45);
  // Uneven thermal print.
  const fade = fbm(203, 3);
  pixels(p, left, top, right - left, bottom - top, (x, y, d, k) => {
    if (d[k] > 170) return;
    const m = 14 + 30 * Math.max(0, fade(x / 7, y / 60));
    d[k] += m;
    d[k + 1] += m;
    d[k + 2] += m;
  });
  // Curl and a fold.
  p.fillStyle = linear(p, left, 0, right, 0, ['rgba(40,30,30,0.26)', 'rgba(40,30,30,0.03)', 'rgba(255,255,255,0)', 'rgba(255,250,235,0.22)', 'rgba(60,40,30,0.14)']);
  p.fillRect(left, top, right - left, bottom - top);
  p.fillStyle = linear(p, 0, 440, 0, 492, ['rgba(60,45,35,0)', 'rgba(60,45,35,0.08)', 'rgba(255,255,250,0.14)', 'rgba(60,45,35,0)']);
  p.fillRect(left, 440, right - left, 52);
  surface(p, left, top, right - left, bottom - top, { seed: 205, scale: 2.4, relief: 0.08, tone: 0.04 });
  const shape = [];
  for (let x = left, i = 0; x <= right; x += 22, i++) shape.push([Math.min(x, right), top + (i % 2 ? 9 : 0)]);
  for (let x = right, i = 0; x >= left; x -= 22, i++) shape.push([Math.max(x, left), bottom - (i % 2 ? 9 : 0)]);
  lay(ctx, pc, poly(shape), 0.018, W, H);
  rightLight(ctx, W, H, 0.22);
  return c;
};

DRAW.courier_slip = (words) => {
  const W = 600, H = 750;
  const [c, ctx] = canvas(W, H);
  table(ctx, W, H, 211, [52, 56, 58]);
  const [pc, p] = canvas(W, H);
  const b = { x: 34, y: 34, w: 532, h: 682 };
  p.fillStyle = '#eadfae';
  p.fillRect(b.x, b.y, b.w, b.h);
  const ink = '#25305c', rule = '#7a6f48';
  p.strokeStyle = rule;
  p.lineWidth = 3;
  p.strokeRect(58, 66, 484, 620);
  p.fillStyle = 'rgba(122,111,72,0.2)';
  p.fillRect(58, 66, 484, 104);
  text(p, words.slipTitle, 300, 138, 50, 'Lalezar', ink);
  const row = (y) => {
    p.fillStyle = rule;
    p.fillRect(58, y, 484, 2);
  };
  row(170);
  text(p, words.slipDate, 514, 236, 36, 'Vazirmatn', ink, 'right', 500);
  row(272);
  // The item, broken at a word so that it fits.
  const parts = words.slipItem.split(' ');
  const cut = parts.indexOf('روی');
  text(p, parts.slice(0, cut).join(' '), 514, 340, 38, 'Vazirmatn', ink, 'right', 700);
  text(p, parts.slice(cut).join(' '), 514, 406, 38, 'Vazirmatn', ink, 'right', 700);
  row(448);
  text(p, words.slipSize, 514, 514, 36, 'Vazirmatn', ink, 'right', 500);
  row(550);
  text(p, words.slipCustomer, 514, 618, 42, 'Vazirmatn', ink, 'right', 700);
  // Punched holes of a form.
  for (let y = 100; y < 700; y += 58) {
    p.fillStyle = '#4b4a3c';
    p.beginPath();
    p.arc(46, y, 5, 0, TAU);
    p.fill();
  }
  p.fillStyle = linear(p, b.x, 0, b.x + b.w, 0, ['rgba(90,66,20,0.2)', 'rgba(255,255,255,0)', 'rgba(255,248,220,0.2)']);
  p.fillRect(b.x, b.y, b.w, b.h);
  surface(p, b.x, b.y, b.w, b.h, { seed: 213, scale: 2.6, relief: 0.11, tone: 0.06 });
  lay(ctx, pc, poly([[b.x, b.y], [b.x + b.w, b.y + 2], [b.x + b.w - 2, b.y + b.h], [b.x + 1, b.y + b.h - 3]]), -0.022, W, H);
  rightLight(ctx, W, H, 0.22);
  return c;
};

DRAW.backing_note = (words) => {
  const W = 900, H = 675;
  const [c, ctx] = canvas(W, H);
  ctx.fillStyle = '#20262a';
  ctx.fillRect(0, 0, W, H);
  surface(ctx, 0, 0, W, H, { seed: 221, scale: 2, relief: 0.4, tone: 0.2 });

  // One corner of the board: its top and right edges, frayed.
  const r = rng(223);
  const edge = [[-10, 92]];
  for (let x = 30; x < 800; x += 26) edge.push([x, 92 - x * 0.028 + between(r, -4, 4)]);
  edge.push([806, 66], [826, 84]);
  for (let y = 110; y < 690; y += 26) edge.push([826 + y * 0.028 + between(r, -4, 4), y]);
  edge.push([850, 690], [-10, 690]);
  const board = poly(edge);
  cast(ctx, board, '#8c6b45', -22, 14, 24, 0.7);

  const [bc, b] = canvas(W, H);
  b.fillStyle = '#9e7b50';
  b.fillRect(0, 0, W, H);
  // Fibres of old pasteboard.
  for (let i = 0; i < 5200; i++) {
    const x = between(r, 0, W), y = between(r, 0, H), a = between(r, -0.7, 0.7), l = between(r, 3, 16);
    b.strokeStyle = r() > 0.5 ? 'rgba(70,46,24,0.3)' : 'rgba(224,194,146,0.28)';
    b.lineWidth = between(r, 0.6, 1.5);
    b.beginPath();
    b.moveTo(x, y);
    b.quadraticCurveTo(x + l / 2, y + a * l, x + Math.cos(a) * l, y + Math.sin(a) * l);
    b.stroke();
  }
  // Damp and foxing toward the edges.
  const blot = (x, y, size, alpha) => {
    const g = b.createRadialGradient(x, y, 0, x, y, size);
    g.addColorStop(0, `rgba(78,42,14,${alpha})`);
    g.addColorStop(0.75, `rgba(78,42,14,${alpha * 0.6})`);
    g.addColorStop(1, 'rgba(78,42,14,0)');
    b.fillStyle = g;
    b.fillRect(x - size, y - size, size * 2, size * 2);
  };
  blot(60, 640, 260, 0.4);
  blot(820, 120, 190, 0.34);
  for (let i = 0; i < 46; i++) blot(between(r, 0, W), between(r, 100, H), between(r, 2, 9), between(r, 0.25, 0.55));
  // A patch of old glue: an uneven amber smear, brushed on and long dried.
  const rim = fbm(231, 3);
  const patch = [];
  for (let i = 0; i < 90; i++) {
    const a = (i * TAU) / 90;
    const k = 1 + rim(Math.cos(a) * 2.2 + 5, Math.sin(a) * 2.2 + 5) * 0.34;
    patch.push([640 + Math.cos(a) * 118 * k, 232 + Math.sin(a) * 66 * k - Math.cos(a) * 22]);
  }
  const glue = poly(patch);
  b.save();
  b.filter = 'blur(1.5px)';
  b.fillStyle = 'rgba(96,52,8,0.46)';
  b.fill(glue);
  b.restore();
  b.save();
  b.clip(glue);
  b.lineCap = 'round';
  for (let i = 0; i < 70; i++) {
    const x = between(r, 510, 760), y = between(r, 150, 310), l = between(r, 14, 60);
    b.strokeStyle = r() > 0.55 ? 'rgba(255,212,128,0.2)' : 'rgba(62,30,4,0.22)';
    b.lineWidth = between(r, 1, 5);
    b.beginPath();
    b.moveTo(x, y);
    b.lineTo(x + l, y - l * 0.2 + between(r, -3, 3));
    b.stroke();
  }
  for (let i = 0; i < 22; i++) {
    const x = between(r, 540, 740), y = between(r, 185, 280);
    b.fillStyle = 'rgba(255,230,170,0.5)';
    b.beginPath();
    b.ellipse(x, y, between(r, 1, 3.5), between(r, 1, 2.5), 0, 0, TAU);
    b.fill();
  }
  b.restore();

  // Faint brown ink.
  const [ic, ink] = canvas(W, H);
  text(ink, words.note, 424, 476, 72, 'Gulzar', '#321908');
  const worn = fbm(227, 3);
  pixels(ink, 0, 340, W, 240, (x, y, d, k) => {
    d[k + 3] *= Math.min(1, 0.82 + 0.5 * worn(x / 9, y / 9));
  });
  b.globalAlpha = 0.84;
  b.drawImage(ic, 0, 0);
  b.globalAlpha = 1;

  surface(b, 0, 0, W, H, { seed: 229, scaleX: 4, scaleY: 2.4, relief: 0.24, tone: 0.11, blotch: 80 });
  ctx.save();
  ctx.clip(board);
  ctx.drawImage(bc, 0, 0);
  ctx.restore();
  // The cut thickness of the board, lit on the right.
  ctx.lineJoin = 'round';
  ctx.strokeStyle = 'rgba(232,204,156,0.8)';
  ctx.lineWidth = 4;
  ctx.stroke(board);
  rightLight(ctx, W, H, 0.24);
  return c;
};
