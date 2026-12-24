import { $, icon, control, empty, time } from './ui.js'
import { pages, heading, overview, library, trends, activity, filters, libraryResults, trendResults } from './screens.js'
import { scheduleDialog, detailsDialog, switchPanel, seek, copy } from './dialogs.js'

const main=$('main'), modal=$('dialog')
const views={overview,library,trends,activity}
const route=()=>Object.hasOwn(views,location.hash.slice(1)) ? location.hash.slice(1) : 'overview'
let data, saving=false, refreshing=false, timer, opener
$('nav').innerHTML=Object.entries(pages).map(([path,[label,glyph]])=>
  `<a href="#${path}">${icon(glyph)}${label}</a>`).join('')

function notify(message,failed=false) {
  const notice=$('.notice')
  clearTimeout(timer)
  notice.classList.toggle('failed',failed)
  notice.textContent=message
  timer=setTimeout(()=>notice.textContent='',failed?8000:3500)
}
function draw(restore=null) {
  const page=route()
  document.title=pages[page][0]+' · Shortflow'
  document.querySelectorAll('nav a').forEach(link=>{
    if(link.hash==='#'+page) link.setAttribute('aria-current','page')
    else link.removeAttribute('aria-current')
  })
  $('.tools').innerHTML=`<span>${icon('monitor')}${data.mode==='draft'?'Local mode':'Publishing mode'}</span>
    ${control('settings','settings','Schedule settings','aria-haspopup="dialog"')}`
  main.innerHTML=heading(page,data)+views[page](data)
  if(restore && !restore.isConnected) {
    const actions=document.querySelectorAll('.tools button, main button, main a, main input, main select')
    const field=restore.type==='search' ? $('main input[type=search]') : restore.matches('select') ? $('main select') : null
    const next=field || Array.from(actions).find(item=>item.isEqualNode(restore)) ||
      (restore.dataset.do==='refresh' ? $('[data-do=refresh]') : main)
    next.focus({preventScroll:true})
    if(restore.type==='search' && next.type==='search') next.setSelectionRange(restore.selectionStart,restore.selectionEnd)
  }
}
async function api(path,options={}) {
  const response=await fetch('/api/'+path,{signal:AbortSignal.timeout(20000),...options})
  const result=await response.json()
  if(!response.ok) throw new Error(result.error || 'Refresh the studio and try again.')
  return result
}
async function refresh(manual=false) {
  if(saving || refreshing || modal.open) return
  refreshing=true
  const snapshot=data
  const button=$('[data-do="refresh"]')
  button?.setAttribute('aria-busy','true')
  try {
    const result=await api('studio')
    if(saving || snapshot!==data || modal.open) return
    $('#offline').textContent=''
    if(manual || !data || JSON.stringify(data)!==JSON.stringify(result)){
      data=result
      draw(document.activeElement)
    }
    if(manual) {
      notify('Studio refreshed')
      $('[data-do="refresh"]').focus({preventScroll:true})
    }
  } catch {
    const problem='Can’t reach the local studio. Start Open Shortflow.cmd and try again.'
    if(!data) main.innerHTML=`<div class="panel">${empty('wifi-off','Studio unavailable',problem,'<button class="btn" data-do="refresh">Try again</button>')}</div>`
    else if(!saving && data===snapshot) $('#offline').textContent='Showing the last saved status. '+problem
  } finally {
    refreshing=false
    button?.removeAttribute('aria-busy')
  }
}
async function update(changes,trigger) {
  if(saving) return
  saving=true
  const form=$('form'), save=form?.querySelector('[type="submit"]')
  const label=trigger.innerHTML
  const focus=form ? opener : '.automation [data-do=pause]'
  if(form) $('form [role="alert"]').textContent=''
  trigger.disabled=true
  trigger.textContent=save?'Saving…':changes.paused?'Pausing…':'Resuming…'
  try {
    data=await api('settings',{method:'POST',
      headers:{'Content-Type':'application/json','X-CSRF-Token':data.csrf,'Idempotency-Key':crypto.randomUUID()},
      body:JSON.stringify(changes)})
    if(form && modal.open) modal.close()
    $('#offline').textContent=''
    draw()
    $(focus)?.focus({preventScroll:true})
    notify(changes.time ? `Schedule saved for ${time(data.time)} daily${data.paused?' · Paused':''}`
      : data.paused ? 'Automation paused' : 'Automation resumed')
  } catch(error) {
    const message=error.name==='Error'? error.message : 'Could not confirm the change. Refresh and check your schedule.'
    if(form && modal.open) $('form [role="alert"]').textContent=message
    else notify(message,true)
    trigger.disabled=false
    trigger.innerHTML=label
    trigger.focus()
  } finally { saving=false }
}
function results() {
  $('#results').innerHTML=route()==='trends'?trendResults(data):libraryResults(data)
}
main.addEventListener('input',e=>{
  if(e.target.type==='search') filters[route()]=e.target.value
  else if(e.target.matches('select')) filters.region=e.target.value
  else return
  results()
})
modal.addEventListener('submit',e=>{
  e.preventDefault()
  update({time:e.target.elements.at.value},e.submitter || $('form [type="submit"]'))
})
modal.addEventListener('cancel',e=>{ if($('form [type="submit"]:disabled')) e.preventDefault() })
document.addEventListener('click',e=>{
  const btn=e.target.closest('[data-do]')
  if(!btn) return
  const {do:action,day,tab,index}=btn.dataset
  switch(action) {
    case 'refresh': return refresh(true)
    case 'settings':
      opener=btn.closest('.automation') ? '.automation [data-do=settings]' : '.tools [data-do=settings]'
      return scheduleDialog(data)
    case 'pause': return update({paused:!data.paused},btn)
    case 'play': case 'details': case 'files': case 'sources':
      return detailsDialog(data.jobs.find(job=>job.day===day),action)
    case 'seek': return seek(index)
    case 'tab': return switchPanel(tab)
    case 'copy': return copy()
    case 'close': if(!$('form [type="submit"]:disabled')) modal.close(); break
    case 'list': case 'grid':
      filters.layout=action
      document.querySelectorAll('.switcher button').forEach(b=>b.setAttribute('aria-pressed',String(b===btn)))
      return results()
    case 'clear':
      filters[route()]=''
      if(route()==='trends') filters.region=''
      draw()
      $('input[type="search"]').focus()
  }
})
$('.skip').addEventListener('click',e=>{e.preventDefault();main.focus()})
window.addEventListener('hashchange',()=>{
  if(modal.open) modal.close()
  if(data) draw()
  main.focus({preventScroll:true})
  window.scrollTo(0,0)
})
function sync() { if(!document.hidden && data && !modal.open) refresh() }
refresh()
setInterval(sync,60000)
document.addEventListener('visibilitychange',sync)
