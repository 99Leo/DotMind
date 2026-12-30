import { restoreMap, type MindNode } from './mindmap.ts'
import { CHUNK_BYTES, collectMedia, decodeChunk, readChunk, sendChunk } from './media.ts'

const MAX_JSON = 8 * 1024 * 1024
const MEDIA_START = ',"mediaData":['

// Portable exports contain the binary data once per distinct file. Keep blocks
// on their own lines so large backups never need one giant JSON string.
export async function portableJson(document: object, roots: MindNode[]): Promise<Blob> {
  const files = collectMedia(roots)
  const json = JSON.stringify(document)
  if (!files.size) return new Blob([json, '\n'], { type: 'application/json' })
  const parts: BlobPart[] = [json.slice(0, -1), MEDIA_START, '\n']
  let first = true
  for (const item of files.values()) {
    for (let offset = 0; offset < item.size; offset += CHUNK_BYTES) {
      const data = await readChunk(item, offset)
      decodeChunk(item, offset, data)
      const block = JSON.stringify({ path: item.path, offset, data })
      parts.push(new Blob([first ? '' : ',\n', block]))
      first = false
    }
  }
  return new Blob([...parts, '\n]}\n'], { type: 'application/json' })
}

async function* lines(file: Blob) {
  const reader = file.stream().pipeThrough(new TextDecoderStream()).getReader()
  let tail = ''
  try {
    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      const rows = (tail + value).split('\n')
      tail = rows.pop()!
      if (tail.length > MAX_JSON) throw new Error('导图 JSON 过大。')
      for (const row of rows) yield row.trimEnd()
    }
    if (tail) yield tail.trimEnd()
  } finally { await reader.cancel() }
}

async function* blocks(rows: AsyncGenerator<string>) {
  let last = false
  for await (const line of rows) {
    if (line === ']}') {
      if (!last || !(await rows.next()).done) break
      return
    }
    if (last || line.length > CHUNK_BYTES * 2) break
    last = !line.endsWith(',')
    yield JSON.parse(last ? line : line.slice(0, -1))
  }
  throw new Error('媒体数据不完整，请重新导出项目。')
}

export async function importProject(file: Blob) {
  const rows = lines(file)
  const first = (await rows.next()).value
  const streamed = first?.endsWith(MEDIA_START)
  if (!streamed && file.size > MAX_JSON) throw new Error('导图 JSON 不能超过 8 MB。请使用应用导出的项目文件。')
  if (!streamed) await rows.return(undefined)
  const doc = JSON.parse(streamed ? first.slice(0, -MEDIA_START.length) + '}' : await file.text())
  if (Array.isArray(doc?.maps)) throw new Error('请选择单个项目的 JSON 文件。')
  const project = restoreMap(doc)
  const files = collectMedia([project.root])
  const chunks = streamed ? blocks(rows) : doc.mediaData
  if (chunks === undefined) {
    // A raw project.json only has relative references. It can still be
    // duplicated if the original project is present in this workspace.
    for (const item of files.values()) {
      try { decodeChunk(item, 0, await readChunk(item, 0)) }
      catch { throw new Error('找不到关联的媒体文件。请在原项目中使用「导出 JSON」后重新导入。') }
    }
    return project
  }
  if (!streamed && !Array.isArray(chunks)) throw new Error('媒体数据格式无效。')
  const offsets = new Map<string, number>()
  for await (const block of chunks) {
    const item = files.get(block?.path)
    if (!item || (offsets.get(item.path) || 0) !== block.offset || block.offset >= item.size) {
      throw new Error('媒体文件与导图不匹配。')
    }
    const bytes = decodeChunk(item, block.offset, block.data)
    await sendChunk(item, block.offset, block.data)
    offsets.set(item.path, block.offset + bytes.length)
  }
  for (const item of files.values()) {
    if (offsets.get(item.path) !== item.size) throw new Error('导入的媒体文件不完整。')
  }
  return project
}
