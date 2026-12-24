import { esc, icon, yt, control, playable, playLabel, title, size, download, external, date, time, badge, poster, empty } from './ui.js'

export const pages = {
  overview:['Overview','layout-grid','Studio overview'],
  library:['Library','clapperboard','Shorts library'],
  trends:['Trends','trending-up','Trends'],
  activity:['Activity','history','Activity']
}
export const filters = { library:'', trends:'', region:'', layout:'list' }

export function heading(page,d) {
  return `<div class="page-heading">
    <h1>${pages[page][2]}</h1>
    <div class="today"><span>${icon('calendar-days')}${date(d.today,true)}</span>
      ${control('refresh','refresh-cw','Refresh studio')}</div>
  </div>`
}
function schedule(d) {
  const last = d.activity[0]
  const state = !d.scheduled ? 'Off' : d.paused ? 'Paused' : 'Active'
  const lastRun = last ? `${last.day===d.today ? 'Today' : date(last.day)}, ${time(last.updatedAt)}` : 'No runs yet'
  return `<aside class="panel automation" aria-label="Automation">
    <div class="section-head"><h2>Automation</h2><span class="pill ${state==='Active'?'good':''}">${state}</span></div>
    <div class="clock"><div>${d.scheduled?'Daily at':'Scheduled time'}</div>
      <strong>${time(d.time)}</strong><div>Sri Lanka time</div>
    </div>
    <dl>
      <div><dt>${icon('hard-drive')}Output</dt><dd>${d.mode==='draft'?'Local drafts':esc(d.mode)}</dd></div>
      <div><dt>${yt}YouTube</dt><dd>${d.connected?'Token saved':'Disconnected'}</dd></div>
      <div><dt>${icon('history')}Last run</dt><dd>${lastRun}</dd></div>
    </dl>
    <div class="stack actions">
      ${d.scheduled ? `<button class="btn" data-do="pause">${icon(d.paused?'play':'pause')}${d.paused?'Resume':'Pause'}</button>` : ''}
      <button class="btn" data-do="settings">${icon('pencil')}${d.scheduled?'Edit schedule':'Set schedule'}</button>
    </div></aside>`
}

function feature(d) {
  const job = d.jobs.find(j => j.day === d.today)
  const recent = d.jobs.find(playable)
  if (!playable(job) && job) {
    const state = {approved:'Video file missing',held:'Story held for review',skipped:'Today’s run was skipped',
      draft:'Preparing today’s Short',rendering:'Rendering today’s Short'}[job.state]
    return empty('clapperboard', state || `Today’s Short · ${job.state.replaceAll('_',' ')}`,
      job.note || 'Check the latest run for details.', '<a class="btn" href="#activity">View activity</a>')
  }
  if (!recent) return empty('clapperboard','No Shorts yet',
    d.paused ? 'Resume automation to start making Shorts.' : d.scheduled ? `The daily run starts at ${time(d.time)} Sri Lanka time.` : 'Set a schedule to get started.')
  const label = job ? 'Today’s Short' : (recent.day==='trial' ? 'Trial Short' : 'Latest Short')
  const meta = recent.render
  return `<button class="hero poster" data-do="play" data-day="${recent.day}" aria-label="${playLabel(recent,label)}">
      <span class="eyebrow">${icon('clapperboard')}${label}</span>
      ${poster(recent,true)}
      <span class="player">${icon('play')}</span>
    </button>
    <div class="feature-info">
      <h2>${esc(title(recent))}</h2>
      <div class="meta">
        ${meta?.size ? `<span>${icon('scan')}${esc(meta.size.replace('x',' × '))}</span>` : ''}
        <span>${icon('globe')}English</span>
        ${meta?.captions ? `<span>${icon('captions')}${esc(meta.captions)} captions</span>` : ''}
        <span>${icon('hard-drive')}${size(recent)}</span>
      </div>
      <div class="stack actions">
        ${download(recent,'short.mp4','Download MP4','btn primary')}
        <button class="btn" data-do="details" data-day="${recent.day}">${icon('file-text')}View details</button>
        ${badge(recent)}
      </div>
    </div>`
}
function row(job) {
  return `<article class="short-row">
    <button class="poster thumb" data-day="${job.day}" data-do="play" aria-label="${playLabel(job)}">${poster(job)}</button>
    <div class="info">
      <h3><button data-do="details" data-day="${job.day}">${esc(title(job))}</button></h3>
      <span>${date(job.day)}</span>
    </div>
    ${badge(job)}
    <span class="weight">${size(job)}</span>
    <div class="stack quick">
      ${download(job)}
      ${control('files','ellipsis','More files · '+title(job),`data-day="${job.day}" aria-haspopup="dialog"`)}
    </div>
  </article>`
}
export function overview(d) {
  const recent = d.jobs.filter(playable).slice(0,3)
  return `<div class="overview">
    <section class="panel feature" aria-label="Featured Short">${feature(d)}</section>
    ${schedule(d)}
  </div>
  <section class="panel recent">
    <div class="section-head"><h2>Recent Shorts</h2>
      <a href="#library" class="text-link">View library ${icon('arrow-right')}</a>
    </div>
    ${recent.length ? recent.map(row).join('') : empty('library-big','Your library is empty','Your exported videos will appear here.')}
  </section>`
}
const regions = d => [...new Set(d.ranked.flatMap(video => video.regions || []))].sort()
const regionNames = new Intl.DisplayNames(['en'], {type:'region'})
function regionName(code) {
  try { return regionNames.of(code) } catch { return code }
}
function search(key, placeholder) {
  return `<label class="field">${icon('search')}<input type="search" aria-label="${placeholder}" placeholder="${placeholder}" value="${esc(filters[key])}"></label>`
}
export function library(d) {
  return `<section class="panel collection">
    <div class="toolbar">
      ${search('library','Search Shorts')}
      <div class="switcher" role="group" aria-label="Library view">
        ${control('list','list','List view',`aria-pressed="${filters.layout==='list'}"`)}
        ${control('grid','grid-2x2','Grid view',`aria-pressed="${filters.layout==='grid'}"`)}
      </div>
    </div>
    <div id="results">${libraryResults(d)}</div>
  </section>`
}
export function libraryResults(d) {
  const videos = d.jobs.filter(playable)
  if (!videos.length) return empty('library-big','No videos yet','Exported Shorts will appear here.')
  const list = videos.filter(j => title(j).toLowerCase().includes(filters.library.toLowerCase().trim()))
  return list.length ? `<div class="${filters.layout}"><span class="sr" role="status">${list.length} results</span>${list.map(row).join('')}</div>` : noResults()
}
function noResults() {
  return empty('search','No matching results','Try a different search or clear your filters.','<button data-do="clear" class="btn">Clear filters</button>')
}
export function trends(d) {
  const countries = regions(d)
  const job = d.jobs.find(j => j.day===d.trendDay)
  if (!d.ranked.length) return `<section class="panel">${empty('trending-up','No chart data yet','The next successful collection will appear here.')}</section>`
  return `<section class="panel collection">
    <div class="inset">
      <h2>${d.ranked.length} videos across ${countries.length} regions</h2>
      <p>${d.observations} chart entries collected on ${date(d.trendDay)}</p>
      ${job?.story?.why_today ? `<div class="selection">
        ${icon('lightbulb')}<div><h3>${esc(title(job))}</h3><p>${esc(job.story.why_today)}</p></div>
        ${playable(job)?`<button class="btn" data-do="sources" data-day="${job.day}">Story sources</button>`:''}
      </div>` : ''}
    </div>
    <div class="toolbar">${search('trends','Search videos and channels')}
      <select aria-label="Filter by region"><option value="">All regions</option>
        ${countries.map(c=>`<option ${filters.region===c?'selected':''} value="${esc(c)}">${esc(regionName(c))}</option>`).join('')}
      </select>
    </div>
    <div id="results">${trendResults(d)}</div></section>`
}
export function trendResults(d) {
  const selected = d.jobs.find(j => j.day===d.trendDay)?.source_video_id
  const rows = d.ranked.map((video,index) => {
    const {title,channel,regions=[],url,video_id}=video
    if ((filters.region && !regions.includes(filters.region)) ||
        !`${title} ${channel}`.toLowerCase().includes(filters.trends.trim().toLowerCase())) return ''
    return `<article class="trend-row">
      <span class="rank">${String(index+1).padStart(2,'0')}</span>
      <div><h3>${external(url,esc(title),'source')}</h3>
        <div class="info">${esc(channel)}${selected===video_id ? `<span class="good status">${icon('check')}Selected</span>`:''}</div>
      </div>
      <div class="regions">${regions.map(code=>`<abbr title="${esc(regionName(code))}">${esc(code)}</abbr>`).join('')}</div>
    </article>`
  }).filter(Boolean)
  return rows.length ? `<span class="sr" role="status">${rows.length} results</span>${rows.join('')}` : noResults()
}
function weekly(report) {
  if (!report?.week) return empty('chart-column','No weekly report yet','Weekly results will appear here.')
  const {start,end,summary={}}=report.week
  const stats = [['Published',summary.published],['Views',summary.views],['Shares',summary.shares],
                 ['Opening retention',summary.opening_retention,'%'],['Average watched',summary.average_view_percentage,'%']]
  return `<div class="inset"><h2>Weekly report</h2><p>${date(start)} – ${date(end)}</p>
    ${summary.published===0 ? '<div class="hint">'+icon('chart-column')+'<p>No Shorts were published this week. Local drafts have no YouTube analytics.</p></div>'
      : `<dl>${stats.map(([key,v,unit='']) => `<div><dt>${key}</dt><dd>${v==null?'Unavailable':esc(v)+unit}</dd></div>`).join('')}</dl>`}
    <h3>Next experiment</h3><p>${esc(report.next_test)}</p></div>`
}
export function activity(d) {
  const days = [...new Set([...d.jobs.map(j=>j.day), ...d.activity.map(a=>a.day)])]
  days.sort((a,b) => a==='trial' ? 1 : b==='trial' ? -1 : b.localeCompare(a))
  return `<div class="overview activity"><section class="panel inset"><h2>Run history</h2>
    ${days.map(day => {
      const job=d.jobs.find(j => j.day===day)
      const run=d.activity.find(r=>r.day===day)
      const dateTime = run?.updatedAt ?? job?.updatedAt
      const state = run?.exit_code || run?.state==='stopped' ? 'Run stopped' :
        run?.action ? 'No further work needed' : run?.state?.replaceAll('_',' ')
      return `<article class="record">
        <div><p>${date(day)}${dateTime?' · '+time(dateTime):''}</p>
          <h3>${esc(job?.title || state || 'Daily run')}</h3>
          ${job? badge(job):''}
          ${job?.note ? `<p>${esc(job.note)}</p>`:''}
          ${job?.title && state ? `<p>Last check · ${esc(state)}</p>`:''}
        </div>
        ${playable(job)?`<button class="btn" data-do="details" data-day="${day}">View details</button>`:''}
      </article>`
    }).join('') || empty('history','No runs yet','Your first run will appear here.')}
    </section><section class="panel">${weekly(d.weekly)}</section></div>`
}
