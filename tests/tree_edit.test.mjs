import assert from 'node:assert/strict'
import test from 'node:test'
import { countNodes, findNode, findNodePath, makeNode } from '../frontend/utils/mindmap.ts'
import { expandAncestors, insertNode, moveBranch, removeBranch, reorderBranch, replaceNode, setCollapsed } from '../frontend/utils/treeEdit.ts'

test('revealing a hidden topic unfolds just its ancestors and preserves undo history', () => {
  const target = { ...makeNode('target', [makeNode('leaf')]), collapsed: true }
  const sibling = { ...makeNode('other', [makeNode('leaf')]), collapsed: true }
  const parent = { ...makeNode('parent', [target]), collapsed: true }
  const root = { ...makeNode('root', [parent, sibling]), collapsed: true }
  const shown = expandAncestors(root, findNodePath(root, target.id))
  assert.equal(shown.collapsed, false)
  assert.equal(shown.children[0].collapsed, false)
  assert.equal(shown.children[0].children[0], target)
  assert.equal(shown.children[1], sibling)
  assert.equal(expandAncestors(shown, findNodePath(shown, target.id)), shown)
  assert.equal(root.collapsed && parent.collapsed && target.collapsed && sibling.collapsed, true)
})

test('editing a leaf preserves previous versions and shares untouched branches', () => {
  const leaf = makeNode('original')
  const branch = makeNode('branch', [makeNode('sibling'), leaf])
  const root = makeNode('root', [branch, makeNode('other branch')])
  const edited = replaceNode(root, { ...leaf, content: 'edited' })
  assert.equal(root.children[0].children[1].content, 'original')
  assert.equal(edited.children[0].children[1].content, 'edited')
  assert.equal(edited.children[0].children[0], branch.children[0])
  assert.equal(edited.children[1], root.children[1])
  assert.equal(replaceNode(edited, makeNode('missing')), edited)
})

test('structural edits and folding leave older root and child lists intact', () => {
  const child = makeNode('child')
  const root = makeNode('root', [child])
  const added = replaceNode(root, { ...child, children: [makeNode('new')] })
  const folded = replaceNode(added, { ...added, collapsed: true })
  const removed = replaceNode(folded, { ...folded, children: [] })
  assert.equal(root.children[0].children.length, 0)
  assert.equal(added.children[0].children.length, 1)
  assert.equal(added.collapsed, undefined)
  assert.equal(folded.children, added.children)
  assert.equal(removed.children.length, 0)
})

function fixture() {
  const topic = makeNode('topic', [makeNode('one'), makeNode('two')])
  const parent = makeNode('parent', [makeNode('before'), topic, makeNode('after')])
  const destination = { ...makeNode('destination', [makeNode('existing')]), collapsed: true }
  const untouched = makeNode('untouched')
  const root = makeNode('root', [parent, destination, untouched])
  return { root, parent, topic, destination, untouched }
}

test('insertions append and unfold, insert immediately after a sibling, or wrap a whole branch', () => {
  const { root, parent, topic, destination } = fixture()
  const node = makeNode('new')
  const child = insertNode(root, destination.id, node, 'child')
  assert.equal(child.children[1].collapsed, false)
  assert.deepEqual(child.children[1].children, [...destination.children, node])
  assert.equal(child.children[0], parent)
  assert.equal(destination.collapsed, true)
  const sibling = insertNode(root, topic.id, node, 'sibling')
  assert.deepEqual(sibling.children[0].children, [parent.children[0], topic, node, parent.children[2]])
  const wrapped = insertNode(root, topic.id, node, 'parent')
  assert.equal(wrapped.children[0].children[1].id, node.id)
  assert.equal(wrapped.children[0].children[1].children[0], topic)
  assert.equal(node.children.length, 0)
  assert.equal(parent.children[1], topic)
})

test('a moved subtree keeps its IDs, opens its new parent, and can be promoted to root level', () => {
  const { root, parent, topic, destination, untouched } = fixture()
  const moved = moveBranch(root, topic.id, destination.id)
  assert.deepEqual(moved.children[0].children, [parent.children[0], parent.children[2]])
  assert.equal(moved.children[1].children[0], destination.children[0])
  assert.equal(moved.children[1].children[1], topic)
  assert.equal(moved.children[1].collapsed, false)
  assert.equal(moved.children[2], untouched)
  assert.equal(countNodes(moved), countNodes(root))
  const promoted = moveBranch(moved, topic.id, root.id)
  assert.equal(promoted.children.at(-1), topic)
  assert.equal(parent.children[1], topic)
  assert.equal(destination.children.length, 1)
})

test('cycles, missing nodes, duplicate IDs and attempts to displace the root leave history unchanged', () => {
  const { root, parent, topic } = fixture()
  for (const target of [parent, topic, ...topic.children, root]) {
    assert.equal(moveBranch(root, parent.id, target.id), root)
  }
  assert.equal(moveBranch(root, topic.id, 'missing'), root)
  assert.equal(moveBranch(root, 'missing', topic.id), root)
  assert.equal(moveBranch(root, root.id, parent.id), root)
  assert.equal(removeBranch(root, root.id), root)
  assert.equal(removeBranch(root, 'missing', true), root)
  assert.equal(reorderBranch(root, root.id, 1), root)
  assert.equal(insertNode(root, 'missing', makeNode('new'), 'child'), root)
  assert.equal(insertNode(root, root.id, topic, 'child'), root)
  for (const mode of ['sibling', 'parent']) {
    assert.equal(insertNode(root, root.id, makeNode('new'), mode), root)
  }
})

test('reordering swaps adjacent siblings only and stops at the boundary', () => {
  const { root, parent, topic, destination } = fixture()
  const up = reorderBranch(root, topic.id, -1)
  assert.equal(up.children[0].children[0], topic)
  assert.equal(up.children[1], destination)
  assert.equal(reorderBranch(up, topic.id, -1), up)
  const down = reorderBranch(root, topic.id, 1)
  assert.equal(down.children[0].children.at(-1), topic)
  assert.equal(reorderBranch(down, topic.id, 1), down)
  assert.equal(parent.children[1], topic)
})

test('deleting a single topic promotes its children in place, while deleting a branch removes them', () => {
  const { root, parent, topic, destination } = fixture()
  const promoted = removeBranch(root, topic.id, true)
  assert.deepEqual(promoted.children[0].children, [parent.children[0], ...topic.children, parent.children[2]])
  assert.equal(promoted.children[0].children[1], topic.children[0])
  const removed = removeBranch(root, topic.id)
  assert.equal(countNodes(removed), countNodes(root) - countNodes(topic))
  assert.equal(removed.children[1], destination)
  assert.equal(parent.children[1], topic)
})

test('bulk folding shows level one, opens the root and preserves untouched branches', () => {
  const { root, parent, topic, destination, untouched } = fixture()
  const withHiddenTopic = replaceNode(root, { ...topic, collapsed: true })
  const folded = setCollapsed({ ...withHiddenTopic, collapsed: true }, true)
  assert.equal(folded.collapsed, false)
  assert.equal(folded.children[0].collapsed, true)
  assert.equal(folded.children[1], destination)
  assert.equal(folded.children[2], untouched)
  assert.equal(setCollapsed(folded, true), folded)
  const expanded = setCollapsed(folded, false)
  assert.equal(findNode(expanded, topic.id).collapsed, false)
  assert.equal(findNode(expanded, parent.id).collapsed, false)
  assert.equal(findNode(expanded, destination.id).collapsed, false)
  assert.equal(setCollapsed(expanded, false), expanded)
})

test('insertions and moves respect the depth of folded descendants and the exact size limit', () => {
  const leaf = makeNode('depth 12')
  let branch = leaf
  for (let depth = 11; depth > 0; depth--) branch = makeNode('depth ' + depth, [branch])
  const source = { ...makeNode('source', [makeNode('child')]), collapsed: true }
  const root = makeNode('root', [branch, source])
  assert.throws(() => insertNode(root, leaf.id, makeNode('too deep'), 'child'), /12/)
  assert.throws(() => insertNode(root, branch.id, makeNode('wrapper'), 'parent'), /12/)
  assert.throws(() => moveBranch(root, source.id, findNodeByDepth(root, 11).id), /12/)
  assert.equal(findNode(moveBranch(root, source.id, findNodeByDepth(root, 10).id), source.id), source)
  const wide = makeNode('wide', Array.from({ length: 498 }, () => makeNode('item')))
  const full = insertNode(wide, wide.id, makeNode('last'), 'child')
  assert.equal(countNodes(full), 500)
  assert.throws(() => insertNode(full, full.id, makeNode('extra'), 'child'), /500/)
  assert.equal(countNodes(moveBranch(full, full.children[0].id, full.children[1].id)), 500)
  assert.equal(countNodes(wide), 499)
})

function findNodeByDepth(node, depth) {
  return depth ? findNodeByDepth(node.children[0], depth - 1) : node
}
