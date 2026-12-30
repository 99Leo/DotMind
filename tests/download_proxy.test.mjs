import assert from 'node:assert/strict'
import test from 'node:test'
import { defaultDownloadProxy, normalizeProxyAddress, restoreDownloadProxy, validateDownloadProxy } from '../frontend/utils/downloadProxy.ts'

test('download proxy accepts a port, host, IPv6, and explicit HTTP or HTTPS proxy', () => {
  assert.equal(normalizeProxyAddress('7890'), 'http://127.0.0.1:7890')
  assert.equal(normalizeProxyAddress(' localhost:7890 '), 'http://localhost:7890')
  assert.equal(normalizeProxyAddress('http://[::1]:80/'), 'http://[::1]:80')
  assert.equal(normalizeProxyAddress('https://proxy.example:443'), 'https://proxy.example:443')
  assert.equal(normalizeProxyAddress(''), '')
  assert.deepEqual(restoreDownloadProxy(undefined), defaultDownloadProxy())
  assert.deepEqual(validateDownloadProxy({ enabled: true, httpProxy: '7890', httpsProxy: '' }),
    { enabled: true, httpProxy: 'http://127.0.0.1:7890', httpsProxy: '' })
})

test('download proxy rejects missing ports, unsupported schemes, and credentials', () => {
  for (const input of ['http://localhost', '127.0.0.1:0', 'localhost:65536', 'socks5://localhost:7890',
    'http://user:secret@localhost:7890', 'http://@localhost:7890', 'http://user%40localhost:7890', 'http://%65xample.com:7890', 'http://localhost:7890/path',
    'http://localhost:7890?token=secret', '127.0.0.1:7890\\wrong']) {
    assert.throws(() => normalizeProxyAddress(input), input)
  }
  assert.throws(() => validateDownloadProxy({ enabled: true, httpProxy: '', httpsProxy: '' }))
})
