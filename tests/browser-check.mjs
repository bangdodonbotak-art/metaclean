import { chromium } from 'playwright-core';
const BASE = 'http://127.0.0.1:8765/';
const browser = await chromium.connectOverCDP('http://127.0.0.1:9222');
for (const vp of [{ width: 1280, height: 800 }, { width: 375, height: 812 }]) {
  const ctx = await browser.newContext({ viewport: vp });
  const page = await ctx.newPage();
  const errors = [];
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
  page.on('pageerror', e => errors.push('PAGEERROR: ' + e.message));
  await page.goto(BASE, { waitUntil: 'load', timeout: 60000 });
  await page.waitForTimeout(1500);
  const info = await page.evaluate(() => ({
    title: document.title,
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
    overflowX: document.documentElement.scrollWidth > window.innerWidth,
    hasDropzone: !!document.querySelector('#dropzone'),
    h1: document.querySelector('h1')?.innerText?.slice(0, 80),
  }));
  console.log(vp.width + 'px', JSON.stringify(info), 'consoleErrors=', JSON.stringify(errors));
  await page.screenshot({ path: `/tmp/metaclean-${vp.width}.png` });
  await ctx.close();
}
await browser.close();
console.log('BROWSER_CHECK_DONE');
