// Renders the PNGs from the SVGs: node docs/store/art/render.js
const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');
const { chromium } = require('playwright');

const here = __dirname;
const read = (name) => fs.readFileSync(path.join(here, name), 'utf8');
const font = (file) => pathToFileURL(path.join(here, '../../../app/assets/fonts', file)).href;
const icons = ['icon-a-case-file', 'icon-b-last-seen'];

// An SVG as an <img>-like inline element showing the square `box` of its canvas.
const icon = (name, size, box, radius = 0) => {
  const svg = read(`${name}.svg`)
    .replace(/viewBox="[^"]*" width="\d+" height="\d+"/,
      `viewBox="${(1024 - box) / 2} ${(1024 - box) / 2} ${box} ${box}" width="${size}" height="${size}"`);
  return `<div style="width:${size}px;height:${size}px;border-radius:${radius};overflow:hidden;line-height:0">${svg}</div>`;
};

// A launcher shows the central 72 of an adaptive icon's 108 dp.
const VISIBLE = 1024 * 72 / 108;
// The square icon (store page) keeps a little more margin.
const STORE = 768;

const sheet = () => {
  const panel = (bg, fg) => `<section style="background:${bg};color:${fg}">` + icons.map((name, i) =>
    `<div class="row"><b>${'AB'[i]}</b>` + ['50%', '24%'].map((radius) =>
      [192, 96, 48].map((size) =>
        `<figure style="width:${Math.max(size, 84)}px">${icon(name, size, VISIBLE, radius)}<figcaption>آخرین بازدید</figcaption></figure>`
      ).join('')).join('<i></i>') + '</div>').join('') + '</section>';
  return `<style>
    @font-face{font-family:V;src:url('${font('Vazirmatn-Regular.ttf')}')}
    body{margin:0;width:1040px;font:13px V}
    section{padding:20px 24px}
    .row{display:flex;align-items:flex-end;gap:14px;margin:10px 0}
    b{align-self:center;width:16px;font:700 18px sans-serif}
    i{width:12px}
    figure{margin:0;display:flex;flex-direction:column;align-items:center;gap:8px}
    figcaption{direction:rtl;white-space:nowrap}
  </style>${panel('#F3F1EC', '#1B1B1B')}${panel('#15181C', '#F2F2F2')}`;
};

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage();
  const tmp = path.join(here, '.render.html');
  const shot = async (html, width, height, out) => {
    fs.writeFileSync(tmp, `<!doctype html><meta charset="utf-8"><body style="margin:0">${html}`);
    await page.setViewportSize({ width, height });
    await page.goto(pathToFileURL(tmp).href);
    const failed = await page.evaluate(async () => {
      await Promise.all([...document.fonts].map((f) => f.load().catch(() => {})));
      await document.fonts.ready;
      return [...document.fonts].filter((f) => f.status !== 'loaded').map((f) => f.family);
    });
    if (failed.length) throw new Error(`${out}: fonts not loaded: ${failed}`);
    await page.screenshot({ path: path.join(here, out), fullPage: true });
    console.log(out, fs.statSync(path.join(here, out)).size, 'bytes');
  };
  try {
    for (const name of icons) await shot(icon(name, 512, STORE), 512, 512, `${name}-512.png`);
    await shot(sheet(), 1040, 400, 'icon-comparison.png');
    // Inlined, so the font paths are resolved from this folder like the SVG's own.
    await shot(read('banner.svg'), 1024, 500, 'banner-1024x500.png');
  } finally {
    fs.rmSync(tmp, { force: true });
    await browser.close();
  }
})().catch((error) => { console.error(error); process.exit(1); });
