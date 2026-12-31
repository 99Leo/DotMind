import test from 'node:test'
import assert from 'node:assert/strict'
import { addChapter, addReadingNote, newTask, placeIn, planState } from '../frontend/utils/templateActions.ts'
import { insertNode, moveBranch, removeBranch, replaceNode } from '../frontend/utils/treeEdit.ts'
import { importProject, portableJson } from '../frontend/utils/projectFiles.ts'
import { makeNode, findNode, findNodePath, markdown, normalizeTree, offlineSuggestions, fromSuggestions, countNodes, parseMarkdown, newProject, projectTemplates, folderName, availableName, duplicateMap, restoreMap } from '../frontend/utils/mindmap.ts'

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
    assert.equal(project.template, id === 'blank' ? undefined : id)
    assert.equal(countNodes(project.root), { blank: 1, ideas: 9, plan: 10, notes: 9 }[id])
    assert.deepEqual(restoreMap(project, true), project)
    assert.notEqual(newProject(project.title, id).root.id, project.root.id)
  }
})

test('an idea keeps its details when shortlisted, even after renaming a section or deleting the destination', () => {
  const map = newProject('路线', 'ideas', { question: '怎样减少绕路？', items: ['轻装出发', '从北门进'] })
  assert.equal(map.root.content, '怎样减少绕路？')
  assert.equal(map.title, '路线')
  const pool = map.root.children.find(item => item.role === 'pool')
  const list = map.root.children.find(item => item.role === 'shortlist')
  const idea = pool.children[1]
  const detail = makeNode('提前买票')
  const expanded = insertNode(map.root, idea.id, detail, 'child')
  const renamed = replaceNode(expanded, { ...list, content: '最终决定', collapsed: true })
  const selected = placeIn(renamed, 'shortlist', idea.id)
  assert.equal(findNode(selected.root, list.id).collapsed, false)
  assert.equal(findNode(selected.root, list.id).children[0].children[0], detail)
  assert.equal(pool.children.length, 2)
  const back = placeIn(removeBranch(selected.root, pool.id), 'pool', idea.id)
  assert.equal(back.root.children.find(item => item.role === 'pool').children[0].id, idea.id)
  assert.equal(countNodes(back.root), countNodes(renamed) - 1)
})

test('project progress follows direct tasks, including drag, completion and reopening without counting metadata', () => {
  const map = newProject('书展', 'plan', { goal: '邀请三家书店', items: ['准备邀请函'] })
  assert.equal(map.root.children[0].children[0].content, '邀请三家书店')
  const task = newTask('联系书店', '阿禾', '2027-04-05')
  const todo = placeIn(map.root, 'todo', task)
  const doing = moveBranch(todo.root, task.id, todo.root.children.find(item => item.role === 'doing').id)
  assert.equal(planState(doing).tasks.get(task.id), 'doing')
  const done = placeIn(doing, 'done', task.id)
  const state = planState(done.root)
  assert.equal(state.tasks.size, 2)
  assert.equal(state.completed, 1)
  assert.equal(state.percent, 50)
  assert.deepEqual(findNode(done.root, task.id).children.map(n => n.content), ['负责人 · 阿禾', '截止 · 2027-04-05'])
  assert.equal(planState(placeIn(done.root, 'todo', task.id).root).percent, 0)
  assert.equal(planState(doing).completed, 0)
  assert.equal(planState(makeNode('空')).percent, 0)
})

test('reading notes attach to their chapter, preserve references on import and do not share IDs on copy', async () => {
  const map = newProject('游记', 'notes', { author: '林川', chapter: '山路' })
  assert.equal(map.root.children[0].children[0].content, '作者 · 林川')
  const second = addChapter(map.root, '海岸')
  assert.deepEqual(second.root.children.map(item => item.content), ['阅读前', '山路', '海岸', '读后回顾'])
  const entry = addReadingNote(second.root, second.id, '声音也是线索', '这里能听见潮声', '38')
  const complete = { ...map, root: addReadingNote(entry.root, entry.id, '下次带一支录音笔').root }
  const restored = restoreMap(JSON.parse(JSON.stringify(complete)), true)
  assert.deepEqual(restored, { ...complete, root: normalizeTree(complete.root, true) })
  assert.equal(findNode(restored.root, entry.id).role, 'quote')
  const file = await portableJson(complete, [complete.root])
  for (const copy of [duplicateMap(complete), await importProject(file)]) {
    assert.equal(copy.template, 'notes')
    const chapter = copy.root.children[2]
    assert.equal(chapter.role, 'chapter')
    assert.notEqual(chapter.id, second.id)
    assert.equal(chapter.children[0].role, 'quote')
    assert.match(chapter.children[0].content, /P\.38.*潮声/)
    assert.deepEqual(chapter.children[0].children.map(item => item.role), ['reflection', 'reflection'])
  }
  assert.throws(() => addReadingNote(second.root, 'missing', '记录'), /未找到/)
})

test('plain documents never infer a workflow from labels or layout, and actions obey the node limit', () => {
  const project = newProject('项目规划')
  assert.equal(project.template, undefined)
  const doc = restoreMap({ ...project, layout: 'tree', template: '__proto__', root: { ...project.root, role: 'bad' } })
  assert.equal(doc.template, undefined)
  assert.equal(doc.root.role, undefined)
  const full = makeNode('满', Array.from({ length: 498 }, () => makeNode('想法')))
  assert.throws(() => placeIn(full, 'pool', makeNode('新想法')), /500/)
  assert.equal(countNodes(full), 499)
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
