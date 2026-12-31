import { findNodePath, makeNode, section, type MindNode, type sections } from './mindmap.ts'
import { expandAncestors, insertNode, moveBranch } from './treeEdit.ts'

export const stages = ['todo', 'doing', 'done'] as const
export type Stage = typeof stages[number]
export type Section = keyof typeof sections
export type Change = { root: MindNode, id: string }

// Only immediate children of a status column count as tasks. Subtasks and
// details travel with their parent, including when a task is dragged by hand.
export function planState(root: MindNode) {
  const tasks = new Map<string, Stage>()
  let completed = 0
  for (const column of root.children) {
    const stage = stages.find(key => key === column.role)
    if (!stage) continue
    for (const task of column.children) {
      tasks.set(task.id, stage)
      if (stage === 'done') completed++
    }
  }
  return { tasks, completed, percent: tasks.size ? Math.round(100 * completed / tasks.size) : 0 }
}

function reveal(root: MindNode, id: string): Change {
  const path = findNodePath(root, id)
  if (!path.length) throw new Error('未找到目标主题，请重新选择。')
  return { root: expandAncestors(root, path), id }
}

// Roles survive renaming, reordering, and ID changes on import. Recreate a
// deleted destination only when needed, as part of the same undoable change.
export function placeIn(root: MindNode, role: Section, item: MindNode | string): Change {
  let destination = root.children.find(child => child.role === role)
  if (!destination) {
    destination = section(role)
    root = insertNode(root, root.id, destination, 'child')
  }
  if (typeof item === 'string') {
    return reveal(moveBranch(root, item, destination.id), item)
  }
  return reveal(insertNode(root, destination.id, item, 'child'), item.id)
}

export function newTask(title: string, owner: string, due: string) {
  const details: MindNode[] = []
  if (owner) details.push(makeNode('负责人 · ' + owner))
  if (due) details.push(makeNode('截止 · ' + due))
  return makeNode(title, details)
}

export function addChapter(root: MindNode, title: string): Change {
  const last = root.children.filter(child => child.role === 'chapter').at(-1)
  const chapter: MindNode = { ...makeNode(title), role: 'chapter' }
  return reveal(insertNode(root, last?.id ?? root.id, chapter, last ? 'sibling' : 'child'), chapter.id)
}

export function addReadingNote(root: MindNode, chapterId: string, thought: string, quote = '', page = ''): Change {
  const note: MindNode = { ...makeNode(thought), role: 'reflection' }
  const entry: MindNode = quote ? {
    ...makeNode((page ? 'P.' + page + '  ' : '') + '“' + quote + '”', thought ? [note] : []),
    role: 'quote',
  } : note
  if (!entry.content.trim() || entry.content.length > 160 || thought.length > 160) {
    throw new Error('每条笔记需填写 1 至 160 个字符。')
  }
  return reveal(insertNode(root, chapterId, entry, 'child'), entry.id)
}
