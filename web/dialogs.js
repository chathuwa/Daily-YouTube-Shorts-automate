import { $, esc, icon, control, external, file, title, size, download, date, stamp, badge } from './ui.js'

const modal = $('dialog')
const close = control('close','x','Close','autofocus')
let activeJob, starts = [], untimed = false, follow = true
export function scheduleDialog(d) {
  modal.className='settings'
  modal.innerHTML=`<form>
    <div class="section-head"><h2 id="dialog-title">${d.scheduled?'Edit':'Set'} schedule</h2>${close}</div>
    <label for="at">Daily start time</label>
    <input type="time" name="at" id="at" value="${d.time}" required aria-describedby="zone">
    <p id="zone">Sri Lanka time (UTC+5:30)</p>
    <div class="hint">${icon('laptop')}<p>Keep this PC signed in, awake and online at the scheduled time. ${d.paused?'Automation will stay paused until you resume it.':d.mode==='draft'?'Shorts will be saved on this PC.':''}</p></div>
    <p role="alert"></p>
    <div class="stack actions"><button class="btn" type="button" data-do="close">Cancel</button>
      <button class="btn primary" type="submit">Save schedule</button></div>
    </form>`
  modal.showModal()
}
function script(job) {
  return job.story?.scenes?.map((scene, index) => `<div class="cue" data-index="${index}">${esc(scene.text)}</div>`).join('') ||
    '<p>No script saved for this Short.</p>'
}
function sources(job) {
  const story=job.story
  const trend=job.source_video_id
  return `<h3>Why this story?</h3>
    <p>${esc(story?.why_today || story?.summary || 'No selection notes saved.')}</p>
    ${trend ? external('https://www.youtube.com/watch?v='+encodeURIComponent(trend),'Open trend video','text-link'):''}
    <h3>References</h3>
    ${story?.sources?.map(source=>`<article class="reference">
      <div>${esc(source.publisher)}</div>
      ${external(source.url,esc(source.title),'source')}
      <p>${esc(source.excerpt)}</p></article>`).join('') || '<p>No references saved.</p>'}`
}
function files(job) {
  const assets=[
    ['short.mp4',`Video · MP4 · ${size(job)}`,'file-video'],['captions.srt','Captions · SRT','captions'],
    ['cover.png','Cover frame · PNG','image'],['narration.wav','Narration · WAV','audio-lines'],
    ['proof.jpg','Caption preview · JPG','grid-2x2'],['upload.json','Title and description · JSON','file-text'],
    ['story.json','Script and sources · JSON','book-open']
  ]
  return `<div class="file-list">${assets.map(([name,label,glyph]) => download(job,name,label,'file-link',glyph)).join('')}</div>
    ${job.upload?.description?`<div class="section-head"><h3>Description</h3>${control('copy','copy','Copy description')}</div>
    <p class="description">${esc(job.upload.description)}</p>`:''}
    <p role="status"></p>`
}
const tabs={script,sources,files}
export function switchPanel(tab,focus=true) {
  modal.querySelectorAll('[data-do="tab"]').forEach(button=>{
    const selected=tab===button.dataset.tab
    button.setAttribute('aria-selected',String(selected))
    button.tabIndex=selected?0:-1
    if (focus && selected) button.focus()
  })
  const pane=$('#pane')
  pane.setAttribute('aria-labelledby','tab-'+tab)
  pane.innerHTML=tabs[tab](activeJob)
  pane.scrollTop=0
  if(tab==='script') {
    follow=true
    renderTimes()
  }
}
async function loadTimes(job,player) {
  if (!job.story?.scenes) return
  try {
    if (!job.files.includes('timing.json')) throw new Error()
    const response=await fetch(file(job,'timing.json'))
    const timing=await response.json()
    if(player!==$('video')) return
    if(!timing.starts?.length) throw new Error()
    let word=0
    starts=job.story.scenes.map(scene=>{
      const at=timing.starts[word]
      word+=scene.text.trim().split(/\s+/).length
      return at
    })
    if(!starts.every(Number.isFinite)) throw new Error()
  } catch {
    if(player!==$('video')) return
    starts=[]
    untimed=true
  }
  renderTimes()
}
function renderTimes() {
  if(untimed && $('.cue')) $('#pane').insertAdjacentHTML('afterbegin',
    '<p>Scene timings are unavailable. Use the video controls to seek.</p>')
  if (!starts.length) return
  modal.querySelectorAll('.cue').forEach((cue,i)=>{
    const seek=document.createElement('button')
    seek.type='button'
    seek.dataset.do='seek'
    seek.dataset.index=i
    seek.className='cue'
    seek.setAttribute('aria-label',`Seek to ${stamp(starts[i])} · ${cue.textContent}`)
    seek.innerHTML=`<span>${icon('play')}${stamp(starts[i])}</span>${esc(cue.textContent)}`
    cue.replaceWith(seek)
  })
  highlight()
}
function highlight() {
  const player=$('video')
  if(!player) return
  const index=starts.findLastIndex(start => start<=player.currentTime)
  modal.querySelectorAll('button.cue').forEach((cue,i)=>{
    if(cue.classList.contains('current')===(i===index)) return
    cue.classList.toggle('current',i===index)
    if(i!==index) return cue.removeAttribute('aria-current')
    cue.setAttribute('aria-current','true')
    if(follow) {
      const pane=$('#pane'), box=pane.getBoundingClientRect(), line=cue.getBoundingClientRect()
      if(line.top<box.top || line.bottom>box.bottom) pane.scrollTop+=line.top-box.top
    }
  })
}
export function seek(index) {
  const player=$('video')
  follow=true
  player.currentTime=starts[Number(index)]
  player.play().catch(()=>{})
}
export async function copy() {
  const field=$('#pane [role="status"]')
  try {
    await navigator.clipboard.writeText(activeJob.upload.description)
    field.textContent='Description copied'
  } catch {
    field.textContent='Select the description above to copy it manually.'
  }
}
export function detailsDialog(job,action) {
  activeJob=job
  starts=[]
  untimed=false
  modal.className='details'
  modal.innerHTML=`<div class="details-grid">
    <div class="stage">
      <video src="${file(job,'short.mp4')}" controls playsinline preload="metadata" aria-label="${esc(title(job))}"
        ${job.files.includes('cover.png') ? `poster="${file(job,'cover.png')}"` : ''}></video>
      <p class="video-error" role="alert"></p>
    </div>
    <div class="details-body">
      <div class="section-head"><span>${date(job.day)}</span>${badge(job)}${close}</div>
      <h2 id="dialog-title">${esc(title(job))}</h2>
      <div class="tabs" role="tablist" aria-label="Short details">
        ${Object.keys(tabs).map(tab=>`<button id="tab-${tab}" role="tab" data-do="tab" data-tab="${tab}" aria-controls="pane">${tab}</button>`).join('')}
      </div>
      <div id="pane" role="tabpanel" tabindex="0"></div>
      <div class="dialog-bottom">${download(job,'short.mp4','Download MP4','btn primary')}</div>
    </div>
  </div>`
  modal.showModal()
  const player=$('video')
  for(const event of ['wheel','touchstart','keydown','pointerdown']){
    $('#pane').addEventListener(event,()=>follow=false,{passive:true})
  }
  player.addEventListener('timeupdate',highlight)
  player.addEventListener('error',()=>{
    if(player===$('video')) $('.video-error').textContent='Preview unavailable. Download the MP4 or refresh the studio.'
  })
  switchPanel(action in tabs ? action : 'script',false)
  if(action==='play') player.play().catch(()=>{})
  loadTimes(job,player)
}
modal.addEventListener('keydown',e=>{
  if(!e.target.matches('[role="tab"]')) return
  const keys=Object.keys(tabs)
  const i=keys.indexOf(e.target.dataset.tab)
  const tab={ArrowLeft:keys.at(i-1),ArrowRight:keys[(i+1)%keys.length],Home:keys[0],End:keys.at(-1)}[e.key]
  if(tab){e.preventDefault();switchPanel(tab)}
})
modal.addEventListener('click',e=>{
  if (e.target!==modal || $('form [type="submit"]:disabled')) return
  const box=modal.getBoundingClientRect()
  if(e.clientX<box.left || e.clientX>box.right || e.clientY<box.top || e.clientY>box.bottom) modal.close()
})
modal.addEventListener('close',()=>{
  const player=$('video')
  if(player) {
    player.removeEventListener('timeupdate',highlight)
    player.pause()
  }
  modal.replaceChildren()
  activeJob=null
})
