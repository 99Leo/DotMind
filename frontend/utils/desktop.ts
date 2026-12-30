type DesktopHost = {
  addEventListener(type: 'message', listener: (event: MessageEvent) => void): void
  removeEventListener(type: 'message', listener: (event: MessageEvent) => void): void
  postMessage(message: 'app-ready' | 'close-ready' | 'close-failed' | 'video-fullscreen' | 'video-windowed'): void
}

declare global {
  interface Window { chrome?: { webview?: DesktopHost } }
}

export function attachDesktop(host: DesktopHost | undefined, prepareClose: () => Promise<boolean>) {
  if (!host) return
  let closing = false
  async function receive(event: MessageEvent) {
    if (event.data !== 'request-close' || closing) return
    closing = true
    let saved = false
    try { saved = await prepareClose() }
    catch { /* The native window asks before discarding unsaved changes. */ }
    closing = false
    host?.postMessage(saved ? 'close-ready' : 'close-failed')
  }
  host.addEventListener('message', receive)
  host.postMessage('app-ready')
  return () => host.removeEventListener('message', receive)
}

/** Autosave, manual save and window close share the same ordered writes. */
export function createAutosave(write: () => Promise<boolean>) {
  let dirty = false
  let timer: ReturnType<typeof setTimeout> | undefined
  let pending: Promise<boolean> | undefined

  function schedule() {
    dirty = true
    clearTimeout(timer)
    if (!pending) timer = setTimeout(flush, 300)
  }
  async function drain() {
    try {
      while (dirty) {
        dirty = false
        if (!await write()) {
          dirty = true
          return false
        }
      }
      return true
    } catch {
      dirty = true
      return false
    } finally {
      pending = undefined
    }
  }
  function flush() {
    clearTimeout(timer)
    if (pending) return pending
    if (!dirty) return Promise.resolve(true)
    pending = Promise.resolve().then(drain)
    return pending
  }
  return { schedule, flush }
}
