// Run against the local studio from the repository root. Never POST to the real scheduler.
const { chromium } = require('playwright-core')
const { AxeBuilder } = require('@axe-core/playwright')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const url = 'http://127.0.0.1:8765/'
const out = '.cache/ui'
fs.mkdirSync(out, {recursive:true})

async function check(browser) {
  const context=await browser.newContext({viewport:{width:1440,height:940},reducedMotion:'reduce',acceptDownloads:true})
  const page=await context.newPage()
  const errors=[]
  const requests=[]
  const reports=new Set()
  const $=s=>page.locator(s).first()
  const click=s=>$(s).click()
  const snap=async (name)=>page.screenshot({path:path.join(out,name+'.png')})
  const resize=async(width,height)=>page.setViewportSize({width,height})
  const checkLayout=async(name)=>{
    const bad=await page.evaluate(()=>{
      const html=document.documentElement
      const issues=Array.from(document.querySelectorAll('header,.stack,.actions,.panel,.feature-info,.short-row,.meta,.toolbar,.overview,nav,dialog[open],#pane,form,main,h1,h2,h3,.details-body,.bar,.clock,.info,.trend-row,.record,.btn,.quiet')).filter(
        item=>item.scrollWidth>item.clientWidth+2 && item.clientWidth
      ).map(item=>item.className || item.nodeName)
      if(html.scrollWidth>innerWidth)issues.push('page')
      return issues
    })
    if(bad.length) errors.push(`${name} ${page.viewportSize().width}px overflow on ${bad.join(', ')}`)
  }
  async function audit(name) {
    const result=await new AxeBuilder({page}).withTags(['wcag2a','wcag2aa','wcag21a','wcag21aa','wcag22aa']).analyze()
    result.violations.forEach(v=>{
      const first=v.nodes[0]
      reports.add(`${v.id} ${name} ${first.target.join(' ')} ${first.failureSummary}`)
    })
  }
  page.on('pageerror',err=>errors.push(err.message))
  page.setDefaultTimeout(6000)
  const original=await (await context.request.get(url+'api/studio')).json()
  let fixture=structuredClone(original), reject=false, outage=false
  // Include an exported example (the production day's output or the trial) to test playback.
  const sample=original.jobs.find(job=>job.bytes && job.story?.scenes && job.files.includes('timing.json'))
  assert(sample, 'This browser walkthrough needs one completed Short')
  await context.route('**/*', async route=>{
    const req=route.request()
    if(!req.url().startsWith(url)) {errors.push('unexpected network request');return route.abort()}
    if(req.url()===url+'api/studio')return outage ? route.fulfill({status:503,json:{}}) : route.fulfill({json:fixture})
    if(req.url()===url+'api/settings'){
      const change=req.postDataJSON()
      assert.equal(req.headers()['x-csrf-token'],original.csrf)
      assert(req.headers()['idempotency-key'])
      requests.push(change)
      if(reject) return route.fulfill({status:503,json:{error:'Check Windows Task Scheduler and try again.'}})
      Object.assign(fixture,change)
      return route.fulfill({json:fixture})
    }
    if(req.method()!=='GET') {errors.push('unexpected request method');return route.abort()}
    await route.continue()
  })
  await page.goto(url)
  await $('h1').waitFor()
  await page.evaluate(()=>document.fonts.ready)
  const [hour,minute]=original.time.split(':')
  assert.equal(await $('.clock strong').textContent(),`${Number(hour)%12 || 12}:${minute} ${Number(hour)<12?'AM':'PM'}`)
  await audit('home')
  // Simulate the studio tab returning to the foreground while a button has focus.
  const wake=()=>page.evaluate(()=>document.dispatchEvent(new Event('visibilitychange')))
  async function refreshWhileFiltering(field) {
    await $(field).focus()
    fixture.observations++
    const reply=page.waitForResponse(resp=>resp.url()===url+'api/studio')
    await wake()
    await reply
    await page.waitForFunction(()=>!document.querySelector('[aria-busy=true]'))
    assert(await $(field).evaluate(el=>el===document.activeElement))
  }
  await $('[data-do=refresh]').focus()
  fixture.time='12:34'
  await wake()
  await page.getByText('12:34 PM').waitFor()
  assert(await $('[data-do=refresh]').evaluate(el=>el===document.activeElement))
  outage=true
  await wake()
  await $('#offline:not(:empty)').waitFor()
  await snap('stale')
  outage=false
  fixture.time=original.time
  await wake()
  await $('#offline:empty').waitFor({state:'attached'})
  const widths=[320,360,375,390,430,600,720,721,768,899,901,960,1024,1101,1280,1440]
  for(const key of ['overview','library','trends','activity']) {
    await click(`nav [href="#${key}"]`)
    await $(`nav [href="#${key}"][aria-current]`).waitFor()
    for(const w of widths){ await resize(w, w>=720?900:780); await checkLayout(key) }
    if(key==='library'){
      await click('[data-do=grid]')
      await $('input').fill('unmatchedword123')
      await click('[data-do=clear]')
      await checkLayout('grid')
      await click('[data-do=list]')
      await $('input').fill(sample.title.slice(0,10))
      await $('input').evaluate(el=>el.setSelectionRange(2,6))
      await refreshWhileFiltering('input')
      assert.deepEqual(await $('input').evaluate(el=>[el.selectionStart,el.selectionEnd]),[2,6])
      assert(await $('.short-row').isVisible())
    }
    if(key==='trends' && original.ranked.length) {
      const region=fixture.ranked[0].regions[0]
      await $('select').selectOption(region)
      await refreshWhileFiltering('select')
      assert.equal(await $('select').inputValue(),region)
      assert.equal(await page.locator('.trend-row').count(),fixture.ranked.filter(t=>t.regions.includes(region)).length)
      await $('input').fill('unmatchedword123')
      await click('[data-do=clear]')
      assert.equal(await page.locator('.trend-row').count(),fixture.ranked.length)
      assert.equal(await $('.trend-row a').getAttribute('href'),fixture.ranked[0].url)
    }
    if(key!=='overview')await audit(key)
  }
  await click('nav [href="#overview"]')
  await resize(390,844)
  await audit('mobile')
  assert.equal(await $('.player').evaluate(el=>getComputedStyle(el).transitionDuration),'0s')
  for(const [w,h] of [[390,844],[320,568],[768,1024],[844,390],[1280,800]]) {
    await resize(w,h)
    const opener=`[data-do=play][data-day="${sample.day}"]`
    await click(opener)
    await page.waitForFunction(()=>document.querySelector('video')?.currentTime>0)
    await click('button.cue[data-index="2"]')
    await page.waitForFunction(()=>document.querySelector('video')?.currentTime>3)
    await checkLayout('player')
    await click('#tab-sources')
    assert.equal(await $('.reference a').getAttribute('href'),sample.story.sources[0].url)
    await page.keyboard.press('ArrowRight')
    await $('.file-list').waitFor()
    await checkLayout('files')
    if(w===390 || w===1280)await audit('details')
    if(w===390) {
      await snap('files-mobile')
      for(const [name,selector] of [['short.mp4','.dialog-bottom a'], ['captions.srt','a[href*="captions.srt"]'], ['cover.png','a[href*="cover.png"]']]) {
        const [download]=await Promise.all([page.waitForEvent('download'),click(selector)])
        assert.equal(download.suggestedFilename(),name)
        assert(fs.readFileSync(await download.path()).equals(fs.readFileSync(path.join('output',sample.day,name))))
      }
    }
    await page.keyboard.press('Escape')
    await $('dialog').waitFor({state:'hidden'})
    assert(await $(opener).evaluate(el=>el===document.activeElement))
  }
  await click('.automation [data-do=settings]')
  await audit('settings')
  await $('#at').fill('11:17')
  await click('form .actions [data-do=close]')
  assert.equal(requests.length,0)
  await resize(320,650)
  await click('.automation [data-do=settings]')
  await $('#at').fill('00:01')
  await checkLayout('settings')
  reject=true
  await click('[type=submit]')
  await $('form [role=alert]:not(:empty)').waitFor()
  await snap('rejected')
  reject=false
  await click('[type=submit]')
  await $('dialog').waitFor({state:'hidden'})
  assert.equal(await $('.clock strong').textContent(),'12:01 AM')
  assert(await $('.automation [data-do=settings]').evaluate(el=>el===document.activeElement))
  fixture.paused=false
  await click('[data-do=pause]')
  await page.getByRole('button',{name:'Resume'}).waitFor()
  await checkLayout('paused')
  await snap('paused')
  await click('[data-do=pause]')
  await page.getByRole('button',{name:'Pause'}).waitFor()
  assert.deepEqual(requests,[{time:'00:01'},{time:'00:01'},{paused:true},{paused:false}])
  fixture.jobs=[{...sample, day:fixture.today, topic:'new',title:'International'.repeat(25)}]
  await page.reload()
  await $('.hero').waitFor()
  await checkLayout('long title')
  await page.evaluate(()=>window.scrollTo(0,0))
  await snap('generic')
  fixture.jobs[0].files=sample.files.filter(f=>f!=='timing.json')
  await page.reload()
  await click('[data-do=details]')
  await page.getByText('Scene timings are unavailable.',{exact:false}).waitFor()
  await page.keyboard.press('Escape')
  fixture.jobs=[{day:fixture.today,files:[],state:'held',note:'Sources disagree.'}]
  await page.reload()
  await page.getByText('Sources disagree.').waitFor()
  await page.evaluate(()=>window.scrollTo(0,0))
  assert.equal(await page.locator('a[download]').count(),0)
  await snap('held')
  fixture={...fixture,jobs:[],weekly:null,ranked:[],activity:[],scheduled:false}
  await page.reload()
  await page.getByText('No Shorts yet').waitFor()
  await checkLayout('empty')
  await snap('empty')
  outage=true
  await page.reload()
  await $('main .empty').waitFor()
  outage=false
  fixture=original
  await click('[data-do=refresh]')
  await $('.automation').waitFor()
  await context.close()
  console.log('Playback, seek, downloads, keyboard, filtering, states and isolated schedule interactions passed.')
  console.log('Layout and JavaScript errors',errors,'Accessibility issues',[...reports])
  assert.equal(errors.length+reports.size,0)
}
;(async()=>{
  const browser=await chromium.launch({executablePath:process.env.STUDIO_BROWSER || 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',args:['--disable-gpu']})
  try {await check(browser)} finally {await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1})
