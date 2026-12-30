import test from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { readFile } from 'node:fs/promises'
import { newProject, normalizeTree, duplicateMap, markdown } from '../frontend/utils/mindmap.ts'
import { CHUNK_BYTES, DEFAULT_IMAGE, normalizeMedia, uploadMedia, readMedia, collectMedia, resizeImage } from '../frontend/utils/media.ts'
import { portableJson, importProject } from '../frontend/utils/projectFiles.ts'

const image = new File([Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=', 'base64')], '草图.png', {type: 'image/png'})

test('the public example imports as a standalone map without local attachments', async () => {
  const bytes = await readFile(new URL('../examples/photo-walk.json', import.meta.url))
  const project = await importProject(new Blob([bytes]))
  assert.equal(project.title, '周末城市摄影')
  assert.equal(project.root.children.length, 4)
  assert.equal(collectMedia([project.root]).size, 0)
})

function memoryBridge(t) {
  const files = new Map()
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    const { path, item, offset, data } = JSON.parse(options.body)
    if (url === '/api/media/upload') {
      const bytes = Buffer.from(data, 'base64')
      assert.ok(bytes.length <= CHUNK_BYTES)
      const previous = offset ? files.get(item.path) : Buffer.alloc(0)
      assert.equal(previous.length, offset)
      const content = Buffer.concat([previous, bytes])
      if (content.length === item.size) assert.equal(createHash('sha256').update(content).digest('hex'), item.path.slice(6, 70))
      files.set(item.path, content)
      return Response.json({ ok: true })
    }
    assert.equal(url, '/api/media/read')
    if (!files.has(path)) return Response.json({ error: '未找到' }, { status: 404 })
    return Response.json({data: files.get(path).subarray(offset, offset + CHUNK_BYTES).toString('base64')})
  })
  return files
}

test('project media are relative, copied safely and omitted from AI text', async t => {
  memoryBridge(t)
  const item = await uploadMedia(image)
  assert.match(item.path, /^media\/[0-9a-f]{64}\.png$/)
  assert.equal(item.name, '草图.png')
  assert.deepEqual([item.displayWidth, item.displayHeight], [DEFAULT_IMAGE.displayWidth, DEFAULT_IMAGE.displayHeight])
  const project = newProject('研究', 'plan')
  project.root.media = [item]
  const copy = duplicateMap(project)
  assert.deepEqual(copy.root.media, [item])
  assert.notEqual(copy.root.media[0], item)
  assert.deepEqual(normalizeTree(copy.root, true), copy.root)
  assert.doesNotMatch(markdown(copy.root), /media|草图.png/)
  assert.deepEqual(await (await readMedia(item)).arrayBuffer(), await image.arrayBuffer())
})

test('image display dimensions are optional, paired, integral and restricted to pictures', async t => {
  memoryBridge(t)
  const { displayWidth, displayHeight, ...plain } = await uploadMedia(image)
  assert.deepEqual(normalizeMedia([plain]), [plain])
  for (const [w, h] of [[64, 40], [480, 360], [displayWidth, displayHeight]]) {
    const sized = { ...plain, displayWidth: w, displayHeight: h }
    assert.deepEqual(normalizeMedia([sized]), [sized])
  }
  for (const [w, h] of [[63, 40], [64, 39], [481, 360], [480, 361], [90.5, 64], [90, '64'], [90], [undefined, 64]]) {
    assert.throws(() => normalizeMedia([{ ...plain, displayWidth: w, displayHeight: h }]), /尺寸/)
  }
  for (const name of ['录音.mp3', '片段.webm']) {
    const track = await uploadMedia(new File(['track'], name))
    assert.equal(track.displayWidth, undefined)
    assert.throws(() => normalizeMedia([{ ...track, ...DEFAULT_IMAGE }]), /尺寸/)
  }
})

test('image decoding chooses bounded portrait and landscape previews and releases temporary URLs', async t => {
  const files = memoryBridge(t)
  const revoke = t.mock.method(URL, 'revokeObjectURL')
  const previous = globalThis.Image
  t.after(() => {
    if (previous === undefined) delete globalThis.Image
    else globalThis.Image = previous
  })
  let dimensions
  globalThis.Image = class {
    async decode() {
      if (!dimensions) throw new Error('invalid image')
      ;[this.naturalWidth, this.naturalHeight] = dimensions
    }
  }
  for (const [w, h, expected] of [[1600, 900, [168, 95]], [900, 1600, [90, 126]], [500, 500, [126, 126]]]) {
    dimensions = [w, h]
    const item = await uploadMedia(image)
    assert.deepEqual([item.displayWidth, item.displayHeight], expected)
  }
  dimensions = null
  files.clear()
  await assert.rejects(uploadMedia(image), /图片无法读取/)
  assert.equal(files.size, 0)
  assert.equal(revoke.mock.callCount(), 4)
})

test('image resizing uses map coordinates and preserves proportions at both size limits', () => {
  const wide = Object.freeze({ displayWidth: 200, displayHeight: 100 })
  const tall = Object.freeze({ displayWidth: 100, displayHeight: 200 })
  for (const zoom of [0.25, 1, 2.5]) {
    assert.deepEqual(resizeImage(wide, 100 * zoom, 50 * zoom, zoom), { displayWidth: 300, displayHeight: 150 })
    assert.deepEqual(resizeImage(wide, -100 * zoom, -50 * zoom, zoom), { displayWidth: 100, displayHeight: 50 })
    assert.deepEqual(resizeImage(wide, 50, -100, zoom), wide)
  }
  assert.deepEqual(resizeImage(wide, 2000, 1000, 1), { displayWidth: 480, displayHeight: 240 })
  assert.deepEqual(resizeImage(wide, -2000, -1000, 1), { displayWidth: 80, displayHeight: 40 })
  assert.deepEqual(resizeImage(tall, 1000, 2000, 1), { displayWidth: 180, displayHeight: 360 })
  assert.deepEqual(resizeImage(tall, -1000, -2000, 1), { displayWidth: 64, displayHeight: 128 })
})

test('the file picker and imports reject malformed or executable references', async t => {
  memoryBridge(t)
  const item = await uploadMedia(image)
  for (const input of [[item, item], [null], [{...item, name: 'a\\b'}], [{...item, name: '..'}],
    [{...item, path: '../outside.jpg'}], [{...item, type: 'text/html'}], [{...item, size: 0}], [{...item, size: 33 * 1024 ** 2}]]) {
    assert.throws(() => normalizeMedia(input))
  }
  await assert.rejects(uploadMedia(new File([image], '脚本.svg')), /请选择/)
  await assert.rejects(uploadMedia(new File([], '空.jpg')), /不能为空/)
})

test('a portable JSON with multiple blocks imports independently and deduplicates media', async t => {
  const files = memoryBridge(t)
  const project = newProject('导出测试', 'plan')
  const a = await uploadMedia(image)
  const b = await uploadMedia(new File([new Uint8Array(CHUNK_BYTES * 2 + 3)], '语音.wav'))
  project.root.media = [a, b]
  project.root.children[0].media = [{ ...a, displayWidth: 300, displayHeight: 200 }]
  assert.equal(collectMedia([project.root]).size, 2)
  const file = await portableJson(project, [project.root])
  const doc = JSON.parse(await file.text())
  assert.equal(doc.mediaData.length, 4)
  assert.ok(!('mediaData' in project))
  files.clear()
  await assert.rejects(importProject(new Blob([JSON.stringify(project)])), /关联的媒体/)
  const restored = await importProject(file)
  assert.notEqual(restored.id, project.id)
  assert.deepEqual(restored.root.media, [a, b])
  assert.deepEqual(restored.root.children[0].media, project.root.children[0].media)
  assert.equal(files.size, 2)
  assert.equal(files.get(b.path).length, b.size)
  assert.equal((await importProject(new Blob([JSON.stringify(project)]))).root.media[0].path, a.path)
  await assert.rejects(importProject(file.slice(0, -6)))
  doc.mediaData[0].path = 'media/' + 'a'.repeat(64) + '.png'
  await assert.rejects(importProject(new Blob([JSON.stringify(doc)])), /不匹配/)
})

test('text-only exports still work without a media bridge', async () => {
  const project = newProject('文本')
  const file = await portableJson(project, [project.root])
  assert.deepEqual(JSON.parse(await file.text()), project)
  assert.equal((await importProject(file)).title, project.title)
})

test('portable files larger than the workspace metadata limit import a block at a time', async t => {
  const files = memoryBridge(t)
  const map = newProject('媒体备份')
  const video = await uploadMedia(new File([new Uint8Array(8 * 1024 ** 2 + 5)], '演示.webm'))
  map.root.media = [video]
  const file = await portableJson(map, [map.root])
  assert.ok(file.size > 8 * 1024 ** 2)
  t.mock.method(file, 'text', () => { throw new Error('Media archive was read as one giant string') })
  files.clear()
  assert.deepEqual((await importProject(file)).root.media, [video])
  assert.equal(files.get(video.path).length, video.size)
})
