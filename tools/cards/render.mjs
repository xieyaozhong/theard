// Draws the 1080x1350 list cards into site/cards/. Every card uses the same cat from cat.mjs.
//   npm i --no-save playwright-core @fontsource/huninn
//   CHROME=/usr/bin/google-chrome node tools/cards/render.mjs
// Never overwrite a card that has been published. Add a new dated file instead.
import { chromium } from 'playwright-core';
import { readFileSync, writeFileSync, existsSync } from 'fs';
import { dirname } from 'path';
import { createRequire } from 'module';
import { fileURLToPath } from 'url';
import { tmpdir } from 'os';
import { head, colours, INK } from './cat.mjs';
const { FUR, ORANGE, DARK } = colours;
const font = createRequire(import.meta.url).resolve('@fontsource/huninn/400.css');
const css = readFileSync(font, 'utf8').replaceAll('./files/', `file://${dirname(font)}/files/`);
const out = fileURLToPath(new URL('../../site/cards/', import.meta.url));
const page = body => `<!doctype html><meta charset="utf-8"><style>${css}*{margin:0}body{width:1080px;height:1350px;overflow:hidden}svg{display:block}text{font-family:Huninn,'Noto Sans CJK TC';}</style><svg xmlns="http://www.w3.org/2000/svg" width="1080" height="1350" viewBox="0 0 1080 1350">${body}</svg>`;
const rnd = (s => () => (s = (s * 16807) % 2147483647) / 2147483647)(20261231);

// ---------- card 1: countdown kit
function firework(x, y, r, color, n = 16) {
  let s = '';
  for (let i = 0; i < n; i++) {
    const a = i / n * Math.PI * 2, long = i % 2 ? r : r * .74;
    s += `<path d="M${x + Math.cos(a) * r * .28},${y + Math.sin(a) * r * .28} L${x + Math.cos(a) * long},${y + Math.sin(a) * long}"/><circle cx="${x + Math.cos(a) * (long + 15)}" cy="${y + Math.sin(a) * (long + 15)}" r="4.5" fill="${color}" stroke="none"/>`;
  }
  return `<g stroke="${color}" stroke-width="7" stroke-linecap="round">${s}</g>`;
}
function callout({ x, y, w, title, note, to, from, via }) {
  return `<path d="M${from[0]},${from[1]} ${via ? `Q${via[0]},${via[1]} ` : 'L'}${to[0]},${to[1]}" fill="none" stroke="#FFF3D6" stroke-width="5" stroke-dasharray="2 13" stroke-linecap="round"/>
  <circle cx="${to[0]}" cy="${to[1]}" r="11" fill="#FFD166" stroke="${INK}" stroke-width="5"/>
  <rect x="${x}" y="${y}" width="${w}" height="122" rx="26" fill="#FFF3D6"/>
  <text x="${x + w / 2}" y="${y + 53}" font-size="41" fill="${INK}" text-anchor="middle">${title}</text>
  <text x="${x + w / 2}" y="${y + 98}" font-size="30" fill="#6B5A86" text-anchor="middle">${note}</text>`;
}
let crowd = '';
for (let i = 0; i < 26; i++) { const x = i * 44 - 10 + rnd() * 18, h = 60 + rnd() * 46; crowd += `<path d="M${x - 40},1350 L${x - 40},${1262 - h + 78} Q${x - 40},${1262 - h + 38} ${x},${1262 - h + 38} Q${x + 40},${1262 - h + 38} ${x + 40},${1262 - h + 78} L${x + 40},1350Z"/><circle cx="${x}" cy="${1262 - h + 12}" r="31"/>`; }
let stars = ''; for (let i = 0; i < 46; i++) stars += `<circle cx="${rnd() * 1080}" cy="${rnd() * 860}" r="${1.4 + rnd() * 2.2}" fill="#fff" opacity="${.25 + rnd() * .5}"/>`;
const mitten = (x, y, flip = 1) => `<g transform="translate(${x},${y}) scale(${flip},1)"><path d="M-34,46 L-38,4 C-40,-40 38,-42 38,2 L34,46Z" fill="#EF6461" stroke="${INK}" stroke-width="8"/><path d="M34,14 C60,-2 66,26 36,34" fill="#EF6461" stroke="${INK}" stroke-width="8"/><rect x="-42" y="38" width="84" height="25" rx="11" fill="#FFF3D6" stroke="${INK}" stroke-width="8"/></g>`;
const card1 = `
<defs><linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1D1A44"/><stop offset=".68" stop-color="#43306F"/><stop offset="1" stop-color="#7A4A86"/></linearGradient></defs>
<rect width="1080" height="1350" fill="url(#sky)"/>${stars}
${firework(158, 398, 92, '#FF8A7A')}${firework(930, 372, 108, '#7BDFF2')}${firework(990, 640, 46, '#FFD166', 12)}${firework(92, 660, 44, '#B8F2C6', 12)}
<text x="540" y="142" font-size="92" fill="#FFD166" text-anchor="middle">跨年夜裝備檢查</text>
<text x="540" y="214" font-size="40" fill="#FFF3D6" text-anchor="middle">站四小時，看幾分鐘煙火</text>
<g fill="#241B45">${crowd}<rect y="1236" width="1080" height="114"/></g>
<g transform="translate(540,560)">
  <g fill="none" stroke-linecap="round"><path d="M112,430 C236,470 276,360 214,296" stroke="${INK}" stroke-width="62"/><path d="M112,430 C236,470 276,360 214,296" stroke="${DARK}" stroke-width="44"/></g>
  <ellipse cx="-68" cy="520" rx="60" ry="29" fill="${FUR}" stroke="${INK}" stroke-width="9"/><ellipse cx="68" cy="520" rx="60" ry="29" fill="${FUR}" stroke="${INK}" stroke-width="9"/>
  <path d="M-92,96 C-150,190 -172,350 -146,470 C-134,520 134,520 146,470 C172,350 150,190 92,96Z" fill="${FUR}" stroke="${INK}" stroke-width="9" stroke-linejoin="round"/>
  <clipPath id="b"><path d="M-92,96 C-150,190 -172,350 -146,470 C-134,520 134,520 146,470 C172,350 150,190 92,96Z"/></clipPath>
  <g clip-path="url(#b)"><path d="M-190,300 C-90,290 -66,400 -120,530 L-190,530Z" fill="${ORANGE}"/></g>
  <path d="M-92,96 C-150,190 -172,350 -146,470 C-134,520 134,520 146,470 C172,350 150,190 92,96Z" fill="none" stroke="${INK}" stroke-width="9"/>
  <path d="M-96,142 L104,318" stroke="${INK}" stroke-width="27" stroke-linecap="round"/><path d="M-96,142 L104,318" stroke="#5FA8A0" stroke-width="14" stroke-linecap="round"/>
  <g transform="rotate(6 86 352)"><rect x="22" y="292" width="132" height="120" rx="22" fill="#74C0B8" stroke="${INK}" stroke-width="9"/><path d="M22,330 Q88,372 154,330" fill="none" stroke="${INK}" stroke-width="8"/><circle cx="88" cy="351" r="9" fill="#FFD166" stroke="${INK}" stroke-width="5"/></g>
  <g fill="none" stroke-linecap="round"><path d="M-116,196 C-160,240 -204,250 -240,222" stroke="${INK}" stroke-width="66"/><path d="M-116,196 C-160,240 -204,250 -240,222" stroke="${FUR}" stroke-width="49"/><path d="M116,196 C166,236 196,238 226,214" stroke="${INK}" stroke-width="66"/><path d="M116,196 C166,236 196,238 226,214" stroke="${FUR}" stroke-width="49"/></g>
  <g transform="translate(-268,-26) rotate(-8)"><rect x="-47" y="-92" width="94" height="166" rx="17" fill="${INK}"/><rect x="-38" y="-80" width="76" height="142" rx="8" fill="#9BE7F5"/><path d="M-22,-40 L0,-14 L24,-52" stroke="#fff" stroke-width="7" fill="none" stroke-linecap="round" stroke-linejoin="round"/><rect x="-24" y="26" width="48" height="19" rx="5" fill="#fff"/><rect x="-24" y="26" width="13" height="19" rx="5" fill="#EF6461"/>
    <rect x="-10" y="72" width="20" height="16" fill="#C9C3D6" stroke="${INK}" stroke-width="5"/><rect x="-44" y="85" width="88" height="66" rx="18" fill="#FFD166" stroke="${INK}" stroke-width="8"/><path d="M5,98 L-9,121 L3,121 L-4,140 L13,115 L1,115Z" fill="${INK}"/></g>
  ${mitten(-240, 164, -1)}
  <g transform="translate(246,116) rotate(7)"><path d="M-16,-128 q-15,-19 0,-38 q15,-19 0,-38 M16,-128 q-15,-19 0,-38 q15,-19 0,-38" stroke="#FFF3D6" stroke-width="7" fill="none" stroke-linecap="round" opacity=".9"/><rect x="-32" y="-108" width="64" height="34" rx="9" fill="#C9C3D6" stroke="${INK}" stroke-width="8"/><rect x="-41" y="-78" width="82" height="166" rx="18" fill="#8FB8ED" stroke="${INK}" stroke-width="8"/><rect x="-41" y="-28" width="82" height="24" fill="#FFF3D6" stroke="${INK}" stroke-width="5"/></g>
  ${mitten(238, 158)}
  ${head('h1', 'tired')}
</g>
${callout({ x: 36, y: 846, w: 262, title: '行動電源', note: '撐得到回家', from: [110, 846], via: [120, 720], to: [262, 652] })}
${callout({ x: 62, y: 1012, w: 286, title: '觸控手套', note: '不用脫就能滑', from: [326, 1014], via: [366, 900], to: [312, 778] })}
${callout({ x: 760, y: 836, w: 284, title: '保溫杯', note: '還有一口熱的', from: [900, 836], via: [900, 760], to: [812, 700] })}
${callout({ x: 742, y: 1006, w: 300, title: '斜背小包', note: '過閘門不用卸', from: [744, 1046], via: [690, 1040], to: [664, 958] })}
`;

// ---------- card 2: one box = ten thousand sold
const boxes = [{ n: 5, name: '磁吸充電線', price: '136 元起' }, { n: 2, name: '桌面理線器', price: '3 元起' }, { n: 1, name: '陶瓷保溫杯', price: '119 元起' }, { n: 1, name: '加大款圍巾', price: '99 元起' }];
const W = 206, H = 118, base = 1088, x0 = 74, gap = 242;
const box = (x, y, i) => `<g transform="rotate(${[-1.2, .9, -.6, 1.3, -.8][i % 5]} ${x + W / 2} ${y + H / 2})"><rect x="${x}" y="${y}" width="${W}" height="${H - 5}" rx="9" fill="#D9A066" stroke="${INK}" stroke-width="8"/><rect x="${x + W / 2 - 21}" y="${y + 4}" width="42" height="${H - 13}" fill="#EFC48F"/><path d="M${x + 20},${y + H - 30} h38 M${x + 20},${y + H - 45} h24" stroke="${INK}" stroke-width="5" stroke-linecap="round" opacity=".55"/></g>`;
let stacks = '';
boxes.forEach((b, c) => {
  const x = x0 + c * gap;
  for (let i = 0; i < b.n; i++) stacks += box(x, base - H * (i + 1), i + c);
  const top = base - H * b.n;
  if (c) stacks += `<text x="${x + W / 2}" y="${top - 30}" font-size="58" fill="#C8553D" text-anchor="middle">${b.n} 萬+</text>`;
  stacks += `<text x="${x + W / 2}" y="${base + 66}" font-size="40" fill="${INK}" text-anchor="middle">${b.name}</text><text x="${x + W / 2}" y="${base + 118}" font-size="34" fill="#8A6A4A" text-anchor="middle">${b.price}</text>`;
});
const topY = base - H * 5;
const card2 = `
<rect width="1080" height="1350" fill="#FFF1D8"/>
<g fill="#FBE2B8">${Array.from({ length: 9 }, (_, r) => Array.from({ length: 10 }, (_, c) => `<circle cx="${c * 120 + (r % 2) * 60}" cy="${r * 160 + 20}" r="9"/>`).join('')).join('')}</g>
<text x="1006" y="150" font-size="84" fill="${INK}" text-anchor="end">不到 150 元</text>
<text x="1006" y="258" font-size="84" fill="#C8553D" text-anchor="end">賣破一萬件</text>
<g transform="translate(700,330)"><rect width="306" height="74" rx="37" fill="${INK}"/><rect x="26" y="19" width="46" height="36" rx="5" fill="#D9A066"/><rect x="43" y="20" width="12" height="34" fill="#EFC48F"/><text x="182" y="50" font-size="36" fill="#FFF1D8" text-anchor="middle">= 賣一萬件</text></g>
<g transform="translate(${x0 + W / 2 + 6},${topY - 62}) scale(.8)">
  <g fill="none" stroke-linecap="round"><path d="M150,92 C260,70 262,-30 214,-66" stroke="${INK}" stroke-width="50"/><path d="M150,92 C260,70 262,-30 214,-66" stroke="${DARK}" stroke-width="33"/></g>
  ${head('h2', 'curious')}</g>
<g transform="translate(560,478)"><path d="M46,0 H400 Q446,0 446,46 V124 Q446,170 400,170 H46 Q0,170 0,124 V112 L-62,92 L0,72 V46 Q0,0 46,0Z" fill="#fff" stroke="${INK}" stroke-width="8" stroke-linejoin="round"/><text x="223" y="104" font-size="54" fill="${INK}" text-anchor="middle">你家有幾樣？</text></g>
${stacks}
<g stroke="${INK}" stroke-width="8" stroke-linejoin="round"><path d="M${x0 - 6},${topY + 6} l-34,-40 l84,-6 l18,44Z" fill="#E7B478"/><path d="M${x0 + W + 6},${topY + 6} l38,-36 l-84,-10 l-20,44Z" fill="#E7B478"/></g>
<g><ellipse cx="${x0 + 62}" cy="${topY + 10}" rx="31" ry="22" fill="${FUR}" stroke="${INK}" stroke-width="7"/><ellipse cx="${x0 + W - 62}" cy="${topY + 10}" rx="31" ry="22" fill="${FUR}" stroke="${INK}" stroke-width="7"/><path d="M${x0 + 53},${topY + 14} v11 M${x0 + 69},${topY + 14} v11 M${x0 + W - 69},${topY + 14} v11 M${x0 + W - 53},${topY + 14} v11" stroke="${INK}" stroke-width="5" stroke-linecap="round"/></g>
<text x="${x0 + W + 22}" y="${topY + 96}" font-size="58" fill="#C8553D">5 萬+</text>
<path d="M44,${base + 2} H1036" stroke="${INK}" stroke-width="8" stroke-linecap="round"/>
<text x="540" y="1312" font-size="29" fill="#A5835F" text-anchor="middle">價格與銷量為賣場頁面數字，2026/12/24 查詢</text>`;

const browser = await chromium.launch({ executablePath: process.env.CHROME, args: ['--no-sandbox', '--allow-file-access-from-files'] });
const tab = await browser.newPage({ viewport: { width: 1080, height: 1350 } });
for (const [name, body] of [['2026-12-26-countdown-kit', card1], ['2026-12-28-ten-thousand', card2]]) {
  if (existsSync(`${out}${name}.png`) && !process.argv.includes('--force')) continue;
  const file = `${tmpdir()}/${name}.html`;
  writeFileSync(file, page(body));
  await tab.goto(`file://${file}`);
  await tab.evaluate(() => document.fonts.ready);
  await tab.waitForTimeout(400);
  await tab.screenshot({ path: `${out}${name}.png` });
}
await browser.close();
