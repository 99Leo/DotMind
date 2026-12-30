import assert from 'node:assert/strict'
import test from 'node:test'
import { attachDesktop, createAutosave } from '../frontend/utils/desktop.ts'

function desktop() {
  let listener
  return {
    sent: [],
    addEventListener(type, fn) { assert.equal(type, 'message'); listener = fn },
    removeEventListener(type, fn) { assert.equal(listener, fn); listener = undefined },
    postMessage(message) { this.sent.push(message) },
    receive(data = 'request-close') { return listener?.({ data }) },
  }
}

test('desktop close waits for an active save and the topic committed during close', async () => {
  const host = desktop()
  const first = Promise.withResolvers()
  const second = Promise.withResolvers()
  const started = Promise.withResolvers()
  let title = '草稿'
  const writes = []
  const saves = createAutosave(() => {
    writes.push(title)
    if (writes.length === 1) return first.promise
    started.resolve()
    return second.promise
  })
  attachDesktop(host, () => {
    title = '已编辑'
    saves.schedule()
    return saves.flush()
  })
  saves.schedule()
  const inFlight = saves.flush()
  await Promise.resolve()
  const closing = host.receive()
  await host.receive()
  assert.deepEqual(writes, ['草稿'])
  first.resolve(true)
  await started.promise
  assert.deepEqual(writes, ['草稿', '已编辑'])
  assert.deepEqual(host.sent, ['app-ready'])
  second.resolve(true)
  await Promise.all([inFlight, closing])
  assert.deepEqual(host.sent, ['app-ready', 'close-ready'])
})

test('a failed save blocks close and keeps pending edits for retry', async () => {
  const host = desktop()
  let attempts = 0
  const saves = createAutosave(async () => {
    attempts++
    if (attempts === 1) return false
    if (attempts === 2) throw new Error('unavailable')
    return true
  })
  attachDesktop(host, saves.flush)
  saves.schedule()
  saves.schedule()
  await host.receive()
  await host.receive()
  await host.receive()
  await host.receive()
  assert.equal(attempts, 3)
  assert.deepEqual(host.sent, ['app-ready', 'close-failed', 'close-failed', 'close-ready', 'close-ready'])
})

test('the desktop listener accepts only close requests and can be detached', async () => {
  const host = desktop()
  const detach = attachDesktop(host, async () => { throw new Error('cannot commit') })
  await host.receive('ignored')
  assert.deepEqual(host.sent, ['app-ready'])
  await host.receive()
  assert.deepEqual(host.sent, ['app-ready', 'close-failed'])
  detach()
  await host.receive()
  assert.equal(host.sent.length, 2)
})
