// Renders the legacy launcher PNGs (Android 7.x) from the chosen icon:
//   node docs/store/art/render_launcher.js
// Needs Playwright 1.63.0 and its Chromium. The adaptive icon (API 26+) is the
// vector drawables, converted by hand from the same SVG.
const fs = require('fs');
const path = require('path');
const { chromium } = require('playwright');

const res = path.join(__dirname, '../../../app/android/app/src/main/res');
const svg = fs.readFileSync(path.join(__dirname, 'icon-b-last-seen.svg'), 'utf8');
const DENSITIES = { mdpi: 1, hdpi: 1.5, xhdpi: 2, xxhdpi: 3, xxxhdpi: 4 };
// On a 48 dp canvas, Material's legacy keylines: a 38 dp square with 3 dp
// corners, or a 44 dp circle. Each shows what an adaptive mask shows, the
// central 72 of 108 dp.
const SHAPES = {
  ic_launcher: { dp: 38, radius: '3px' },
  ic_launcher_round: { dp: 44, radius: '50%' },
};
const VISIBLE = 1024 * 72 / 108;

(async () => {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage();
    for (const [density, scale] of Object.entries(DENSITIES)) {
      const size = 48 * scale;
      await page.setViewportSize({ width: size, height: size });
      for (const [name, { dp, radius }] of Object.entries(SHAPES)) {
        const inner = dp * scale;
        const art = svg.replace(/viewBox="[^"]*" width="\d+" height="\d+"/,
          `viewBox="${(1024 - VISIBLE) / 2} ${(1024 - VISIBLE) / 2} ${VISIBLE} ${VISIBLE}" width="${inner}" height="${inner}"`);
        const corner = radius.endsWith('%') ? radius : `${parseFloat(radius) * scale}px`;
        await page.setContent(`<body style="margin:0"><div style="position:absolute;left:${(size - inner) / 2}px;top:${(size - inner) / 2}px;width:${inner}px;height:${inner}px;border-radius:${corner};overflow:hidden;line-height:0">${art}</div>`);
        const out = path.join(res, `mipmap-${density}`, `${name}.png`);
        fs.mkdirSync(path.dirname(out), { recursive: true });
        await page.screenshot({ path: out, omitBackground: true });
        console.log(path.relative(res, out), size);
      }
    }
  } finally {
    await browser.close();
  }
})().catch((error) => { console.error(error); process.exit(1); });
