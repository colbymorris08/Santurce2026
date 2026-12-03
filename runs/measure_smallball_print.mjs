/**
 * Measure small-ball PDF export: single landscape page, content spans full printable width.
 * Usage: node runs/measure_smallball_print.mjs [TEAM_ABBREV]   (default PON)
 */
import puppeteer from 'puppeteer-core';
import { createServer } from 'http';
import { readFileSync, existsSync, statSync } from 'fs';
import { extname, join, normalize } from 'path';
import { fileURLToPath } from 'url';

const root = join(fileURLToPath(import.meta.url), '..', '..');
const team = process.argv[2] || 'PON';
const mime = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.svg': 'image/svg+xml', '.png': 'image/png', '.jpg': 'image/jpeg' };
const server = createServer((req, res) => {
  const urlPath = decodeURIComponent((req.url || '/').split('?')[0]);
  const filePath = normalize(join(root, urlPath === '/' ? 'pregame.html' : urlPath.replace(/^\//, '')));
  if (!filePath.startsWith(root) || !existsSync(filePath) || !statSync(filePath).isFile()) { res.writeHead(404); res.end('missing'); return; }
  res.writeHead(200, { 'Content-Type': mime[extname(filePath)] || 'application/octet-stream' });
  res.end(readFileSync(filePath));
});
await new Promise((r) => server.listen(0, '127.0.0.1', r));
const base = `http://127.0.0.1:${server.address().port}`;

const browser = await puppeteer.launch({
  executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  headless: true,
});
const page = await browser.newPage();
await page.setViewport({ width: 1400, height: 900 });
const printDocs = [];
await page.exposeFunction('__capturePrintDoc', (html) => { printDocs.push(html); });
await page.evaluateOnNewDocument(() => {
  window.open = () => ({
    document: { open() {}, close() {}, write(html) { this._html = (this._html || '') + String(html || ''); window.__capturePrintDoc(this._html); } },
    print() {}, close() {}, focus() {},
  });
});
await page.goto(`${base}/pregame.html#br`, { waitUntil: 'networkidle0', timeout: 90000 });
await page.waitForFunction(() => typeof window.CardApp === 'object' && typeof CardApp.exportSmallBall === 'function', { timeout: 30000 });
await page.evaluate((t) => { CardApp.setSbTeam(t); CardApp.renderSmallBall(); }, team);
await page.waitForSelector('#smallball-sheet .sb-table', { timeout: 30000 });
await page.evaluate(() => CardApp.exportSmallBall());
await new Promise((r) => setTimeout(r, 300));
const html = printDocs[printDocs.length - 1];
if (!html) { console.error('no print html captured'); process.exit(1); }

const pp = await browser.newPage();
await pp.setViewport({ width: 1056, height: 816 });
await pp.emulateMediaType('print');
await pp.setContent(html, { waitUntil: 'load' });
await new Promise((r) => setTimeout(r, 200));
await pp.evaluate(() => window.__scFitPrintPages && window.__scFitPrintPages());
await new Promise((r) => setTimeout(r, 150));
const m = await pp.evaluate(() => {
  const el = document.getElementById('fit');
  const sheet = el.firstElementChild;
  const r = sheet.getBoundingClientRect();
  return { fitStyleWidth: el.style.width, transform: el.style.transform, sheetLeft: r.left, sheetRight: r.right, sheetTop: r.top, sheetBottom: r.bottom, sheetWidthIn: r.width / 96, sheetHeightIn: r.height / 96 };
});
const pdfPath = join(root, 'runs', `smallball_${team}.pdf`);
await pp.pdf({ path: pdfPath, preferCSSPageSize: true, printBackground: true });
const pdfBuf = readFileSync(pdfPath);
const pages = (pdfBuf.toString('latin1').match(/\/Type\s*\/Page[^s]/g) || []).length;
await pp.screenshot({ path: join(root, 'runs', `smallball_${team}.png`) });
const printable = { widthIn: 11 - 0.36, heightIn: 8.5 - 0.36 };
const out = { team, pdfPages: pages, ...m, printable,
  fillsWidth: Math.abs(m.sheetWidthIn - printable.widthIn) < 0.1,
  fitsHeight: m.sheetBottom / 96 <= 8.5 - 0.18 + 0.02 };
console.log(JSON.stringify(out, null, 2));
await browser.close(); server.close();
process.exit(out.pdfPages === 1 && out.fillsWidth && out.fitsHeight ? 0 : 2);
