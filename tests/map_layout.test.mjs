import assert from 'node:assert/strict'
import test from 'node:test'
import { makeNode } from '../frontend/utils/mindmap.ts'
import { layoutMap, PLAYER_SIZE } from '../frontend/utils/mapLayout.ts'
import { DEFAULT_IMAGE } from '../frontend/utils/media.ts'

function checkBounds({ nodes, links, width, height }) {
  assert.equal(links.length, nodes.length - 1)
  assert.deepEqual(new Set(links.map(edge => edge.id)), new Set(nodes.slice(1).map(item => item.node.id)))
  for (const [i, a] of nodes.entries()) {
    assert.ok(a.x >= 40 && a.y >= 40 && a.x + a.width <= width - 40 && a.y + a.height <= height - 40)
    for (const b of nodes.slice(i + 1)) {
      assert.ok(a.x + a.width <= b.x || b.x + b.width <= a.x || a.y + a.height <= b.y || b.y + b.height <= a.y,
        `Topic overlap: ${a.node.content} and ${b.node.content}`)
    }
  }
}

test('the central topic and both balanced groups share an axis, with stable branch indices and preorder', () => {
  const first = makeNode('甲', [makeNode('子')])
  const root = makeNode('根', [first, makeNode('乙'), makeNode('丙'), makeNode('丁')])
  const before = structuredClone(root)
  const map = layoutMap(root)
  checkBounds(map)
  const [center, right, leaf, left, right2, left2] = map.nodes
  assert.deepEqual(map.nodes.map(n => n.node.content), ['根', '甲', '子', '乙', '丙', '丁'])
  assert.deepEqual(map.nodes.slice(1).map(n => n.branch), [0, 0, 1, 2, 3])
  assert.ok(leaf.x > right.x && right.x > center.x && left.x < center.x)
  assert.equal(right.y, left.y)
  assert.equal(right2.y, left2.y)
  assert.equal(right.y + right2.y + right.height, 2 * center.y + center.height)
  assert.deepEqual(root, before)
  assert.deepEqual(layoutMap(root), map)
})

test('all directions place descendants outside their parent and link facing edges', () => {
  const root = makeNode('中心', [makeNode('想法', [makeNode('子想法')]), makeNode('任务')])
  for (const mode of ['mindmap', 'right', 'left', 'tree']) {
    const map = layoutMap(root, mode)
    checkBounds(map)
    const [center, branch] = map.nodes
    assert.deepEqual(map.nodes.slice(1).map(item => item.direction), mode === 'mindmap'
      ? ['right', 'right', 'left'] : Array(3).fill(mode === 'tree' ? 'down' : mode))
    const { path, ribbon } = map.links.find(edge => edge.id === branch.node.id)
    const values = path.match(/[\d.]+/g).map(Number)
    const [x, y] = values
    if (mode === 'tree') {
      assert.equal(ribbon, false)
      assert.match(path, / V .* Q .* H .* Q .* V /)
      assert.ok(y < branch.y)
      assert.deepEqual([x, y], [center.x + center.width / 2, center.y + center.height])
      assert.equal(values.at(-3), branch.x + branch.width / 2)
      assert.equal(values.at(-1), branch.y)
    } else {
      assert.equal(ribbon, true)
      assert.ok(path.endsWith(' Z'))
      const [, , , , , , toX, top, bottom] = values
      assert.ok(mode === 'left' ? x > toX : x < toX)
      assert.deepEqual([x, (y + values.at(-1)) / 2], [center.x + (mode === 'left' ? 0 : center.width), center.y + center.height / 2])
      assert.deepEqual([toX, (top + bottom) / 2], [branch.x + (mode === 'left' ? branch.width : 0), branch.y + branch.height / 2])
      assert.ok(values.at(-1) - y > bottom - top && bottom > top)
    }
  }
})

test('a collapsed node excludes all hidden descendants, including from fit measurements', () => {
  const hidden = makeNode('hidden', [makeNode('x'.repeat(160))])
  const root = makeNode('root', [{ ...hidden, collapsed: true }])
  const map = layoutMap(root)
  assert.equal(map.nodes.length, 2)
  assert.equal(map.links.length, 1)
  assert.ok(map.width < layoutMap({ ...root, children: [hidden] }).width)
  const solo = layoutMap({ ...root, collapsed: true })
  checkBounds(solo)
  assert.equal(solo.width, solo.nodes[0].width + 80)
  assert.equal(solo.height, solo.nodes[0].height + 80)
})

test('planning columns stack tasks and subtasks in preorder below a centered horizontal rail', () => {
  const root = makeNode('项目', [
    makeNode('目标', [makeNode('交付内容')]),
    makeNode('待办', [makeNode('整理材料', [makeNode('核对来源')]), makeNode('一二三四五六七八九十')]),
    makeNode('进行中', [makeNode('初稿')]), makeNode('已完成'),
  ])
  const map = layoutMap(root, 'tree', { columns: true })
  checkBounds(map)
  const [center, goal, , todo, task, detail, next, active, draft, done] = map.nodes
  assert.equal(center.x + center.width / 2, map.width / 2)
  assert.ok([goal, todo, active, done].every(box => box.y === goal.y && box.direction === 'down'))
  assert.ok(goal.x < todo.x && todo.x < active.x && active.x < done.x)
  assert.equal(task.y, draft.y)
  assert.ok(task.y + task.height < detail.y && detail.y + detail.height < next.y)
  assert.ok(task.x > todo.x && detail.x > task.x && task.x === next.x)
  assert.equal(task.width, next.width)
  assert.equal(task.x + task.width, detail.x + detail.width)
  assert.ok(next.height > task.height, 'task measurement must include the checkbox inset')
  assert.ok(map.nodes.filter(box => box.depth >= 2).every(box => box.direction === 'right' && !box.underlined))
  const path = box => map.links.find(link => link.id === box.node.id).path
  assert.match(path(todo), / V .* Q .* H .* Q .* V /)
  for (const [parent, child] of [[todo, task], [task, detail], [todo, next]]) {
    const edge = path(child)
    assert.match(edge, /^M .* V .* Q .* H /)
    const [x, y, , , , , endY, endX] = edge.match(/[\d.]+/g).map(Number)
    assert.ok(x > parent.x && x < child.x)
    assert.equal(y, parent.y + parent.height)
    assert.equal(endX, child.x)
    assert.equal(endY, child.y + child.height / 2)
  }
  const org = layoutMap(root, 'tree')
  assert.equal(org.nodes[4].y, org.nodes[6].y)
  assert.deepEqual(layoutMap(root, 'tree', { columns: false }), org)
  for (const mode of ['mindmap', 'right', 'left']) {
    assert.deepEqual(layoutMap(root, mode, { columns: true }), layoutMap(root, mode))
  }
})

test('planning columns make room for resized media, editors and folded tasks without moving data', () => {
  const image = { path: 'photo.png', type: 'image/png' }
  const media = { ...makeNode('资料'), media: [image, { path: 'a.mp4', type: 'video/mp4' }] }
  const note = makeNode('说明')
  const first = makeNode('任务一', [media, note])
  const root = makeNode('项目', [makeNode('待办', [first, makeNode('任务二')]), makeNode('进行中')])
  const source = structuredClone(root)
  const options = {
    columns: true, preview: { id: media.id, size: { displayWidth: 480, displayHeight: 360 } },
    editor: { id: note.id, height: 175 },
  }
  const map = layoutMap(root, 'tree', options)
  checkBounds(map)
  const [, column, task, photo, editor, next, adjacent] = map.nodes
  assert.ok(photo.width >= 496 && photo.mediaHeight >= 360 + PLAYER_SIZE.video.height)
  assert.ok(editor.width >= 180 && editor.height >= 175)
  assert.ok(editor.y > photo.y + photo.height && next.y > editor.y + editor.height)
  assert.equal(task.width, next.width)
  assert.ok(adjacent.x > column.x + column.width + 26)
  assert.equal(map.nodes[0].x + map.nodes[0].width / 2, map.width / 2)
  assert.deepEqual(root, source)
  first.collapsed = true
  const folded = layoutMap(root, 'tree', options)
  checkBounds(folded)
  assert.equal(folded.nodes.length, map.nodes.length - 2)
  assert.ok(folded.width < map.width && folded.height < map.height)
})

test('all four layouts reserve space for a thumbnail and one player per media kind', () => {
  const image = { path: 'image.png', name: '图.png', type: 'image/png', size: 1 }
  const audio = { path: 'audio.mp3', name: '声音.mp3', type: 'audio/mpeg', size: 1 }
  const video = { path: 'video.mp4', name: '视频.mp4', type: 'video/mp4', size: 1 }
  const root = makeNode('根', [
    { ...makeNode('录音与视频'), media: [audio, video] },
    { ...makeNode('一\n二\n三'), media: [video, image, audio] },
    { ...makeNode('图片'), media: [image] },
    makeNode('文字'),
    { ...makeNode('音频'), media: [audio] },
    { ...makeNode('视频'), media: [video] },
    { ...makeNode('多段'), media: [audio, { ...audio, path: 'b.mp3' }, video, { ...video, path: 'b.mp4' }] },
  ])
  const audioHeight = PLAYER_SIZE.audio.height + 5, videoHeight = PLAYER_SIZE.video.height + 5
  for (const mode of ['mindmap', 'right', 'left', 'tree']) {
    const map = layoutMap(root, mode)
    checkBounds(map)
    const [, tracks, mixed, photo, text, sound, movie, playlist] = map.nodes
    assert.equal(tracks.imageIndex, -1)
    assert.equal(tracks.imageSize, undefined)
    assert.equal(mixed.imageIndex, 1)
    assert.deepEqual(mixed.imageSize, DEFAULT_IMAGE)
    assert.equal(text.mediaHeight, 0)
    assert.equal(sound.mediaHeight, 32 + audioHeight)
    assert.equal(movie.mediaHeight, 32 + videoHeight)
    assert.equal(tracks.mediaHeight, 32 + audioHeight + videoHeight)
    assert.equal(sound.width, PLAYER_SIZE.audio.width + 16)
    assert.equal(movie.width, PLAYER_SIZE.video.width + 16)
    assert.equal(tracks.width, movie.width)
    assert.deepEqual([playlist.height, playlist.width], [tracks.height, tracks.width])
    assert.equal(photo.height, text.height + photo.mediaHeight)
    assert.equal(mixed.mediaHeight, photo.mediaHeight + audioHeight + videoHeight)
    assert.equal(mixed.width, movie.width)
    assert.ok(mixed.height > photo.height && photo.width > text.width)
  }
})

test('changing a cover and previewing a resize reflow only the intended image without editing source data', () => {
  const audio = { path: 'voice.mp3', type: 'audio/mpeg' }
  const portrait = { path: 'portrait.png', type: 'image/png', displayWidth: 96, displayHeight: 120 }
  const wide = { path: 'wide.jpg', type: 'image/jpeg', displayWidth: 240, displayHeight: 180 }
  const branch = { ...makeNode('相册', [makeNode('子主题')]), media: [audio, portrait, wide] }
  const sibling = { ...makeNode('同一文件'), media: [wide] }
  const root = makeNode('中心', [branch, sibling, makeNode('第三分支')])
  const original = structuredClone(root)
  const covers = new Map([[branch.id, wide.path]])
  const preview = { id: branch.id, size: { displayWidth: 480, displayHeight: 360 } }
  for (const mode of ['mindmap', 'right', 'left', 'tree']) {
    const before = layoutMap(root, mode, { covers })
    const after = layoutMap(root, mode, { covers, preview })
    checkBounds(before)
    checkBounds(after)
    const [, album, , other] = after.nodes
    assert.equal(album.imageIndex, 2)
    assert.deepEqual(album.imageSize, preview.size)
    assert.ok(album.width > preview.size.displayWidth && album.mediaHeight > preview.size.displayHeight)
    assert.equal(album.height - before.nodes[1].height, 180)
    assert.deepEqual(other.imageSize, { displayWidth: 240, displayHeight: 180 })
    assert.deepEqual(layoutMap(root, mode, { covers }), before)
  }
  for (const missing of ['missing.png', audio.path]) {
    const album = layoutMap(root, 'mindmap', { covers: new Map([[branch.id, missing]]) }).nodes[1]
    assert.equal(album.imageIndex, 1)
    assert.deepEqual(album.imageSize, { displayWidth: 96, displayHeight: 120 })
  }
  assert.deepEqual(root, original)
})

test('mixed-width, multiline and unbalanced branches have bounded boxes and disjoint subtrees', () => {
  const deep = Array.from({ length: 10 }).reduce(node => makeNode('主线', [node]), makeNode('终点'))
  const root = makeNode('标题'.repeat(80), [
    makeNode('Word'.repeat(40), [makeNode('内容'.repeat(80)), makeNode('短')]),
    makeNode('第一行\n第二行\n第三行', [deep]),
    makeNode('短', Array.from({ length: 15 }, (_, i) => makeNode('分支'.repeat(i + 1)))),
    makeNode('英文字母混合 mixed text'),
    makeNode('另一组', [makeNode('a'), makeNode('b')]),
  ])
  for (const mode of ['mindmap', 'right', 'left', 'tree']) {
    const map = layoutMap(root, mode)
    checkBounds(map)
    assert.deepEqual(map.nodes.slice(0, 3).map(item => item.width), [300, 244, 216])
    assert.deepEqual(map.nodes.slice(0, 3).map(item => item.height), [120, 96, 80])
    assert.equal(map.nodes[3].height, 36)
    assert.equal(map.nodes[4].height, 96)
    if (mode === 'tree') {
      const positions = map.nodes.filter(item => item.depth === 2).map(item => item.y)
      assert.equal(new Set(positions).size, 1)
    }
  }
})

test('reading excerpts have room for longer text and keep attached reflections separate', () => {
  const quote = { ...makeNode('原文'.repeat(60), [makeNode('我的想法')]), role: 'quote' }
  const root = makeNode('书名', [makeNode('第一章', [makeNode('观点'), quote, makeNode('问题')])])
  const graph = layoutMap(root, 'right', { reading: true })
  checkBounds(graph)
  const [, , point, excerpt, thought] = graph.nodes
  assert.ok(point.underlined && thought.underlined)
  assert.ok(!excerpt.underlined && excerpt.height > 160)
  assert.ok(layoutMap(root, 'right').nodes[3].underlined)
})

test('a growing inline editor reflows its neighbors without altering the saved layout', () => {
  const topic = makeNode('短')
  const root = makeNode('中心', [makeNode('一级', [makeNode('上'), topic, makeNode('下')]), makeNode('另一个分支')])
  for (const mode of ['mindmap', 'right', 'left', 'tree']) {
    const original = layoutMap(root, mode)
    const editing = layoutMap(root, mode, { editor: { id: topic.id, height: 190 } })
    checkBounds(editing)
    const box = editing.nodes.find(item => item.node.id === topic.id)
    assert.ok(box.width >= 180 && box.height >= 190 && !box.underlined)
    assert.deepEqual(layoutMap(root, mode), original)
  }
})

test('text lines join the next level on the baseline and media remain boxed in every style', () => {
  const label = makeNode('标注', [makeNode('说明')])
  const image = { ...makeNode('相片'), media: [{ path: 'photo.png', type: 'image/png' }] }
  const root = makeNode('中心', [makeNode('分支', [label, image, makeNode('一\n二\n三')])])
  for (const mode of ['right', 'left', 'tree']) {
    for (const underline of [true, false]) {
      const graph = layoutMap(root, mode, { underline })
      checkBounds(graph)
      const [, , text, detail, photo] = graph.nodes
      assert.equal(photo.underlined, false)
      assert.equal(text.underlined, underline && mode !== 'tree')
      const path = graph.links.find(edge => edge.id === detail.node.id).path
      if (text.underlined) {
        const end = box => mode === 'left' ? box.x : box.x + box.width
        assert.ok(path.startsWith(`M ${end(text)} ${text.y + text.height} `))
        assert.ok(path.endsWith(` ${detail.y + detail.height} H ${end(detail)}`))
        assert.equal(text.y + text.height, detail.y + detail.height)
      } else if (mode === 'tree') {
        assert.ok(path.endsWith(` V ${detail.y}`))
      } else assert.ok(path.endsWith(` ${detail.y + detail.height / 2}`))
    }
  }
})
