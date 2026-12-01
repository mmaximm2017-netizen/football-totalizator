const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {execFileSync} = require('node:child_process');
const AxeBuilder = require('@axe-core/playwright').default;

(async () => {
  const browser = await chromium.launch({headless:true});
  try {
    for (const [width,height] of [[393,740],[360,800]]) {
      execFileSync('python', ['tests/browser/journey_fixture.py','seed']);
      const fixture = JSON.parse(fs.readFileSync('test-results/site-journey/fixture.json'));
      const context = await browser.newContext({viewport:{width,height}});
      const page = await context.newPage();
      const ready = () => page.waitForFunction(() => {
        const splash=document.getElementById('app-splash');
        const hidden=!splash || (() => {
          const style=getComputedStyle(splash);
          return style.display==='none' || style.visibility==='hidden' || Number(style.opacity)===0;
        })();
        // page-transition is the content container, not an overlay.
        const content=document.getElementById('page-transition');
        return hidden && (!content || Number(getComputedStyle(content).opacity)>=0.99);
      });
      const errors=[];
      const accessibility = async name => {
        const scan=await new AxeBuilder({page}).withTags(['wcag2a','wcag21a']).analyze();
        fs.writeFileSync(`test-results/site-journey/accessibility-${name}-${width}.json`,JSON.stringify(scan,null,2));
        assert.deepEqual(scan.violations.map(v=>({id:v.id,nodes:v.nodes.map(n=>n.target)})),[]);
      };
      page.on('pageerror', e=>errors.push(e.message));
      await page.goto('http://localhost:8766/register');
      await accessibility('register');
      await page.getByLabel('Логин', {exact:true}).fill(fixture.username);
      await page.getByLabel('Пароль', {exact:true}).fill('browser-test-password');
      await page.getByLabel('Инвайт-код', {exact:true}).fill(process.env.INVITE_CODE);
      await page.locator('button[type=submit]').click();
      await page.waitForURL('**/login');
      await accessibility('login');
      await page.getByLabel('Логин', {exact:true}).fill(fixture.username);
      await page.getByLabel('Пароль', {exact:true}).fill('browser-test-password');
      await page.locator('button[type=submit]').click();
      await page.waitForURL(url=>url.pathname==='/');
      await page.goto(`http://localhost:8766/?tid=${fixture.tid}`);
      await ready();
      await accessibility('matches');
      const nav = page.getByRole('navigation', {name:'Основная навигация'});
      await nav.screenshot({path:`test-results/site-journey/glass-nav-${width}.png`});
      // A striped backdrop makes optical displacement measurable even on a short fixture page.
      const stripes = await page.addStyleTag({content:
        'body::after {content:"";position:fixed;inset:auto 0 0;height:100px;z-index:99998;' +
        'pointer-events:none;background:repeating-linear-gradient(45deg,#3677df 0 6px,#fafafa 6px 12px)}'});
      await page.evaluate(() => document.fonts.ready);
      const refracted = await nav.screenshot({animations:'disabled'});
      const flat = await page.addStyleTag({content:'.glass-nav::after {backdrop-filter:saturate(1.35)}'});
      const plain = await nav.screenshot({animations:'disabled'});
      assert.ok(!refracted.equals(plain), 'Glass rim visibly displaces the background');
      await flat.evaluate(el => el.remove());
      await stripes.evaluate(el => el.remove());
      await nav.getByRole('link', {name:'Таблица'}).click();
      await page.waitForURL(url => url.pathname === '/table');
      await ready();
      const activeTab = nav.locator('a.active');
      assert.equal((await activeTab.innerText()).trim(), 'Таблица');
      await page.screenshot({path:`test-results/site-journey/glass-table-${width}.png`,animations:'disabled'});
      await nav.getByRole('link', {name:'Матчи'}).click();
      await page.waitForURL(url => url.pathname === '/');
      await ready();
      const tournament=page.locator('[data-tournament-sheet-open]');
      await tournament.focus();
      await page.keyboard.press('Enter');
      assert.equal(await tournament.getAttribute('aria-expanded'),'true');
      assert.equal(await page.locator('[data-tournament-sheet-close]').evaluate(el=>document.activeElement===el),true);
      await accessibility('tournament-dialog');
      await page.keyboard.press('Shift+Tab');
      assert.equal(await page.locator('.tournament-item').last().evaluate(el=>document.activeElement===el),true);
      await page.keyboard.press('Tab');
      assert.equal(await page.locator('[data-tournament-sheet-close]').evaluate(el=>document.activeElement===el),true);
      await page.keyboard.press('Escape');
      assert.equal(await tournament.evaluate(el=>document.activeElement===el),true);
      const day=page.locator('button.day-header-v2').first();
      await day.focus();
      const expanded=await day.getAttribute('aria-expanded');
      await page.keyboard.press('Enter');
      assert.notEqual(await day.getAttribute('aria-expanded'),expanded);
      if(await day.getAttribute('aria-expanded')==='false') await day.press('Enter');
      const card = page.locator(`.match-card-v2[data-match-id="${fixture.mid}"]`);
      for (const [name, goals] of [['home_goals', 2], ['away_goals', 1]]) {
        const stepper = card.locator('[data-stepper]').filter({has: page.locator(`[name="${name}"]`)});
        const input = stepper.locator('input');
        await input.fill(String(goals));
        await stepper.locator('[data-step="1"]').click();
        assert.equal(await input.inputValue(), String(goals + 1));
        await stepper.locator('[data-step="-1"]').click();
        assert.equal(await input.inputValue(), String(goals));
      }
      const saved=page.waitForResponse(r=>r.request().method()==='POST' && new URL(r.url()).pathname==='/');
      await page.locator(`button[type=submit][form=predict-form-${fixture.mid}]`).click();
      assert.equal((await saved).status(),200);
      await ready();
      await page.screenshot({path:`test-results/site-journey/saved-${width}.png`,fullPage:true,animations:'disabled'});
      execFileSync('python', ['tests/browser/journey_fixture.py','finish']);
      await page.goto(`http://localhost:8766/match/${fixture.mid}/predictions`);
      await ready();
      const result=page.locator('.prediction-row').filter({hasText:fixture.username});
      assert.equal(await result.count(),1);
      assert.match(await result.innerText(),/10/);
      await accessibility('result');
      await page.screenshot({path:`test-results/site-journey/result-${width}.png`,fullPage:true,animations:'disabled'});
      const stolen=(await context.cookies()).find(c=>c.name==='session');
      const csrf=await page.locator('form[action="/logout"] input[name=csrf_token]').inputValue();
      assert.equal((await context.request.post('http://localhost:8766/logout',{form:{csrf_token:csrf}})).status(),200);
      const replay=await browser.newContext();
      await replay.addCookies([stolen]);
      const response=await replay.request.get('http://localhost:8766/profile',{maxRedirects:0});
      assert.equal(response.status(),302);
      assert.match(response.headers().location,/login/);
      assert.deepEqual(errors,[]);
      await replay.close();
      await context.close();
    }
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});
