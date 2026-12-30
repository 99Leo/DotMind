import type { MindNode } from './mindmap'

export type InsertMode = 'child' | 'sibling' | 'parent'

/** A matching edit copies only its ancestor path. Unrelated branches stay shared with undo history. */
function edit(root: MindNode, change: (node: MindNode) => MindNode | undefined): MindNode {
  const result = change(root)
  if (result) return result
  for (let index = 0; index < root.children.length; index++) {
    const child = root.children[index]
    const next = edit(child, change)
    if (next === child) continue
    const children = root.children.slice()
    children[index] = next
    return { ...root, children }
  }
  return root
}

export function replaceNode(root: MindNode, replacement: MindNode): MindNode {
  return edit(root, node => node.id === replacement.id ? replacement : undefined)
}

/** Reveal a search result or suggestion target without unfolding the target itself. */
export function expandAncestors(root: MindNode, path: MindNode[]): MindNode {
  for (const node of path.slice(0, -1)) {
    if (node.collapsed) root = replaceNode(root, { ...node, collapsed: false })
  }
  return root
}

function editParent(root: MindNode, id: string, change: (parent: MindNode, index: number) => MindNode) {
  return edit(root, parent => {
    const index = parent.children.findIndex(child => child.id === id)
    if (index >= 0) return change(parent, index)
  })
}

function splice(parent: MindNode, index: number, count: number, ...nodes: MindNode[]): MindNode {
  const children = parent.children.slice()
  children.splice(index, count, ...nodes)
  return { ...parent, children }
}

/** Validate the final shape, including the hidden descendants of a folded branch. */
function validInsertion(root: MindNode) {
  const ids = new Set<string>()
  function visit(node: MindNode, depth: number): boolean {
    if (!node.id || ids.has(node.id)) return false
    if (depth > 12) throw new Error('导图最多支持 12 层嵌套，请选择更浅的主题。')
    if (ids.size >= 500) throw new Error('导图最多支持 500 个节点。')
    ids.add(node.id)
    return node.children.every(child => visit(child, depth + 1))
  }
  return visit(root, 0)
}

export function insertNode(root: MindNode, targetId: string, node: MindNode, mode: InsertMode): MindNode {
  const result = mode === 'child'
    ? edit(root, target => target.id === targetId
      ? { ...target, collapsed: false, children: [...target.children, node] }
      : undefined)
    : editParent(root, targetId, (parent, index) => {
      if (mode === 'sibling') return splice(parent, index + 1, 0, node)
      if (mode !== 'parent') return parent
      const children = [...node.children, parent.children[index]]
      return splice(parent, index, 1, { ...node, children, collapsed: false })
    })
  return result !== root && validInsertion(result) ? result : root
}

export function moveBranch(root: MindNode, sourceId: string, targetId: string): MindNode {
  let branch: MindNode | undefined
  const detached = editParent(root, sourceId, (parent, index) => {
    if (parent.id === targetId) return parent
    branch = parent.children[index]
    return splice(parent, index, 1)
  })
  if (!branch) return root
  // The detached tree excludes the entire source, so a descendant can never be a destination.
  const moved = insertNode(detached, targetId, branch, 'child')
  return moved === detached ? root : moved
}

export function reorderBranch(root: MindNode, id: string, offset: -1 | 1): MindNode {
  return editParent(root, id, (parent, index) => {
    const destination = index + offset
    if (Math.abs(offset) !== 1 || !parent.children[destination]) return parent
    const children = parent.children.slice()
    children[index] = parent.children[destination]
    children[destination] = parent.children[index]
    return { ...parent, children }
  })
}

export function removeBranch(root: MindNode, id: string, keepChildren = false): MindNode {
  return editParent(root, id, (parent, index) =>
    splice(parent, index, 1, ...(keepChildren ? parent.children[index].children : [])))
}

export function setCollapsed(root: MindNode, collapsed: boolean): MindNode {
  function visit(node: MindNode): MindNode {
    const fold = collapsed && node !== root && node.children.length > 0
    let children = node.children
    if (!fold) {
      node.children.forEach((child, index) => {
        const next = visit(child)
        if (next === child) return
        if (children === node.children) children = node.children.slice()
        children[index] = next
      })
    }
    if (children === node.children && !!node.collapsed === fold) return node
    return { ...node, collapsed: fold, children }
  }
  return visit(root)
}
