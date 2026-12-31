import { normalizeMedia, type MediaItem } from './media.ts'
import type { MapLayout } from './mapLayout'

export const layouts = {
  mindmap: '思维导图', right: '向右逻辑图', left: '向左逻辑图', tree: '组织结构图',
} as const

export const themes = {
  iris: { name: '鸢尾', root: '#423886', paper: '#fcfcff', line: true,
    colors: ['#8362ec', '#13aa96', '#f18b42', '#438bed', '#df5a92', '#83a83b'] },
  ocean: { name: '海岸', root: '#124c83', paper: '#f6faff', line: false,
    colors: ['#397fe4', '#169daf', '#6672d8', '#338cc5', '#5664ab', '#2899a1'] },
  forest: { name: '松林', root: '#19584a', paper: '#fafbf6', line: true,
    colors: ['#3c9878', '#8ba13f', '#ce9340', '#388d98', '#5c9160', '#978148'] },
  sunset: { name: '落日', root: '#893c54', paper: '#fffbf7', line: false,
    colors: ['#ea7652', '#d75686', '#de9926', '#a864bd', '#df606d', '#b88156'] },
} as const
export type MapTheme = keyof typeof themes

export function branchColor(theme: typeof themes[MapTheme], index: number) {
  return theme.colors[index % theme.colors.length]
}

export const roles = ['pool', 'shortlist', 'todo', 'doing', 'done', 'chapter', 'quote', 'reflection'] as const
export type TopicRole = typeof roles[number]

export interface MindNode {
  id: string
  content: string
  children: MindNode[]
  role?: TopicRole
  collapsed?: boolean
  media?: MediaItem[]
}

export interface MindMap {
  id: string
  title: string
  updatedAt: number
  root: MindNode
  layout?: MapLayout
  theme?: MapTheme
  template?: Exclude<ProjectTemplate, 'blank'>
}

export type Suggestion = { content: string, children?: Suggestion[], sourceIds?: number[] }

export function makeId(): string {
  return globalThis.crypto?.randomUUID?.() || `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`
}

export function makeNode(content: string, children: MindNode[] = []): MindNode {
  return { id: makeId(), content, children }
}

export const projectTemplates = [
  { id: 'blank', title: '新建项目', subtitle: '空白思维导图' },
  { id: 'ideas', title: '头脑风暴', subtitle: '从问题到创意' },
  { id: 'plan', title: '项目规划', subtitle: '拆解目标与任务' },
  { id: 'notes', title: '读书笔记', subtitle: '梳理要点与感悟' },
] as const
export type ProjectTemplate = typeof projectTemplates[number]['id']

export type TemplateSeed = {
  question?: string, goal?: string, items?: string[], author?: string, chapter?: string
}

export const sections = {
  pool: '灵感池', shortlist: '入选方案', todo: '待办', doing: '进行中', done: '已完成',
}

export function section(role: keyof typeof sections, children: MindNode[] = []): MindNode {
  return { ...makeNode(sections[role], children), role }
}

export function newProject(title: string, template: ProjectTemplate = 'blank', seed: TemplateSeed = {}): MindMap {
  const base = { id: makeId(), title, updatedAt: Date.now() }
  const topics = (...labels: string[]) => labels.map(text => makeNode(text))
  switch (template) {
    case 'blank':
      return { ...base, layout: 'mindmap', theme: 'iris', root: makeNode(title) }
    case 'ideas':
      return { ...base, template, layout: 'mindmap', theme: 'iris', root: makeNode(seed.question || title, [
        section('pool', topics(...(seed.items || []))),
        makeNode('换个角度', topics('第一次接触的人会怎么做？', '只有一天时间，能试什么？')),
        section('shortlist'),
        makeNode('反向思考', topics('怎样做一定会失败？', '把最麻烦的一步去掉呢？')),
      ]) }
    case 'plan':
      return { ...base, template, layout: 'tree', theme: 'ocean', root: makeNode(title, [
        makeNode('交付目标', topics(seed.goal || '最终要交付什么？', '怎样才算验收通过？')),
        section('todo', topics(...(seed.items?.length ? seed.items : ['确认范围和分工', '完成第一版', '组织评审与验收']))),
        section('doing'), section('done'),
      ]) }
    case 'notes':
      return { ...base, template, layout: 'right', theme: 'forest', root: makeNode(title, [
        makeNode('阅读前', topics(...(seed.author ? ['作者 · ' + seed.author] : []), '我想从书里找到什么答案？')),
        { ...makeNode(seed.chapter || '第一章', topics('用自己的话概括核心观点', '作者给出了哪些证据？')), role: 'chapter' },
        makeNode('读后回顾', topics('我改变了什么看法？', '可以试着做哪件事？')),
      ]) }
  }
}

// Match the portable folder names used by the draft store.
export function folderName(title: string) {
  const name = title.trim().replace(/[<>:"/\\|?*\x00-\x1f\x7f]/g, '_').replace(/[.\s]+$/, '') || '未命名项目'
  return /^(?:con|prn|aux|nul|conin\$|conout\$|clock\$|(?:com|lpt)[1-9¹²³]) *(?:\.|$)/i.test(name) ? '_' + name : name
}

export function availableName(title: string, projects: MindMap[], exceptId = '', folders: Record<string, string> = {}) {
  const taken = new Set(['.workspace.json'])
  for (const project of projects) {
    if (project.id === exceptId) continue
    taken.add(folderName(project.title).toLowerCase())
    if (folders[project.id]) taken.add(folders[project.id].toLowerCase())
  }
  const base = Array.from(folderName(title)).slice(0, 80).join('')
  let name = base
  for (let i = 2; taken.has(name.toLowerCase()); i++) {
    const suffix = ' (' + i + ')'
    name = Array.from(base).slice(0, 80 - suffix.length).join('') + suffix
  }
  return name
}

/** Validate a tree; imports get fresh IDs while the project file keeps stable IDs. */
export function normalizeTree(input: unknown, preserveIds = false): MindNode {
  let count = 0
  const ids = new Set<string>()
  function visit(value: unknown, depth: number): MindNode {
    if (!value || typeof value !== 'object' || depth > 12 || ++count > 500) throw new Error('导图最多支持 500 个节点和 12 层结构。')
    const item = value as Record<string, unknown>
    const content = typeof item.content === 'string' && item.content.length <= 160 ? item.content.trim() : ''
    if (!content) throw new Error('节点内容必须是 1 至 160 个字符。')
    if (item.children !== undefined && !Array.isArray(item.children)) throw new Error('子节点格式无效。')
    if (preserveIds && (typeof item.id !== 'string' || !item.id || item.id.length > 128 || ids.has(item.id))) throw new Error('节点 ID 无效或重复。')
    const id = preserveIds ? item.id as string : makeId()
    if (preserveIds) ids.add(id)
    const node: MindNode = { id, content, children: ((item.children || []) as unknown[]).map(child => visit(child, depth + 1)) }
    if (roles.includes(item.role as TopicRole)) node.role = item.role as TopicRole
    if (item.collapsed === true) node.collapsed = true
    if (item.media !== undefined) node.media = normalizeMedia(item.media)
    return node
  }
  return visit(input, 0)
}

export function restoreMap(value: unknown, preserveIds = false): MindMap {
  if (!value || typeof value !== 'object') throw new Error('导图格式无效。')
  const item = value as Record<string, unknown>
  const root = normalizeTree(item.root ?? item, preserveIds)
  const title = typeof item.title === 'string' ? item.title.trim() : ''
  return {
    id: preserveIds && typeof item.id === 'string' && item.id ? item.id : makeId(),
    title: (title || root.content).slice(0, 80),
    updatedAt: preserveIds && typeof item.updatedAt === 'number' ? item.updatedAt : Date.now(),
    root,
    ...(item.template === 'ideas' || item.template === 'plan' || item.template === 'notes' ? { template: item.template } : {}),
    ...(typeof item.layout === 'string' && Object.hasOwn(layouts, item.layout) ? { layout: item.layout as MapLayout } : {}),
    ...(typeof item.theme === 'string' && Object.hasOwn(themes, item.theme) ? { theme: item.theme as MapTheme } : {}),
  }
}

export function duplicateMap(map: MindMap): MindMap {
  return { ...map, id: makeId(), title: `${map.title.slice(0, 76)}（副本）`, updatedAt: Date.now(), root: normalizeTree(map.root) }
}

/** Return the root-to-node path, including nodes hidden by a collapsed branch. */
export function findNodePath(root: MindNode, id: string): MindNode[] {
  const path: MindNode[] = []
  function visit(node: MindNode): boolean {
    path.push(node)
    if (node.id === id || node.children.some(visit)) return true
    path.pop()
    return false
  }
  visit(root)
  return path
}

export function findNode(root: MindNode, id: string): MindNode | undefined {
  return findNodePath(root, id).at(-1)
}

export function countNodes(root: MindNode): number {
  return 1 + root.children.reduce((sum, child) => sum + countNodes(child), 0)
}

export function markdown(root: MindNode): string {
  const lines: string[] = []
  function visit(node: MindNode, depth: number) {
    lines.push(`${'  '.repeat(depth)}- ${node.content.replace(/\r?\n/g, ' ')}`)
    node.children.forEach(child => visit(child, depth + 1))
  }
  visit(root, 0)
  return lines.join('\n') + '\n'
}

/** Import Markdown headings, nested lists, text and fenced code as an editable tree. */
export function parseMarkdown(text: string, fallbackTitle = '导入的导图'): MindNode {
  type RawNode = { content: string, children: RawNode[] }
  const roots: RawNode[] = []
  const headings: { level: number, node: RawNode }[] = []
  const lists: { indent: number, node: RawNode }[] = []
  let code: { marker: string, length: number, node: RawNode } | null = null
  let count = 0
  function add(content: string, parent?: RawNode): RawNode {
    const value = content.trim()
    if (!value || value.length > 160) throw new Error('Markdown 中的每个节点必须是 1 至 160 个字符。')
    if (++count > 500) throw new Error('导图最多支持 500 个节点。')
    const node: RawNode = { content: value, children: [] }
    ;(parent ? parent.children : roots).push(node)
    return node
  }
  const currentParent = () => lists.at(-1)?.node || headings.at(-1)?.node
  for (const line of text.replace(/^\uFEFF/, '').split(/\r\n?|\n/)) {
    const fence = line.match(/^ {0,3}(`{3,}|~{3,})(.*)$/)
    if (code) {
      if (fence && fence[1][0] === code.marker && fence[1].length >= code.length && !fence[2].trim()) code = null
      else if (line.trim()) add(line, code.node)
      continue
    }
    if (fence) {
      const language = fence[2].trim()
      const node = add(language ? `代码块：${language}` : '代码块', currentParent())
      code = { marker: fence[1][0], length: fence[1].length, node }
      continue
    }
    if (!line.trim() || /^\s*(?:-{3,}|\*{3,}|_{3,})\s*$/.test(line)) continue
    const heading = line.match(/^ {0,3}(#{1,6})\s+(.+?)\s*$/)
    if (heading) {
      const level = heading[1].length
      while (headings.length && headings[headings.length - 1].level >= level) headings.pop()
      lists.length = 0
      const node = add(heading[2].replace(/\s+#+\s*$/, ''), headings.at(-1)?.node)
      headings.push({ level, node })
      continue
    }
    const list = line.match(/^([ \t]*)(?:[-+*]|\d{1,9}[.)])\s+(.+?)\s*$/)
    if (list) {
      const indent = list[1].replace(/\t/g, '    ').length
      while (lists.length && lists[lists.length - 1].indent >= indent) lists.pop()
      const node = add(list[2], currentParent())
      lists.push({ indent, node })
      continue
    }
    const indent = (line.match(/^[ \t]*/)?.[0] || '').replace(/\t/g, '    ').length
    while (lists.length && lists[lists.length - 1].indent >= indent) lists.pop()
    add(line, currentParent())
  }
  if (code) throw new Error('Markdown 代码块没有结束标记。')
  if (!roots.length) throw new Error('Markdown 文件没有可导入的内容。')
  const title = fallbackTitle.trim().slice(0, 160) || '导入的导图'
  return normalizeTree(roots.length === 1 ? roots[0] : { content: title, children: roots })
}

export function fromSuggestions(suggestions: Suggestion[]): MindNode[] {
  return suggestions.map(item => makeNode(item.content, fromSuggestions(item.children || [])))
}

export function offlineSuggestions(topic: string, mode: string, instruction = ''): Suggestion[] {
  topic = topic.replace(/\s+/g, ' ').trim()
  topic = topic.length > 48 ? `${topic.slice(0, 47)}…` : topic
  const focus = instruction.replace(/\s+/g, ' ').trim().slice(0, 36)
  const options: Record<string, string[]> = {
    ideas: [`把「${topic}」缩小成一天内能尝试的版本，会是什么？`, `反过来做「${topic}」的关键步骤，可能发现什么？`, `另一个领域会怎样解决「${topic}」中的难题？`, focus ? `围绕「${focus}」，现有资源还能如何组合？` : `为「${topic}」寻找一种更简单的替代方案。`],
    questions: [`「${topic}」依赖了哪些尚未验证的假设？`, `谁最需要「${topic}」，我们忽略了谁？`, `什么证据会让我们改变对「${topic}」的看法？`, focus ? `「${focus}」如何影响这个想法的边界？` : `如果暂时不做「${topic}」，会发生什么？`],
    perspectives: [`第一次接触「${topic}」的人会遇到什么？`, `对「${topic}」持怀疑态度的人可能反对什么？`, `一年后回看「${topic}」，哪些长期影响最重要？`, `时间和资源减半时，「${topic}」应保留什么？`],
    actions: [`用一句话写下「${topic}」最需要验证的假设。`, `为「${topic}」设计一个一天内能完成的小实验。`, `找一位与「${topic}」相关的人，询问具体反馈。`, focus ? `针对「${focus}」设定一个可观察的成功信号。` : `为「${topic}」确定一个可观察的成功信号。`],
  }
  return (options[mode] || options.ideas).map(content => ({ content, children: [] }))
}
