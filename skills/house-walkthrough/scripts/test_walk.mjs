// Open the built website in Chrome, check the walking route and take a picture from every room button.
//   npm install puppeteer-core     (once, in any folder)
//   node test_walk.mjs <site dir> <screenshot dir> [--tour]
// NODE_PATH is not used by ES modules: run it from a folder whose node_modules has puppeteer-core, or set PUPPETEER_DIR.
import { createServer } from 'node:http';
import { readFile, mkdir } from 'node:fs/promises';
import { existsSync } from 'node:fs';
import { createRequire } from 'node:module';
import { join, resolve, extname, sep } from 'node:path';

const [site, shots] = process.argv.slice(2, 4).map((p) => resolve(p));
const from = process.env.PUPPETEER_DIR ?? process.cwd();
const puppeteer = createRequire(join(resolve(from), 'x.js'))('puppeteer-core');
const chrome = process.env.CHROME ?? ['/usr/bin/google-chrome', '/usr/bin/chromium', '/usr/bin/chromium-browser',
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', 'C:/Program Files/Google/Chrome/Application/chrome.exe'].find(existsSync);

const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.json': 'application/json', '.glb': 'model/gltf-binary', '.jpg': 'image/jpeg' };
const server = createServer(async (req, res) => {
  const path = join(site, decodeURIComponent(new URL(req.url, 'http://x').pathname));
  const file = path.endsWith(sep) ? join(path, 'index.html') : path;
  try {
    if (!file.startsWith(site)) throw new Error('outside');
    const body = await readFile(file);
    res.writeHead(200, { 'content-type': TYPES[extname(file)] ?? 'application/octet-stream' });
    res.end(body);
  } catch {
    res.writeHead(404);
    res.end();
  }
});
await new Promise((r) => server.listen(0, '127.0.0.1', r));
await mkdir(shots, { recursive: true });

const browser = await puppeteer.launch({ executablePath: chrome, headless: true,
  args: ['--enable-gpu', '--ignore-gpu-blocklist'].concat(process.platform === 'linux' ? ['--use-angle=gl-egl'] : []), protocolTimeout: 900000 });
const page = await browser.newPage();
await page.setViewport({ width: 960, height: 540 });
const problems = [];
page.on('console', (m) => { if (['error', 'warn', 'warning'].includes(m.type())) problems.push(m.text()); });
page.on('pageerror', (e) => problems.push(e.message));
page.on('response', (r) => { if (r.status() >= 400) problems.push(`${r.status()} ${r.url()}`); });

await page.goto(`http://127.0.0.1:${server.address().port}/`);
await page.waitForFunction('window.walkthrough?.ready', { timeout: 600000, polling: 1000 });
const clashes = await page.evaluate(() => window.walkthrough.routeClashes());
const names = await page.$$eval('#go button', (bs) => bs.map((b) => b.textContent));
for (const [i, name] of names.entries()) {
  await page.evaluate((n) => window.walkthrough.go(n), name);
  await new Promise((r) => setTimeout(r, 2000));
  await page.screenshot({ path: join(shots, `${String(i + 1).padStart(2, '0')}-${name.replace(/[^A-Za-z0-9]+/g, '-')}.png`) });
}
if (process.argv.includes('--tour')) { // play the whole guided tour
  await page.click('#tour');
  await page.waitForFunction(() => document.getElementById('tour').textContent.includes('Guided'), { timeout: 900000, polling: 2000 });
}
console.log('rooms', names.length, '| route clashes', JSON.stringify(clashes), '| problems', problems.length, problems.slice(0, 8));
await browser.close();
server.close();
process.exit(clashes.length || problems.length ? 1 : 0);
