export async function call(method, args = {}, post = false, { signal } = {}) {
  const path = method.includes('.') ? method : `api.${method}`
  const url = `/api/method/university_communications.${path}`
  const csrf = document.querySelector('meta[name="csrf-token"]').content
  const response = await fetch(post ? url : `${url}?${new URLSearchParams(args)}`, {
    method: post ? 'POST' : 'GET',
    headers: { 'Content-Type': 'application/json', 'X-Frappe-CSRF-Token': csrf },
    signal,
    ...(post ? { body: JSON.stringify(args) } : {}),
  })
  const data = await response.json().catch(() => ({}))
  if (!response.ok || data.exc) {
    if (response.status === 401) location.href = '/login?redirect-to=' + encodeURIComponent(location.pathname + location.search + location.hash)
    let message = typeof data.message === 'string' ? data.message : 'The request could not be completed.'
    try { message = JSON.parse(JSON.parse(data._server_messages)[0]).message } catch { /* use fallback */ }
    throw new Error(plain(message))
  }
  return data.message
}

export function plain(value) {
  return new DOMParser().parseFromString(value || '', 'text/html').body.textContent || ''
}

export function date(value, withTime = false) {
  if (!value) return '—'
  const normalized = value.length === 10 ? `${value}T00:00:00` : value.replace(' ', 'T').replace(/\.\d+$/, '')
  const parsed = new Date(`${normalized}+05:30`)
  if (Number.isNaN(parsed.getTime())) return value
  return new Intl.DateTimeFormat('en-IN', {
    timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short',
    ...(withTime ? { hour: 'numeric', minute: '2-digit' } : {}),
  }).format(parsed)
}

export function tone(status) {
  if (['Interested', 'Admitted', 'Delivered', 'Read', 'In Progress', 'Completed', 'Eligible', 'Allowed', 'Approved', 'Enabled', 'Ready'].includes(status)) return 'green'
  if (['Unknown', 'Preview', 'Contacted', 'Paused', 'Dispatching', 'Ringing', 'Busy', 'No Answer'].includes(status)) return 'amber'
  if (['Failed', 'Suppressed', 'Excluded'].includes(status)) return 'red'
  if (['New', 'Queued', 'Application', 'Accepted'].includes(status)) return 'blue'
  return 'gray'
}

export function callDuration(value) {
  if (value == null || !Number.isFinite(Number(value))) return '—'
  const seconds = Math.floor(Number(value))
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`
}
