// PREVIEW store images: a caption from the listing's table above each plain
// screen made by app/test/store_screens.dart. Also shrinks the plain screens.
//   node docs/store/art/compose_screens.js
// Needs Playwright with Chromium, and Python with Pillow.
const fs = require('fs');
const path = require('path');
const { execFileSync } = require('child_process');
const { pathToFileURL } = require('url');
const { chromium } = require('playwright');

const here = __dirname;
const screens = path.join(here, 'screens');
const font = pathToFileURL(path.join(here, '../../../app/assets/fonts/Lalezar-Regular.ttf')).href;
const names = ['1-chat-painting', '2-chat-empty-frame', '3-evidence', '4-call', '5-report-guide'];

// The captions, from the screenshot table of the listing: its fourth column.
const captions = fs.readFileSync(path.join(here, '../listing.fa.md'), 'utf8')
  .split('\n')
  .filter((line) => /^\| [۱-۵] \|/.test(line))
  .map((line) => line.split('|')[4].trim());

// 256 colours, so that each file stays under the store's size.
const shrink = (file) => {
  execFileSync('python3', ['-I', '-c',
    'import sys; from PIL import Image; p = sys.argv[1]; ' +
    'Image.open(p).convert("RGB").quantize(256, method=Image.Quantize.MEDIANCUT).save(p, optimize=True)',
    file]);
  const size = fs.statSync(file).size;
  console.log(path.relative(here, file), size, 'bytes');
  if (size >= 500000) throw new Error(`${file}: too large`);
};

// The banner's background; the screen is 1080x1920 scaled to 864x1536.
const html = (caption, screen) => `<!doctype html><meta charset="utf-8"><style>
  @font-face { font-family: L; src: url('${font}'); }
  body { margin: 0; width: 1080px; height: 1920px; overflow: hidden; position: relative; background: #0B171C; }
  i { position: absolute; border-radius: 50%; left: 120px; top: 760px; transform: translate(-50%, -50%); }
  h1 { position: absolute; top: 0; left: 50px; right: 50px; height: 340px; margin: 0;
       display: flex; flex-direction: column; justify-content: center; align-items: center;
       direction: rtl; text-align: center; text-wrap: balance;
       font: 400 90px/1.2 L; word-spacing: 12px; color: #ECE4D0; }
  h1 span { text-wrap: balance; }
  h1::after { content: ''; width: 120px; height: 8px; border-radius: 4px; background: #F2B65C; margin-top: 20px; }
  img { position: absolute; top: 340px; left: 94px; width: 864px; height: 1536px;
        border: 14px solid #000; outline: 4px solid #5F8A8C; border-radius: 60px; }
</style>
<i style="width:1300px;height:1300px;background:#102126"></i>
<i style="width:960px;height:960px;background:#162C32"></i>
<h1 lang="fa"><span>${caption}</span></h1>
<img src="${screen}">`;

(async () => {
  if (captions.length !== names.length) throw new Error(`captions: ${captions.length}`);
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1080, height: 1920 } });
  const tmp = path.join(screens, '.compose.html');
  try {
    for (const [i, name] of names.entries()) {
      const plain = path.join(screens, `plain-${name}.png`);
      fs.writeFileSync(tmp, html(captions[i], `plain-${name}.png`));
      await page.goto(pathToFileURL(tmp).href);
      await page.evaluate(async () => {
        await document.fonts.load('96px L', 'آ');
        await document.fonts.ready;
        await Promise.all([...document.images].map((img) => img.decode()));
        if (![...document.fonts].every((f) => f.status === 'loaded')) throw new Error('font not loaded');
      });
      const out = path.join(screens, `store-${name}.png`);
      await page.screenshot({ path: out });
      shrink(out);
      shrink(plain);
    }
  } finally {
    fs.rmSync(tmp, { force: true });
    await browser.close();
  }
})().catch((error) => { console.error(error); process.exit(1); });
