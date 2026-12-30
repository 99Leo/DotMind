import test from 'node:test'
import assert from 'node:assert/strict'
import { findNode, findNodePath, markdown, normalizeTree, offlineSuggestions, fromSuggestions, countNodes, parseMarkdown, newProject, projectTemplates, folderName, availableName, duplicateMap, restoreMap } from '../frontend/utils/mindmap.ts'

test('duplicate labels remain independently addressable after import', () => {
  const root = normalizeTree({ content: '主题', children: [{ content: '重复' }, { content: '重复' }] })
  assert.notEqual(root.children[0].id, root.children[1].id)
  assert.equal(findNode(root, root.children[1].id), root.children[1])
  const path = findNodePath(root, root.children[1].id)
  assert.equal(path.at(-1), root.children[1])
  assert.equal(path.at(-2), root)
  assert.deepEqual(path.map(node => node.content), ['主题', '重复'])
  assert.equal(markdown(root), '- 主题\n  - 重复\n  - 重复\n')
})

test('a selection path skips unrelated branches and can reach collapsed descendants', () => {
  const root = normalizeTree({ content: '主题', children: [
    { content: '左侧', children: [{ content: '目标' }] },
    { content: '右侧', collapsed: true, children: [{ content: '目标' }] },
  ] })
  const right = root.children[1]
  const leaf = right.children[0]
  assert.deepEqual(findNodePath(root, leaf.id), [root, right, leaf])
  assert.deepEqual(findNodePath(root, root.id), [root])
  assert.equal(findNodePath(root, root.id).at(-2), undefined)
  assert.deepEqual(findNodePath(root, 'unknown'), [])
  assert.equal(findNode(root, 'unknown'), undefined)
})

test('restoring a saved map keeps its metadata, while importing it creates a new map', () => {
  const stored = { ...newProject('未命名项目'), updatedAt: 1 }
  assert.deepEqual(restoreMap(stored, true), stored)
  const imported = restoreMap(stored)
  assert.notEqual(imported.id, stored.id)
  assert.notEqual(imported.root.id, stored.root.id)
  assert.equal(imported.title, stored.title)
  assert.ok(imported.updatedAt > stored.updatedAt)
  assert.equal(imported.theme, stored.theme)
  assert.equal(imported.layout, stored.layout)
  assert.equal(restoreMap({ ...stored, layout: 'invalid' }).layout, undefined)
  assert.equal(restoreMap({ ...stored, theme: '__proto__' }).theme, undefined)
  assert.equal(duplicateMap({ ...stored, theme: 'sunset' }).theme, 'sunset')
  assert.equal(restoreMap(stored.root).title, stored.root.content)
  assert.throws(() => restoreMap(null))
})

test('imports reject malformed or overly large trees', () => {
  assert.throws(() => normalizeTree({ content: '主题', children: 'not an array' }))
  assert.throws(() => normalizeTree({ content: '主题', children: Array.from({ length: 500 }, () => ({ content: '节点' })) }))
})

test('project file restores stable IDs while imports receive fresh IDs', () => {
  const stored = { id: 'root-id', content: '主题', children: [{ id: 'child-id', content: '节点', children: [] }] }
  const restored = normalizeTree(stored, true)
  assert.deepEqual(restored, stored)
  assert.equal(normalizeTree({ ...stored, collapsed: true }, true).collapsed, true)
  assert.equal(restored.id, 'root-id')
  assert.equal(restored.children[0].id, 'child-id')
  assert.notEqual(normalizeTree(stored).id, 'root-id')
  assert.throws(() => normalizeTree({ ...stored, children: [{ id: 'root-id', content: '重复', children: [] }] }, true))
})

test('offline prompts can be converted to separate editable nodes', () => {
  const suggestions = offlineSuggestions('学习', 'questions')
  const root = normalizeTree({ content: '学习', children: [] })
  root.children.push(...fromSuggestions(suggestions))
  assert.equal(countNodes(root), 5)
  assert.equal(new Set(root.children.map(node => node.id)).size, 4)
  assert.ok(root.children.every(node => node.content))
  assert.ok(offlineSuggestions('阅读习惯', 'questions', '时间有限').some(item => item.content.includes('时间有限')))
  assert.ok(offlineSuggestions('阅读习惯', 'perspectives').every(item => item.content.includes('阅读习惯')))
})

test('Markdown export imports back into the same hierarchy', () => {
  const original = normalizeTree({ content: '主题', children: [{ content: '重复', children: [{ content: '子节点' }] }, { content: '重复' }] })
  const imported = parseMarkdown(markdown(original))
  const shape = node => ({ content: node.content, children: node.children.map(shape) })
  assert.deepEqual(shape(imported), shape(original))
  assert.notEqual(imported.children[0].id, imported.children[1].id)
})

test('Markdown imports headings, lists, text and multiple roots', () => {
  const root = parseMarkdown('\uFEFF# 计划\r\n介绍\r\n- 阶段一\r\n  1. 第一步\r\n## 复盘\r\n- 结果\r\n')
  assert.equal(root.content, '计划')
  assert.deepEqual(root.children.map(node => node.content), ['介绍', '阶段一', '复盘'])
  assert.equal(root.children[1].children[0].content, '第一步')
  assert.equal(root.children[2].children[0].content, '结果')
  const multi = parseMarkdown('- 甲\n- 乙\n', '多主题')
  assert.equal(multi.content, '多主题')
  assert.deepEqual(multi.children.map(node => node.content), ['甲', '乙'])
})

test('Markdown rejects invalid or oversized input without silently dropping it', () => {
  assert.throws(() => parseMarkdown('  \n'))
  assert.throws(() => parseMarkdown('# 标题\n```js\n代码'))
  assert.throws(() => parseMarkdown('- ' + 'x'.repeat(161)))
  assert.throws(() => parseMarkdown(Array.from({ length: 501 }, (_, i) => `- 第${i}项`).join('\n')))
})

test('Markdown code fences keep heading and list markers as code content', () => {
  const root = parseMarkdown('# 示例\n```js\n- 列表标记\n# 标题标记\n```\n')
  assert.equal(root.children[0].content, '代码块：js')
  assert.deepEqual(root.children[0].children.map(node => node.content), ['- 列表标记', '# 标题标记'])
})

test('copies have an independent tree and a new title', () => {
  const first = newProject('未命名项目')
  first.root.children.push(normalizeTree({ content: '子节点' }))
  const second = duplicateMap(first)
  assert.notEqual(second.id, first.id)
  assert.notEqual(second.root.id, first.root.id)
  assert.notEqual(second.root.children[0].id, first.root.children[0].id)
  assert.equal(second.title, '未命名项目（副本）')
})

test('each template starts an isolated project with the chosen central topic', () => {
  for (const { id } of projectTemplates) {
    const project = newProject('本周计划', id)
    assert.equal(project.title, '本周计划')
    assert.equal(project.root.content, project.title)
    assert.equal(countNodes(project.root), id === 'blank' ? 1 : 13)
    assert.deepEqual(restoreMap(project, true), project)
    assert.notEqual(newProject(project.title, id).root.id, project.root.id)
  }
})

test('suggested project names are portable, bounded and unique regardless of case', () => {
  assert.equal(folderName('A/B:笔记.'), 'A_B_笔记')
  assert.equal(folderName('..'), '未命名项目')
  assert.equal(folderName('CON.txt'), '_CON.txt')
  const projects = [newProject('Test'), newProject('test (2)')]
  assert.equal(availableName('test', projects), 'test (3)')
  assert.equal(availableName('test', projects, '', { [projects[1].id]: 'test (3)' }), 'test (4)')
  assert.equal(availableName('Test', projects, projects[0].id), 'Test')
  const title = '字'.repeat(80)
  assert.equal(availableName(title, [newProject(title)]), '字'.repeat(76) + ' (2)')
})
