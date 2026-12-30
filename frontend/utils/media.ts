import type { MindNode } from './mindmap'

export type ImageSize = { displayWidth: number, displayHeight: number }
export type MediaItem = { path: string, name: string, type: string, size: number } & Partial<ImageSize>
export const DEFAULT_IMAGE = { displayWidth: 144, displayHeight: 96 }
const MIN_WIDTH = 64, MIN_HEIGHT = 40, MAX_WIDTH = 480, MAX_HEIGHT = 360
export const MAX_MEDIA_PER_NODE = 8
export const MAX_MEDIA_BYTES = 32 * 1024 * 1024
export const MEDIA_ACCEPT = '.png,.jpg,.jpeg,.webp,.gif,.mp3,.wav,.mp4,.webm'
const types: Record<string, string> = {
  png: 'image/png', jpg: 'image/jpeg', webp: 'image/webp', gif: 'image/gif',
  mp3: 'audio/mpeg', wav: 'audio/wav', mp4: 'video/mp4', webm: 'video/webm',
}
// A multiple of three keeps each block independently encodable over the desktop JSON pipe.
export const CHUNK_BYTES = 384 * 1024

export function normalizeMedia(input: unknown): MediaItem[] {
  if (!Array.isArray(input) || input.length > MAX_MEDIA_PER_NODE) throw new Error('每个主题最多添加 8 个媒体文件。')
  const seen = new Set<string>()
  return input.map(item => {
    if (!item || typeof item !== 'object') throw new Error('媒体信息无效。')
    const { path, type, size, name } = item
    const ext = typeof path === 'string' && /^media\/[0-9a-f]{64}\.([a-z0-9]+)$/.exec(path)?.[1]
    if (!ext || !Object.hasOwn(types, ext) || types[ext] !== type || seen.has(path)) throw new Error('媒体路径、类型无效或文件重复。')
    if (typeof name !== 'string' || !name.trim() || Array.from(name).length > 160 || name === '.' || name === '..' || /[\\/:\x00-\x1f\x7f\ud800-\udfff]/u.test(name)) throw new Error('媒体文件名无效，请使用 160 个字符以内的文件名。')
    if (!Number.isSafeInteger(size) || size <= 0 || size > MAX_MEDIA_BYTES) throw new Error('媒体文件不能为空，单个文件不能超过 32 MB。')
    seen.add(path)
    const result: MediaItem = { path, name, type, size }
    if (item.displayWidth !== undefined || item.displayHeight !== undefined) {
      const { displayWidth: w, displayHeight: h } = item
      if (!type.startsWith('image/') || !Number.isInteger(w) || w < MIN_WIDTH || w > MAX_WIDTH ||
          !Number.isInteger(h) || h < MIN_HEIGHT || h > MAX_HEIGHT) throw new Error('节点图片显示尺寸无效。')
      result.displayWidth = w
      result.displayHeight = h
    }
    return result
  })
}

// Project movement onto the lower-right diagonal in unscaled map coordinates.
export function resizeImage(start: ImageSize, dx: number, dy: number, zoom: number): ImageSize {
  const { displayWidth: w, displayHeight: h } = start
  const scale = 1 + (w * dx + h * dy) / (zoom * (w * w + h * h))
  const bounded = Math.max(MIN_WIDTH / w, MIN_HEIGHT / h, Math.min(scale, MAX_WIDTH / w, MAX_HEIGHT / h))
  return { displayWidth: Math.round(w * bounded), displayHeight: Math.round(h * bounded) }
}

async function initialImageSize(file: File): Promise<ImageSize> {
  if (typeof Image === 'undefined') return DEFAULT_IMAGE
  const image = new Image()
  const url = URL.createObjectURL(file)
  try {
    image.src = url
    await image.decode()
    const ratio = image.naturalWidth / image.naturalHeight
    return {
      displayWidth: Math.max(90, Math.min(168, Math.round(126 * ratio))),
      displayHeight: Math.max(64, Math.min(126, Math.round(168 / ratio))),
    }
  } catch { throw new Error('图片无法读取，请检查文件格式。') }
  finally { URL.revokeObjectURL(url) }
}

export function collectMedia(roots: MindNode[]) {
  const files = new Map<string, MediaItem>()
  function visit(node: MindNode) {
    for (const item of node.media || []) {
      const existing = files.get(item.path)
      if (existing && existing.size !== item.size) throw new Error('同一媒体文件的大小信息不一致。')
      files.set(item.path, item)
    }
    node.children.forEach(visit)
  }
  roots.forEach(visit)
  return files
}

async function request(action: 'read' | 'upload', body: object) {
  const response = await fetch('/api/media/' + action, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })
  const result = await response.json()
  if (!response.ok) throw new Error(result.error || '无法访问本地媒体文件。')
  return result
}

function encode(bytes: Uint8Array) {
  let binary = ''
  for (let i = 0; i < bytes.length; i += 16384) binary += String.fromCharCode(...bytes.subarray(i, i + 16384))
  return btoa(binary)
}

export function decodeChunk(item: MediaItem, offset: number, data: unknown) {
  const expected = Math.min(item.size - offset, CHUNK_BYTES)
  if (typeof data !== 'string' || data.length !== Math.ceil(expected / 3) * 4) throw new Error('媒体文件不完整。')
  const binary = atob(data)
  if (binary.length !== expected) throw new Error('媒体文件不完整。')
  const bytes = new Uint8Array(expected)
  for (let i = 0; i < expected; i++) bytes[i] = binary.charCodeAt(i)
  return bytes
}

export async function sendChunk(item: MediaItem, offset: number, data: string) {
  const result = await request('upload', { item, offset, data })
  if (!result.ok) throw new Error('添加媒体失败，请重试。')
}

export async function uploadMedia(file: File): Promise<MediaItem> {
  if (!file.size || file.size > MAX_MEDIA_BYTES) throw new Error('媒体文件不能为空，单个文件不能超过 32 MB。')
  const suffix = file.name.split('.').pop()?.toLowerCase()
  const ext = suffix === 'jpeg' ? 'jpg' : suffix
  if (!ext || !Object.hasOwn(types, ext)) throw new Error('请选择 PNG、JPEG、GIF、WebP、MP3、WAV、MP4 或 WebM 文件。')
  const bytes = await file.arrayBuffer()
  const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))
  const digest = Array.from(hash, byte => byte.toString(16).padStart(2, '0')).join('')
  const [item] = normalizeMedia([{ path: 'media/' + digest + '.' + ext, name: file.name, type: types[ext], size: file.size }])
  if (item.type.startsWith('image/')) Object.assign(item, await initialImageSize(file))
  for (let offset = 0; offset < file.size; offset += CHUNK_BYTES) {
    const chunk = new Uint8Array(bytes, offset, Math.min(CHUNK_BYTES, file.size - offset))
    await sendChunk(item, offset, encode(chunk))
  }
  return item
}

export async function readChunk(item: MediaItem, offset: number): Promise<string> {
  const result = await request('read', { path: item.path, offset })
  return result.data
}

const pending = new Map<string, Promise<Blob>>()
export async function readMedia(item: MediaItem): Promise<Blob> {
  const key = item.path + ':' + item.size
  const running = pending.get(key)
  if (running) return running
  async function load() {
    const parts: BlobPart[] = []
    for (let offset = 0; offset < item.size; offset += CHUNK_BYTES) {
      parts.push(decodeChunk(item, offset, await readChunk(item, offset)))
    }
    return new Blob(parts, { type: item.type })
  }
  const promise = load()
  pending.set(key, promise)
  try { return await promise }
  finally { pending.delete(key) }
}
