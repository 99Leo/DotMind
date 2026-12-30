export interface DownloadProxyConfig {
  enabled: boolean
  httpProxy: string
  httpsProxy: string
}

export function defaultDownloadProxy(): DownloadProxyConfig {
  return { enabled: false, httpProxy: '', httpsProxy: '' }
}

export function restoreDownloadProxy(value: any): DownloadProxyConfig {
  return {
    enabled: value?.enabled === true,
    httpProxy: typeof value?.httpProxy === 'string' ? value.httpProxy : '',
    httpsProxy: typeof value?.httpsProxy === 'string' ? value.httpsProxy : '',
  }
}

export function normalizeProxyAddress(input: string): string {
  let value = input.trim()
  if (!value) return ''
  if (value.length > 512 || /[\s\u0000-\u001f\\?#]/.test(value)) throw new Error('代理地址格式无效，请输入地址和端口。')
  if (/^[0-9]+$/.test(value)) value = `127.0.0.1:${value}`
  if (!value.includes('://')) value = `http://${value}`
  try {
    const parsed = new URL(value)
    const authority = value.slice(value.indexOf('://') + 3).replace(/\/$/, '')
    const port = authority.match(/:([0-9]+)$/)?.[1]
    if (!['http:', 'https:'].includes(parsed.protocol) || !parsed.hostname || !port || Number(port) < 1 || Number(port) > 65535 ||
        authority.includes('@') || authority.includes('%') || parsed.username || parsed.password || parsed.pathname !== '/' || parsed.search || parsed.hash) throw new Error()
    return `${parsed.protocol}//${authority}`
  } catch {
    throw new Error('代理地址需要使用 HTTP 或 HTTPS，包含有效端口，且不能包含账号、密码或路径。')
  }
}

export function validateDownloadProxy(value: DownloadProxyConfig): DownloadProxyConfig {
  const httpProxy = normalizeProxyAddress(value.httpProxy)
  const httpsProxy = normalizeProxyAddress(value.httpsProxy)
  if (value.enabled && !httpProxy && !httpsProxy) throw new Error('启用下载代理时，请至少填写一个代理地址。')
  return { enabled: value.enabled, httpProxy, httpsProxy }
}
