// Shared formatting, file links and accessible controls.
export const $ = selector => document.querySelector(selector)
export const esc = value => String(value ?? '').replace(/[&<>"']/g,
  c => ({ '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;' })[c])
export const icon = name => `<svg aria-hidden="true" class="icon"><use href="/assets/icons.svg#${name}"></use></svg>`
export const control = (action, glyph, label, attrs='') =>
  `<button class="quiet" type="button" data-do="${action}" title="${esc(label)}" aria-label="${esc(label)}" ${attrs}>${icon(glyph)}</button>`
export const yt = `<svg class="icon yt" viewBox="0 0 24 24" aria-hidden="true"><path d="M22.8 6.4a3 3 0 0 0-2.1-2.1C19 3.8 12 3.8 12 3.8s-7 0-8.7.5a3 3 0 0 0-2.1 2.1C.7 8 .7 12 .7 12s0 4 .5 5.6a3 3 0 0 0 2.1 2.1c1.7.5 8.7.5 8.7.5s7 0 8.7-.5a3 3 0 0 0 2.1-2.1c.5-1.6.5-5.6.5-5.6s0-4-.5-5.6ZM9.75 15.6V8.4L16 12Z" fill-rule="evenodd"/></svg>`
export const playable = job => job?.files.includes('short.mp4') && job.bytes > 0
export const title = job => job.title || 'Untitled Short'
export const file = (job, name) => `/files/${job.day}/${name}`
export const size = job => `${(job.bytes/1e6).toFixed(1)} MB`
export function external(url, text, className='') {
  try {
    const link = new URL(url)
    if (link.protocol === 'https:') {
      return `<a class="${className}" target="_blank" rel="noreferrer" href="${esc(link.href)}"><span>${text}</span>${icon('arrow-up-right')}<span class="sr"> (opens in a new tab)</span></a>`
    }
  } catch { /* Unavailable or invalid external URLs stay as plain text. */ }
  return `<span>${text}</span>`
}
export function download(job,name='short.mp4',label='',style='quiet',glyph='download') {
  if (!job.files.includes(name)) return ''
  const hint = label || `Download MP4 · ${title(job)}`
  return `<a download class="${style}" href="${file(job,name)}?download=1" title="${esc(hint)}" aria-label="${esc(hint)}">${icon(glyph)}${esc(label)}</a>`
}
export function date(day, long=false) {
  if (day === 'trial') return 'Trial run'
  if (!day) return 'Unavailable'
  return new Date(day+'T12:00:00+05:30').toLocaleDateString('en-US', {
    timeZone:'Asia/Colombo', weekday:long ? 'long' : undefined, month:long ? 'long' : 'short',
    day:'numeric',year:'numeric'
  })
}
export function time(value) {
  // Task Scheduler already returns the local wall time. Only log timestamps need conversion.
  if (value.length === 5) {
    const [hours,minutes]=value.split(':')
    return `${Number(hours)%12 || 12}:${minutes} ${Number(hours)<12?'AM':'PM'}`
  }
  return new Date(value).toLocaleTimeString('en-US',{timeZone:'Asia/Colombo',hour:'numeric',minute:'2-digit'})
}
export const stamp = seconds => {
  const n = Math.max(0, Math.floor(seconds))
  return `${Math.floor(n/60)}:${String(n%60).padStart(2,'0')}`
}
export function badge(job) {
  const ready = ['approved','published','private','uploaded'].includes(job.state) && playable(job)
  const label = ready ? (job.state==='approved' ? 'Ready' : job.state)
    : job.state === 'approved' ? 'File missing' : job.state.replaceAll('_',' ')
  return `<span class="status ${ready?'good':''}">${icon(ready?'circle-check':'circle-alert')}${esc(label)}</span>`
}
export function playLabel(job,label='') {
  const duration=job.render?.duration ? stamp(Math.round(job.render.duration)) : ''
  return esc(`Play ${label} ${duration} · ${title(job)}`.trim())
}
export function poster(job,hero=false) {
  const topic = job.topic || job.story?.topic
  const art = topic === 'ai-chip-liquid-cooling' ? 'chip' : topic === 'mars-blue-sunsets' ? 'mars' : null
  const src = art ? `/assets/${art}.webp` : job.files.includes('cover.png') ? file(job,'cover.png') : null
  const load=hero?'fetchpriority="high"':'loading="lazy"'
  return `${src && !art ? `<img src="${src}" alt="" class="surround" ${load}>` : ''}
    ${src ? `<img src="${src}" alt="" class="${art?'art':'frame'}" ${load}>` : icon('film')}
    ${job.render?.duration ? `<span class="duration">${stamp(Math.round(job.render.duration))}</span>` : ''}`
}
export function empty(glyph, heading, body, action='') {
  return `<div class="empty">${icon(glyph)}<h2>${esc(heading)}</h2><p>${esc(body)}</p>${action}</div>`
}
