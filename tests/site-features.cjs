'use strict';

// Run from the repository with Playwright available: node tests/site-features.cjs
// An optional CHROMIUM_PATH points to a system browser instead of Playwright's.
const assert = require('node:assert/strict');
const { createServer } = require('node:http');
const { readFile } = require('node:fs/promises');
const path = require('node:path');
const { chromium } = require('playwright');

const files = path.resolve(__dirname, '..', 'docs');
const types = {
  '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.js': 'application/javascript',
  '.webp': 'image/webp', '.png': 'image/png', '.jpg': 'image/jpeg', '.svg': 'image/svg+xml',
  '.woff2': 'font/woff2',
};
const server = createServer(async (request, response) => {
  const uri = new URL(request.url, 'http://localhost');
  const relative = uri.pathname.slice('/homepage/'.length) || 'index.html';
  if (!uri.pathname.startsWith('/homepage/') || relative.includes('..')) {
    response.writeHead(404).end();
    return;
  }
  try {
    const data = await readFile(path.join(files, relative));
    response.writeHead(200, { 'content-type': types[path.extname(relative)] || 'application/octet-stream' }).end(data);
  } catch {
    response.writeHead(404).end();
  }
});
const start = () => new Promise(resolve => server.listen(0, '127.0.0.1', resolve));

(async () => {
  let browser;
  try {
    await start();
    const base = 'http://127.0.0.1:' + server.address().port + '/homepage/';
    browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
    const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
    const page = await context.newPage();
    const pageErrors = [];
    const failedAssets = [];
    page.on('pageerror', error => pageErrors.push(error.message));
    page.on('response', response => {
      if (response.url().startsWith(base) && response.status() >= 400) failedAssets.push(response.url());
    });
    const cards = page.locator('#program-grid .program');
    const checkCards = async expected => assert.deepEqual(await cards.locator('h3').allTextContents(), expected);
    await page.goto(base, { waitUntil: 'networkidle' });
    await checkCards(['사고력 수학', '교과 수학', '독서 · 문해력']);
    assert.match(await page.locator('#program-status').textContent(), /수업 3개/);
    assert.match(await page.locator('#recruitment-list').textContent(), /현재 게시된 모집 안내가 없어요/);
    assert.equal(await page.locator('#recruitment-list [href*="224463545474"]').count(), 1);

    await page.locator('[data-filter="초등 중학년"],[data-filter="middle"]').click();
    await checkCards(['교과 수학', '독서 · 문해력']);
    await page.locator('[data-course-filter="thinking"]').click();
    await checkCards([]);
    assert.match(await page.locator('.program-empty').textContent(), /공개 수업이 없어요/);
    await page.locator('.program-empty button').click();
    await checkCards(['사고력 수학', '교과 수학', '독서 · 문해력']);
    assert.equal(await page.evaluate(() => document.activeElement.dataset.filter), await page.locator('[data-filter]').first().getAttribute('data-filter'));

    await page.locator('[data-filter="초등 중학년"],[data-filter="middle"]').click();
    await page.locator('[data-program="math"]').first().click();
    await checkCards(['교과 수학']);
    assert.match(page.url(), /grade=middle&course=math#programs$/);
    await page.reload();
    await checkCards(['교과 수학']);
    await page.locator('#program-math summary').click();
    assert.equal(await page.locator('#program-math details').getAttribute('open'), '');
    assert.match(await page.locator('#program-math details').textContent(), /현재 공개된 모집 시간표가 없어요/);
    await page.locator('#program-math a').click();
    assert.match(page.url(), /consult=math&consultGrade=middle#contact$/);
    assert.match(await page.locator('#consult-context').textContent(), /초등 중학년 · 교과 수학/);
    assert.equal(await page.locator('a[data-phone]').first().getAttribute('href'), 'tel:01035947222');
    assert.equal(await page.locator('#consult-request').isVisible(), false);
    assert.equal(await page.locator('#consult-request').getAttribute('href'), null);
    assert.equal(await page.locator('#consult-copy').isVisible(), true);
    await page.locator('#consult-copy').click();
    await page.waitForFunction(() => document.querySelector('#consult-status')?.textContent);
    assert.match(await page.locator('#consult-status').textContent(), /복사했어요|교과 수학 수업의 상담/);
    await page.goBack();
    assert.equal(await page.locator('#consult-context').isVisible(), false);
    await checkCards(['교과 수학']);
    assert.equal(await page.locator('#program-math details').getAttribute('open'), '');
    await page.goForward();
    assert.match(await page.locator('#consult-context').textContent(), /초등 중학년 · 교과 수학/);
    await page.locator('[data-course-filter="reading"]').click();
    assert.equal(await page.locator('#consult-context').isVisible(), false);
    assert.equal(new URL(page.url()).searchParams.has('consult'), false);
    await checkCards(['독서 · 문해력']);
    await page.locator('.menu-toggle').click();
    assert.equal(await page.locator('#nav').isVisible(), true);
    await page.keyboard.press('Escape');
    assert.equal(await page.locator('#nav').isVisible(), false);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    assert.deepEqual(pageErrors, []);
    assert.deepEqual(failedAssets, []);

    // Dates inclusive across Korea midnight; no real public notice or form call is made.
    const testContext = await browser.newContext();
    await testContext.route('**/*', route => route.request().url().startsWith(base) ? route.continue() : route.abort());
    await testContext.addInitScript(() => {
      const RealDate = Date;
      class FixedDate extends RealDate {
        constructor(...args) { super(...(args.length ? args : ['2026-12-08T15:00:00Z'])); }
        static now() { return new RealDate('2026-12-08T15:00:00Z').valueOf(); }
      }
      window.Date = FixedDate;
      const format = Intl.DateTimeFormat.prototype.formatToParts;
      Intl.DateTimeFormat.prototype.formatToParts = function (date) {
        return format.call(this, date ?? new FixedDate());
      };
      let academy;
      Object.defineProperty(window, 'ACADEMY', {
        configurable: true,
        set(data) {
          academy = data;
          const publish = (title, openOn, closeOn, spec = {}) => ({ title, openOn, closeOn, ...spec });
          academy.recruitment = [
            publish('동일한 시작·마감일 테스트', '2026-12-09', '2026-12-09', { programId: 'math', grades: ['middle'], schedule: '테스트 수요일 3시' }),
            publish('예정 테스트', '2026-12-10', '2026-12-11'),
            publish('종료 테스트', '2026-12-01', '2026-12-08'),
            publish('잘못된 날짜 테스트', '2026-11-31', '2026-12-09'),
          ];
          academy.consultationUrl = 'https://example.invalid/form?existing=1';
        },
        get() { return academy; },
      });
    });
    const testPage = await testContext.newPage();
    await testPage.goto(base + '?grade=middle&course=math&consult=math&consultGrade=middle#contact');
    assert.deepEqual(await testPage.locator('.recruitment-status').allTextContents(), ['모집 예정', '모집 중', '모집 종료']);
    assert.equal(await testPage.locator('.recruitment-title').filter({ hasText: '잘못된 날짜 테스트' }).count(), 0);
    assert.match(await testPage.locator('#program-math details').textContent(), /테스트 수요일 3시/);
    assert.equal(await testPage.locator('#consult-request').getAttribute('href'), 'https://example.invalid/form?existing=1&course=math&grade=middle');

    console.log('PASS: program filters, empty-state reset, deep-link navigation, details, consultation, and Korea-dated recruitment.');
  } finally {
    await browser?.close();
    server.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
