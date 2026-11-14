const { chromium } = require('~/path');
(async () => {
  let b;
  try { b = await chromium.launch({ channel: 'chrome', headless: true }); }
  catch (e) { console.log('chrome channel failed:', String(e).split('\n')[0]); b = await chromium.launch({ headless: true }); }
  const p = await b.newPage({ viewport: { width: 1600, height: 900 } });
  await p.goto(process.argv[2], { waitUntil: 'networkidle', timeout: 45000 });
  await p.waitForTimeout(2500);
  await p.screenshot({ path: process.argv[3] });
  console.log('title:', await p.title());
  await b.close();
})().catch(e => { console.log('ERR', String(e).split('\n')[0]); process.exit(1); });
