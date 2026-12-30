#!/usr/bin/env node
// Renders case 1's pictures. See README.md.
'use strict';
const fs = require('fs');
const path = require('path');
const { chromium } = require('playwright');

const root = path.resolve(__dirname, '../..');
const pack = path.join(root, 'scenarios/nilan-folio');
const fonts = path.join(root, 'app/assets/fonts');
const out = path.join(pack, 'assets/images');

// File, size in bytes it may not pass (docs/narrative/case-01-media.md).
const ASSETS = {
  empty_frame: 60000,
  tile: 50000,
  camera_still: 50000,
  receipt: 35000,
  photo_before: 90000,
  photo_after: 90000,
  courier_slip: 30000,
  backing_note: 55000,
  painting_wall: 50000,
};

// Every piece of lettering, with the locale entry it has to be part of. The
// signature is only in the media list, so it has none.
const LETTERING = {
  tileAll: ['ev.ev_tile.body', 'عمارت فرهمند، بنا شده در سال ۱۲۹۷'],
  stampDay: ['ev.ev_lock_log.body', 'پنج‌شنبه ۲۶ آذر'],
  stampTime: ['ev.ev_camera_still.body', '۲۱:۵۸'],
  cafe: ['ev.ev_kiumars_receipt.body', 'کافهٔ کنار پل'],
  day: ['ev.ev_kiumars_receipt.body', 'پنج‌شنبه ۲۶ آذر'],
  tea: ['ev.ev_kiumars_receipt.body', 'دو چای'],
  cake: ['ev.ev_kiumars_receipt.body', 'دو برش کیک'],
  arrived: ['ev.ev_kiumars_receipt.body', 'ورود: ۲۱:۳۵'],
  paid: ['ev.ev_kiumars_receipt.body', 'تسویه: ۲۲:۳۰'],
  name: ['ev.ev_kiumars_receipt.body', 'به نام: کیومرث فرهمند'],
  slipTitle: ['ev.ev_courier_slip.body', 'برگهٔ تحویل با پیک'],
  slipDate: ['ev.ev_courier_slip.body', 'تاریخ: ۱۴ آذر'],
  slipItem: ['ev.ev_courier_slip.body', 'یک نسخه چاپ ژیکله روی کاغذ پنبه‌ای'],
  slipSize: ['ev.ev_courier_slip.body', 'قطع ۳۲ در ۴۵ سانتی‌متر'],
  slipCustomer: ['ev.ev_courier_slip.body', 'مشتری: ل. توکلی'],
  note: ['ev.ev_backing_note.body', 'گل و مرغ، کارِ ماه‌نساء'],
};

function lettering() {
  const texts = JSON.parse(fs.readFileSync(path.join(pack, 'locales/fa.json'), 'utf8'));
  const found = {};
  for (const [name, [key, value]] of Object.entries(LETTERING)) {
    if (!texts[key] || !texts[key].includes(value)) {
      throw new Error(`lettering '${name}' is not part of ${key}: change both together`);
    }
    found[name] = value;
  }
  return found;
}

// Chromium adds a colour profile. Only the picture itself is kept, in the plain
// WebP form; without a profile it is read as sRGB.
function bare(webp) {
  for (let at = 12; at < webp.length; ) {
    const size = webp.readUInt32LE(at + 4);
    const kind = webp.toString('latin1', at, at + 4);
    const end = at + 8 + size + (size & 1);
    if (kind === 'VP8 ' || kind === 'VP8L') {
      const head = Buffer.from('RIFF\0\0\0\0WEBP', 'latin1');
      head.writeUInt32LE(4 + end - at, 4);
      return Buffer.concat([head, webp.subarray(at, end)]);
    }
    at = end;
  }
  throw new Error('no picture in the WebP');
}

async function main() {
  const words = lettering();
  const previews = process.argv.includes('--png') ? process.argv[process.argv.indexOf('--png') + 1] : null;
  const browser = await chromium.launch({
    args: ['--disable-gpu', '--disable-lcd-antialiasing', '--font-render-hinting=none', '--force-color-profile=srgb'],
  });
  const page = await browser.newPage();
  await page.route('**/*', (route) => route.abort()); // No network.
  page.on('pageerror', (error) => console.error(error.message));
  await page.setContent('<!doctype html><meta charset="utf-8"><body></body>');
  const files = {
    Vazirmatn: [['Vazirmatn-Regular', '400'], ['Vazirmatn-Medium', '500'], ['Vazirmatn-Bold', '700']],
    Lalezar: [['Lalezar-Regular', '400']],
    Gulzar: [['Gulzar-Regular', '400']],
  };
  for (const [family, list] of Object.entries(files)) {
    for (const [file, weight] of list) {
      const data = fs.readFileSync(path.join(fonts, `${file}.ttf`)).toString('base64');
      await page.evaluate(async ([family, weight, data]) => {
        const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
        const face = new FontFace(family, bytes, { weight });
        await face.load();
        document.fonts.add(face);
      }, [family, weight, data]);
    }
  }
  for (const script of ['lib.js', 'folio.js', 'scenes.js', 'papers.js']) {
    await page.addScriptTag({ content: fs.readFileSync(path.join(__dirname, script), 'utf8') });
  }

  fs.mkdirSync(out, { recursive: true });
  if (previews) fs.mkdirSync(previews, { recursive: true });
  let total = 0;
  // Pictures that are compared are encoded at one quality.
  const groups = [['photo_before', 'photo_after']];
  const names = Object.keys(ASSETS);
  for (const name of names.filter((n) => !groups.some((g) => g.indexOf(n) > 0))) {
    const group = groups.find((g) => g[0] === name) || [name];
    const made = await page.evaluate(([group, limits, words]) => {
      const pictures = group.map((name) => DRAW[name](words));
      let urls, quality;
      for (quality = 92; quality >= 40; quality -= 2) {
        urls = pictures.map((p) => p.toDataURL('image/webp', quality / 100));
        const fits = (url, i) => ((url.length - url.indexOf(',') - 1) * 3) / 4 <= limits[i] - 4;
        if (urls.every(fits)) break;
      }
      return pictures.map((p, i) => ({ url: urls[i], quality, png: p.toDataURL('image/png'), size: [p.width, p.height] }));
    }, [group, group.map((n) => ASSETS[n]), words]);
    group.forEach((name, i) => {
      const { url, quality, png, size } = made[i];
      if (!url.startsWith('data:image/webp')) throw new Error('this Chromium writes no WebP');
      const bytes = bare(Buffer.from(url.split(',')[1], 'base64'));
      if (bytes.length > ASSETS[name]) throw new Error(`${name} is ${bytes.length} bytes, over ${ASSETS[name]}`);
      fs.writeFileSync(path.join(out, `${name}.webp`), bytes);
      if (previews) fs.writeFileSync(path.join(previews, `${name}.png`), Buffer.from(png.split(',')[1], 'base64'));
      total += bytes.length;
      console.log(`${name}.webp ${size.join('x')} ${bytes.length} bytes (quality ${quality})`);
    });
  }
  console.log(`total ${total} bytes, Chromium ${browser.version()}`);
  if (process.argv.includes('--sheet')) {
    const url = await page.evaluate(([names, words]) => {
      const [c, ctx] = canvas(1320, 1330);
      ctx.fillStyle = '#0b171c';
      ctx.fillRect(0, 0, c.width, c.height);
      names.forEach((name, i) => {
        const picture = DRAW[name](words);
        const scale = Math.min(310 / picture.width, 410 / picture.height);
        const w = picture.width * scale, h = picture.height * scale;
        const x = (i % 4) * 330 + 10, y = Math.floor(i / 4) * 430 + 40;
        ctx.drawImage(picture, x + (310 - w) / 2, y + (410 - h) / 2, w, h);
      });
      ctx.font = '22px Vazirmatn';
      ctx.fillStyle = '#f2b65c';
      ctx.textAlign = 'center';
      ctx.fillText('SPOILERS: case 1 pictures, for review', 660, 28);
      return c.toDataURL('image/webp', 0.72);
    }, [names, words]);
    const sheet = bare(Buffer.from(url.split(',')[1], 'base64'));
    fs.writeFileSync(path.join(root, 'docs/design/screens/case-01-art-SPOILERS.webp'), sheet);
    console.log(`contact sheet ${sheet.length} bytes`);
  }
  if (total > 500000) throw new Error('over the 500000 byte target');
  await browser.close();
}

main().catch((error) => {
  console.error(error.message);
  process.exit(1);
});
