import type { MindNode } from './mindmap'
import { DEFAULT_IMAGE, type ImageSize } from './media.ts'

export type MapLayout = 'mindmap' | 'right' | 'left' | 'tree'

export const PLAYER_SIZE = {
  video: { width: 256, height: 150 },
  audio: { width: 232, height: 58 },
} as const

export type PlacedNode = {
  node: MindNode
  x: number
  y: number
  width: number
  height: number
  mediaHeight: number
  imageIndex: number
  imageSize?: ImageSize
  depth: number
  branch: number
  underlined: boolean
  direction: 'right' | 'left' | 'down'
}

type Subtree = { box: PlacedNode, children: Subtree[], span: number, anchor: number }
type LayoutOptions = {
  covers?: ReadonlyMap<string, string>
  preview?: { id: string, size: ImageSize }
  editor?: { id: string, height: number }
  underline?: boolean
  columns?: boolean
  reading?: boolean
}

const COLUMN_WIDTH = 220
const COLUMN_INDENT = 26
const TASK_WIDTH = COLUMN_WIDTH - COLUMN_INDENT

// Reading excerpts get more space than the usual three-line topic.
function measure(node: MindNode, depth: number, layout: MapLayout | 'columns', excerpt: boolean, cover?: string, preview?: ImageSize) {
  const maxLines = excerpt ? 10 : 3
  const compact = layout === 'tree' && node.content.length <= 18 && !node.content.includes('\n') && !node.media?.length
  const [font, minWidth, maxWidth, minHeight, lineHeight, inset] = depth === 0
    ? [21, 130, 300, 62, 29, 52]
    : depth === 1 ? [17, 92, 244, 48, 24, 44]
    : excerpt ? [15, 136, 268, 46, 22, 36]
    : layout === 'columns' && depth === 2 ? [15, TASK_WIDTH, TASK_WIDTH, 42, 22, 52]
    : [15, 60, compact ? 124 : 216, 36, 22, 28]
  const items = node.media ?? []
  let imageIndex = cover ? items.findIndex(item => item.path === cover && item.type.startsWith('image/')) : -1
  if (imageIndex === -1) imageIndex = items.findIndex(item => item.type.startsWith('image/'))
  const image = items[imageIndex]
  const imageSize = image && (preview || {
    displayWidth: image.displayWidth ?? DEFAULT_IMAGE.displayWidth,
    displayHeight: image.displayHeight ?? DEFAULT_IMAGE.displayHeight,
  })
  let mediaHeight = imageSize ? imageSize.displayHeight + 34 : items.length ? 32 : 0
  let width = minWidth
  let used = 0
  let lines = 1
  for (const char of node.content) {
    const em = /[il.,! ':|]/.test(char) ? 0.36 : /[mwMW]/.test(char) ? 0.9
      : /[A-Z]/.test(char) ? 0.75 : /[\x00-\x7f]/.test(char) ? 0.62 : 1
    if (char === '\n' || used + em * font > maxWidth - inset) {
      if (char !== '\n') width = maxWidth
      if (++lines > maxLines) break
      used = 0
      if (char === '\n') continue
    }
    used += em * font
    width = Math.max(width, Math.ceil(used) + inset)
  }
  if (mediaHeight) {
    const min = items.filter(item => item.type.startsWith('image/')).length > 1 ? 164 : 116
    width = Math.max(width, min, (imageSize?.displayWidth || 0) + 16)
    // Files of the same kind share one player and switch without shifting the map.
    for (const kind of ['video', 'audio'] as const) {
      if (!items.some(item => item.type.startsWith(kind + '/'))) continue
      width = Math.max(width, PLAYER_SIZE[kind].width + 16)
      mediaHeight += PLAYER_SIZE[kind].height + 5
    }
  }
  return { width, mediaHeight, imageIndex, imageSize, height: minHeight + (Math.min(lines, maxLines) - 1) * lineHeight + mediaHeight }
}

function link(parent: PlacedNode, child: PlacedNode, columns: boolean) {
  const edge = { id: child.node.id, branch: child.branch, depth: child.depth }
  if (child.direction === 'down') {
    // A common horizontal rail keeps siblings aligned even when their parent carries media.
    const x = parent.x + parent.width / 2, y = parent.y + parent.height
    const end = child.x + child.width / 2
    const mid = (y + child.y) / 2
    const r = Math.min(12, Math.abs(end - x) / 2)
    const dx = Math.sign(end - x) * r
    const path = x === end ? `M ${x} ${y} V ${child.y}`
      : `M ${x} ${y} V ${mid - r} Q ${x} ${mid} ${x + dx} ${mid} H ${end - dx} Q ${end} ${mid} ${end} ${mid + r} V ${child.y}`
    return { ...edge, path, ribbon: false }
  }

  if (columns) {
    const x = parent.x + 12, y = parent.y + parent.height
    const mid = child.y + child.height / 2
    const path = `M ${x} ${y} V ${mid - 7} Q ${x} ${mid} ${x + 7} ${mid} H ${child.x}`
    return { ...edge, path, ribbon: false }
  }

  const right = child.direction === 'right'
  const x = right ? parent.x + parent.width : parent.x
  const y = parent.y + parent.height * (parent.underlined ? 1 : .5)
  const toX = right ? child.x : child.x + child.width
  const toY = child.y + child.height * (child.underlined ? 1 : .5)
  const mid = (x + toX) / 2
  if (child.depth === 1) {
    // Two opposing curves taper continuously from the center to each main topic.
    const bend = Math.max(-2.5, Math.min(2.5, (toY - y) / 26)) * (right ? 1 : -1)
    const path = `M ${x} ${y - 4} C ${mid + bend} ${y - 4} ${mid + bend} ${toY - 1.5} ${toX} ${toY - 1.5} `
      + `V ${toY + 1.5} C ${mid - bend} ${toY + 1.5} ${mid - bend} ${y + 4} ${x} ${y + 4} Z`
    return { ...edge, path, ribbon: true }
  }
  const line = child.underlined ? ` H ${right ? child.x + child.width : child.x}` : ''
  const path = `M ${x} ${y} C ${mid} ${y} ${mid} ${toY} ${toX} ${toY}${line}`
  return { ...edge, path, ribbon: false }
}

export function layoutMap(root: MindNode, layout: MapLayout = 'mindmap',
                          { covers, preview, editor, underline = true, columns = false, reading = false }: LayoutOptions = {}) {
  const down = layout === 'tree'
  const stacked = down && columns
  const nodes: PlacedNode[] = []
  const edges: [PlacedNode, PlacedNode][] = []
  const rowHeights: number[] = []

  // The span of a subtree is measured across the direction of growth.
  function gap(depth: number) {
    if (down) return depth === 0 ? 34 : 14
    if (depth === 0) return layout === 'mindmap' && root.children.length <= 6 ? 76 : 44
    return depth === 1 ? 20 : 16
  }
  // Balance the first and last connectors, including the stroke below unboxed labels.
  function group(children: Subtree[], depth: number) {
    if (!children.length) return { span: 0, anchor: 0 }
    const span = children.reduce((sum, child) => sum + child.span, 0) + (children.length - 1) * gap(depth)
    const last = children[children.length - 1]
    const anchor = down ? span / 2 : (children[0].anchor + span - last.span + last.anchor) / 2
    return { span, anchor }
  }
  function port(box: PlacedNode) {
    return down ? box.width / 2 : box.underlined ? box.height : box.height / 2
  }

  function build(node: MindNode, depth: number, branch: number): Subtree {
    const excerpt = reading && node.role === 'quote' && depth >= 2
    const box: PlacedNode = {
      node, depth, branch, x: 0, y: 0,
      ...measure(node, depth, stacked ? 'columns' : layout, excerpt, covers?.get(node.id), preview?.id === node.id ? preview.size : undefined),
      underlined: underline && !down && depth >= 2 && !node.media?.length && !excerpt,
      direction: down ? 'down' : layout === 'left' || (layout === 'mindmap' && branch % 2 === 1) ? 'left' : 'right',
    }
    if (stacked && depth >= 2) box.direction = 'right'
    if (editor?.id === node.id) {
      box.width = Math.max(box.width, 180)
      box.height = Math.max(box.height - box.mediaHeight, editor.height)
      box.underlined = false
    }
    nodes.push(box)
    rowHeights[depth] = Math.max(rowHeights[depth] || 0, box.height)
    const children = node.collapsed ? [] : node.children.map((child, index) =>
      build(child, depth + 1, depth ? branch : index))
    if (stacked && depth > 0) {
      // A column grows to fit its widest visible descendant, including indentation.
      box.width = Math.max(box.width, depth === 1 ? COLUMN_WIDTH : 156, ...children.map(child => child.span + COLUMN_INDENT))
      return { box, children, anchor: box.width / 2, span: box.width }
    }
    const bounds = group(children, depth)
    const anchor = Math.max(port(box), bounds.anchor)
    const span = anchor + Math.max((down ? box.width : box.height) - port(box), bounds.span - bounds.anchor)
    return { box, children, anchor, span }
  }

  function placeColumn(parent: PlacedNode, children: Subtree[]): number {
    let bottom = parent.y + parent.height
    for (const child of children) {
      const { box } = child
      box.x = parent.x + COLUMN_INDENT
      box.width = parent.width - COLUMN_INDENT
      box.y = bottom + (parent.depth === 1 && child === children[0] ? 34 : 14)
      edges.push([parent, box])
      bottom = placeColumn(box, child.children)
    }
    return bottom
  }

  function place(parent: PlacedNode, children: Subtree[]) {
    let cursor = (down ? parent.x : parent.y) + port(parent) - group(children, parent.depth).anchor
    const distance = down ? 68 : parent.depth === 0 ? 112 : parent.depth === 1 ? 60 : 44
    for (const { box, span, anchor, children: descendants } of children) {
      if (down) {
        box.x = cursor + anchor - port(box)
        box.y = parent.y + rowHeights[parent.depth] + distance
      } else {
        box.x = box.direction === 'left' ? parent.x - distance - box.width : parent.x + parent.width + distance
        box.y = cursor + anchor - port(box)
      }
      edges.push([parent, box])
      if (stacked) placeColumn(box, descendants)
      else place(box, descendants)
      cursor += span + gap(parent.depth)
    }
  }

  const { box, children } = build(root, 0, 0)
  if (layout === 'mindmap') {
    place(box, children.filter(child => child.box.direction === 'right'))
    place(box, children.filter(child => child.box.direction === 'left'))
  } else place(box, children)

  const offsetX = 40 - Math.min(...nodes.map(item => item.x))
  const offsetY = 40 - Math.min(...nodes.map(item => item.y))
  let width = 0
  let height = 0
  for (const item of nodes) {
    item.x += offsetX
    item.y += offsetY
    width = Math.max(width, item.x + item.width + 40)
    height = Math.max(height, item.y + item.height + 40)
  }
  return { nodes, links: edges.map(([parent, child]) => link(parent, child, stacked)), width, height }
}
