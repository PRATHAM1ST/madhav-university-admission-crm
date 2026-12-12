import { io } from 'socket.io-client'

export function startWorkspaceRealtime(boot, refresh) {
  const endpoint = new URL(location.origin)
  if (boot.realtime_port) endpoint.port = String(boot.realtime_port)
  endpoint.pathname = '/' + boot.site
  const socket = io(endpoint.href, {
    withCredentials: true,
    reconnectionDelayMax: 15000,
    timeout: 5000,
  })
  const scopes = new Set()
  let debounce
  let lastFallback = Date.now()

  function queue(scope) {
    scopes.add(scope)
    if (document.hidden || debounce) return
    debounce = setTimeout(() => {
      debounce = null
      const changed = new Set(scopes)
      scopes.clear()
      refresh(changed)
    }, 200)
  }

  const reconnect = () => queue('all')
  const notification = () => queue('notifications')
  const update = event => queue(event?.scope || 'all')
  const recovery = setInterval(() => {
    if (document.hidden) return
    if (!socket.connected) queue('voice')
    const maxSilence = socket.connected ? 60000 : 15000
    if (Date.now() - lastFallback >= maxSilence) {
      lastFallback = Date.now()
      queue('all')
    }
  }, 4500)

  socket.on('connect', reconnect)
  socket.on('uc_workspace_update', update)
  socket.on('notification', notification)
  document.addEventListener('visibilitychange', reconnect)

  return () => {
    clearInterval(recovery)
    clearTimeout(debounce)
    socket.disconnect()
    document.removeEventListener('visibilitychange', reconnect)
  }
}
