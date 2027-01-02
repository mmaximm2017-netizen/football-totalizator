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
      assert.ok(await page.evaluate(() => Array.from(document.styleSheets).some(
        sheet => sheet.href && new URL(sheet.href).pathname === "/static/css/home.css" && sheet.cssRules.length > 0
      )), "Missing home stylesheet");
      await page.locator("#skeleton-loader.hidden").waitFor({state:"attached"});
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
      const picker = page.getByRole('navigation', {name:'Игровые дни'});
      const track = picker.locator('.match-days-track');
      const selected = track.locator('a[aria-current="page"]');
      const cards = page.locator('.match-card-v2');
      const checkDates = async (dates, selectedDate) => {
        assert.deepEqual(await track.locator('time').evaluateAll(nodes => nodes.map(n => n.dateTime)), dates);
        assert.equal(await selected.locator('time').getAttribute('datetime'), selectedDate);
        assert.equal(await selected.locator('.match-day-number').innerText(), selectedDate.slice(-2));
        assert.equal((await picker.innerText()).trim(), (await track.innerText()).trim(), 'Only date choices are shown');
        const fullDate = await selected.getAttribute('title');
        assert.ok(await page.getByRole('region', {name:`Матчи на ${fullDate}`, exact:true}).isVisible());
        const panel = await picker.boundingBox();
        const box = await selected.boundingBox();
        assert.ok(panel && panel.height <= 58, `Single-row day picker height: ${panel?.height}px`);
        assert.ok(box && box.width >= 44 && box.height >= 44, 'Day has a full touch target');
        assert.ok(box && box.x >= 0 && box.x + box.width <= width + 1, 'Selected date is in view');
        assert.ok(box.y - panel.y >= 6 && panel.y + panel.height - (box.y + box.height) >= 6,
          'Date row clears the glass rim above and below');
        const labelInset = await selected.locator('time').evaluate(tile => {
          const face = tile.getBoundingClientRect();
          return Math.min(tile.firstElementChild.getBoundingClientRect().top - face.top,
            face.bottom - tile.lastElementChild.getBoundingClientRect().bottom);
        });
        assert.ok(labelInset >= 3, 'Month and weekday sit inside the selected tile');
        const visibleDays = await track.evaluate(el => {
          const viewport = el.getBoundingClientRect();
          return Array.from(el.querySelectorAll('a')).filter(link => {
            const rect = link.getBoundingClientRect();
            return rect.left >= viewport.left - 1 && rect.right <= viewport.right + 1;
          }).length;
        });
        assert.equal(visibleDays, Math.min(5, dates.length), 'Whole day tiles fit across the rail');
      };
      const openDay = async date => {
        await track.locator(`a[href*="day=${date}"]`).click();
        await page.waitForURL(url => url.searchParams.get('day') === date);
        await ready();
      };
      const switchTournament = async tid => {
        await tournament.click();
        await page.locator(`.tournament-item[data-tid="${tid}"]`).click();
        await page.waitForURL(url => url.searchParams.get('tid') === String(tid));
        await ready();
      };
      const checkPinnedDays = async league => {
        for (const surface of [picker, nav]) {
          const glass = await surface.evaluate(el => {
            const face = getComputedStyle(el, '::before');
            return [getComputedStyle(el).backgroundColor, face.backgroundColor, face.backdropFilter];
          });
          assert.deepEqual(glass, ['rgba(0, 0, 0, 0)', 'rgba(255, 255, 255, 0.28)', 'blur(3px) saturate(1.25)']);
        }
        if (league === 'cup') {
          const background = el => getComputedStyle(el).backgroundColor;
          const button = cards.first().locator('.stepper-btn:enabled').first();
          assert.equal(await selected.locator('time').evaluate(background), await button.evaluate(background),
            'Selected Cup day has the same lime fill as the score controls');
        } else {
          const labelColors = await selected.locator('time > span').evaluateAll(labels =>
            labels.map(label => getComputedStyle(label).color));
          assert.deepEqual(labelColors, Array(3).fill('rgb(213, 43, 30)'), 'Month, number and weekday use RPL red');
        }
        const header = page.locator('.header');
        const headerBox = await header.boundingBox();
        const panel = await picker.boundingBox();
        const firstCard = await cards.first().boundingBox();
        const gap = panel.y - (headerBox.y + headerBox.height);
        assert.ok(gap >= 0 && gap <= 8, 'Day picker is directly below the header');
        const bottom = await page.evaluate(() => document.scrollingElement.scrollHeight - innerHeight);
        assert.ok(bottom > 300, 'Fixture includes a scrollable matchday');
        for (const top of [bottom, 145]) {
          await page.evaluate(y => window.scrollTo({top:y, behavior:'instant'}), top);
          assert.ok(Math.abs((await picker.boundingBox()).y - panel.y) <= 1, 'Day picker stays pinned');
          assert.ok(Math.abs((await header.boundingBox()).y - headerBox.y) <= 1, 'Header stays pinned');
          assert.ok(Math.abs(firstCard.y - (await cards.first().boundingBox()).y - top) <= 1, 'Cards scroll');
          assert.ok(await selected.evaluate(link => {
            const rect = link.getBoundingClientRect();
            return link.contains(document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2));
          }), 'Dates remain tappable over the cards');
        }
        await page.screenshot({path:`test-results/site-journey/match-days-pinned-${league}-${width}.png`,animations:'disabled'});
        const refracted = await picker.screenshot({animations:'disabled'});
        const flat = await page.addStyleTag({content:'.match-days.glass-nav::after {backdrop-filter:saturate(1.35)}'});
        const plain = await picker.screenshot({animations:'disabled'});
        await flat.evaluate(el => el.remove());
        assert.ok(!refracted.equals(plain), 'Glass rim visibly refracts the match card underneath');
      };

      await tournament.click({trial:true});
      await tournament.evaluate(button => button.addEventListener('pointerdown', () => {
        const animation = button.querySelector('.tournament-glint').getAnimations()[0];
        animation.pause();
        animation.currentTime = 84;
      }, {once:true}));
      await tournament.hover();
      await page.mouse.down();
      assert.equal(await tournament.locator('.tournament-glint').evaluate(el =>
        el.getAnimations()[0]?.playState), 'paused');
      await tournament.screenshot({path:`test-results/site-journey/glint-${width}.png`});
      await page.mouse.up();
      await page.locator('[data-tournament-sheet-close]').click();
      await checkDates(fixture.rpl_dates, fixture.today);
      assert.equal(await track.evaluate(el => el.scrollWidth > el.clientWidth), true);
      assert.equal(await cards.count(), 1);
      await track.hover();
      await page.mouse.wheel(await track.evaluate(el => el.scrollWidth), 0);
      await page.waitForFunction(() => {
        const rail = document.querySelector('.match-days-track');
        return rail.scrollWidth - rail.clientWidth - rail.scrollLeft <= 1;
      });
      assert.equal(await selected.locator('time').getAttribute('datetime'), fixture.today);
      await selected.focus();
      await page.keyboard.press('Home');
      await page.keyboard.press('Enter');
      await page.waitForURL(url => url.searchParams.get('day') === fixture.rpl_dates[0]);
      await ready();
      assert.deepEqual(await cards.evaluateAll(nodes => nodes.map(n => Number(n.dataset.matchId))), fixture.first_ids);
      assert.equal(await page.locator('.match-card-v2.finished').count(), 2);
      await cards.first().locator('[data-bets-sheet]').click();
      const sheet = page.locator('[data-bets-sheet-panel]');
      await sheet.locator('.bets-compact-match').waitFor();
      await sheet.screenshot({path:`test-results/site-journey/glass-bets-${width}.png`,animations:'disabled'});
      await sheet.locator('[data-bets-sheet-close]').click();
      await openDay(fixture.rpl_dates.at(-1));
      await checkDates(fixture.rpl_dates, fixture.rpl_dates.at(-1));
      assert.equal(await cards.count(), 1);
      await page.goBack();
      await ready();
      await checkDates(fixture.rpl_dates, fixture.rpl_dates[0]);

      await switchTournament(fixture.cup_tid);
      await checkDates(fixture.cup_dates, fixture.tomorrow);
      assert.equal(await cards.count(), 4);
      assert.equal(await cards.first().getAttribute('data-league'), 'rcup');
      await page.screenshot({path:`test-results/site-journey/match-days-cup-${width}.png`,animations:'disabled'});
      await checkPinnedDays('cup');
      await openDay(fixture.cup_dates[0]);
      assert.equal(await cards.first().getAttribute('data-finished'), '1');
      await switchTournament(fixture.tid);
      await openDay(fixture.tomorrow);
      await checkDates(fixture.rpl_dates, fixture.tomorrow);
      await page.screenshot({path:`test-results/site-journey/match-days-rpl-${width}.png`,animations:'disabled'});
      await checkPinnedDays('rpl');
      await page.evaluate(() => window.scrollTo({top:0, behavior:'instant'}));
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
      // Hold the success callback until the real deadline timer closes the card.
      await page.evaluate(() => {
        const original = window.setTimeout;
        window.setTimeout = function (callback, delay, ...args) {
          if (delay === 800 && document.querySelector('.save-success-pulse')) {
            window.finishSave = callback;
            window.setTimeout = original;
            return 0;
          }
          return original.call(window, callback, delay, ...args);
        };
      });
      const saved=page.waitForResponse(r=>r.request().method()==='POST' && new URL(r.url()).pathname==='/');
      await page.locator(`button[type=submit][form=predict-form-${fixture.mid}]`).click();
      const responseSaved = await saved;
      assert.equal(responseSaved.status(), 200);
      assert.equal((await responseSaved.json()).ok, true);
      assert.equal(new URL(responseSaved.url()).searchParams.get('tid'), String(fixture.tid));
      await ready();
      const receipt = page.locator('.prediction-receipt');
      await page.getByText('Прогноз сохранён · 2:1', {exact:true}).waitFor();
      assert.ok((await receipt.boundingBox()).y + (await receipt.boundingBox()).height <= (await nav.boundingBox()).y);
      await page.screenshot({path:`test-results/site-journey/receipt-${width}.png`});
      await page.screenshot({path:`test-results/site-journey/saved-${width}.png`,fullPage:true,animations:'disabled'});
      await card.locator('[data-deadline]').first().evaluate(timer => {
        timer.dataset.deadline = new Date(0).toISOString();
      });
      await page.waitForFunction(() => document.querySelector('.save-success-pulse')?.dataset.deadlineClosed === '1');
      await page.evaluate(() => window.finishSave());
      assert.equal(await card.locator('.save-btn-v2').isDisabled(), true);
      assert.equal(await card.locator('.stepper-btn:enabled, .score-input-v2:enabled').count(), 0);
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
