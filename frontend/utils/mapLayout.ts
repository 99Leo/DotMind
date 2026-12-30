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
  direction: 'right' | 'left' | 'down'
}

type Subtree = { box: PlacedNode, children: Subtree[], span: number }

// Keep layout independent of the DOM. Reserve up to three lines for a topic.
function measure(node: MindNode, depth: number, cover?: string, preview?: ImageSize) {
  const [font, minWidth, maxWidth, minHeight, lineHeight] = depth === 0
    ? [18, 114, 260, 54, 25] : depth === 1 ? [15, 80, 220, 42, 21] : [14, 60, 195, 34, 20]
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
    if (char === '\n' || used + em * font > maxWidth - 36) {
      if (char !== '\n') width = maxWidth
      if (++lines > 3) break
      used = 0
      if (char === '\n') continue
    }
    used += em * font
    width = Math.max(width, Math.ceil(used) + 36)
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
  return { width, mediaHeight, imageIndex, imageSize, height: minHeight + (Math.min(lines, 3) - 1) * lineHeight + mediaHeight }
}

function link(parent: PlacedNode, child: PlacedNode) {
  const down = child.direction === 'down'
  const right = child.direction === 'right'
  const x = parent.x + parent.width * (down ? 0.5 : right ? 1 : 0)
  const y = parent.y + parent.height * (down ? 1 : 0.5)
  const toX = child.x + child.width * (down ? 0.5 : right ? 0 : 1)
  const toY = child.y + child.height * (down ? 0 : 0.5)
  const mid = down ? (y + toY) / 2 : (x + toX) / 2
  const controls = down ? `${x} ${mid}, ${toX} ${mid}` : `${mid} ${y}, ${mid} ${toY}`
  return { id: child.node.id, branch: child.branch, depth: child.depth, path: `M ${x} ${y} C ${controls}, ${toX} ${toY}` }
}

export function layoutMap(root: MindNode, layout: MapLayout = 'mindmap',
                          covers?: ReadonlyMap<string, string>, preview?: { id: string, size: ImageSize }) {
  const down = layout === 'tree'
  const nodes: PlacedNode[] = []
  const edges: [PlacedNode, PlacedNode][] = []
  const rowHeights: number[] = []

  // The span of a subtree is measured across the direction of growth.
  function gap(depth: number) {
    return depth === 0 ? 48 : 24
  }
  function groupSpan(children: Subtree[], depth: number) {
    return children.reduce((sum, child) => sum + child.span, 0) + Math.max(0, children.length - 1) * gap(depth)
  }

  function build(node: MindNode, depth: number, branch: number): Subtree {
    const box: PlacedNode = {
      node, depth, branch, x: 0, y: 0, ...measure(node, depth, covers?.get(node.id), preview?.id === node.id ? preview.size : undefined),
      direction: down ? 'down' : layout === 'left' || (layout === 'mindmap' && branch % 2 === 1) ? 'left' : 'right',
    }
    nodes.push(box)
    rowHeights[depth] = Math.max(rowHeights[depth] || 0, box.height)
    const children = node.collapsed ? [] : node.children.map((child, index) =>
      build(child, depth + 1, depth ? branch : index))
    const span = Math.max(down ? box.width : box.height, groupSpan(children, depth))
    return { box, children, span }
  }

  function place(parent: PlacedNode, children: Subtree[]) {
    const center = down ? parent.x + parent.width / 2 : parent.y + parent.height / 2
    let cursor = center - groupSpan(children, parent.depth) / 2
    const distance = parent.depth === 0 ? 88 : 60
    for (const { box, span, children: descendants } of children) {
      if (down) {
        box.x = cursor + (span - box.width) / 2
        box.y = parent.y + rowHeights[parent.depth] + distance
      } else {
        box.x = box.direction === 'left' ? parent.x - distance - box.width : parent.x + parent.width + distance
        box.y = cursor + (span - box.height) / 2
      }
      edges.push([parent, box])
      place(box, descendants)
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
  return { nodes, links: edges.map(([parent, child]) => link(parent, child)), width, height }
}
