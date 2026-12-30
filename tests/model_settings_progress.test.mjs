import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import test, { after } from 'node:test'
import { defaultModelConfig } from '../frontend/utils/modelConfig.ts'
import { defaultDownloadProxy } from '../frontend/utils/downloadProxy.ts'
import { makeNode, newProject } from '../frontend/utils/mindmap.ts'

import { layoutMap } from '../frontend/utils/mapLayout.ts'

const frontend = new URL('../frontend/', import.meta.url)
const frontendRequire = createRequire(new URL('package.json', frontend))
const { createServer } = frontendRequire('vite')
const { createSSRApp } = frontendRequire('vue')
const { renderToString } = frontendRequire('vue/server-renderer')
const server = await createServer({
  root: fileURLToPath(frontend),
  server: { middlewareMode: true, hmr: false, watch: null },
  optimizeDeps: { noDiscovery: true },
})
after(() => server.close())

async function render(component, props) {
  const { default: view } = await server.ssrLoadModule('/components/' + component + '.vue')
  return renderToString(createSSRApp(view, props))
}

test('the library shows real project previews in modification order and has an empty state', async () => {
  const props = { folders: {}, contextId: '' }
  const empty = await render('ProjectLibrary', { ...props, projects: [] })
  assert.match(empty, /还没有项目/)
  assert.match(empty, /新建项目/)
  assert.doesNotMatch(empty, /打开项目 |思维导图编辑区/)
  const first = { ...newProject('初稿'), updatedAt: 1 }
  const second = newProject('第二版', 'plan')
  const html = await render('ProjectLibrary', { ...props, projects: [first, second] })
  assert.ok(html.includes('打开项目 初稿') && html.includes('打开项目 第二版'))
  assert.ok(html.indexOf('打开项目 第二版') < html.indexOf('打开项目 初稿'))
  assert.match(html, /项目目标/)
  assert.match(html, /13 个节点/)
  assert.doesNotMatch(html, /思维导图编辑区/)
})

test('the save dialog shows the recorded folder and avoids duplicate creation paths', async () => {
  const project = newProject('学习')
  const props = { project, projects: [project], folders: { [project.id]: '学习 (3)' } }
  const save = await render('ProjectDialog', { ...props, action: 'save' })
  assert.ok(save.includes('draft/学习 (3)/project.json'))
  const create = await render('ProjectDialog', { ...props, action: 'create', project: newProject('学习') })
  assert.ok(create.includes('draft/学习 (2)/project.json'))
  assert.match(create, /创建并打开/)
})

test('canvas links follow centered nodes and disappear with collapsed branches', async () => {
  const root = makeNode('中心', [makeNode('左'), makeNode('右')])
  const html = await render('MindCanvas', { root, selectedId: root.id })
  for (const { path } of layoutMap(root).links) assert.ok(html.includes(path))
  assert.match(html, /添加子主题/)
  const collapsed = await render('MindCanvas', { root: { ...root, collapsed: true }, selectedId: root.id })
  assert.doesNotMatch(collapsed, /class="connections"[^>]*><path/)
  assert.match(collapsed, /展开 中心 的子主题/)
})

test('the shared topic editor renders a compact toolbar and inline editing across both views', async () => {
  const project = newProject('结构选择', 'ideas')
  for (const outline of [true, false]) {
    const props = { project, selectedId: project.root.id, clipboard: null, showHints: true, outline, blocked: false }
    const editor = await render('MapEditor', props)
    assert.match(editor, /同级主题/)
    assert.match(editor, /aria-label="多媒体"/)
    assert.match(editor, /查找主题/)
    assert.match(editor, /13 个主题/)
    const html = await render('MindCanvas', { ...props, root: project.root, editingId: project.root.id })
    assert.match(html, /<textarea[^>]+aria-label="主题内容"/)
    assert.equal(html.includes('class="connections"'), !outline)
  }
})

test('attached media are visible in the map, outline and file viewer without reading files during render', async () => {
  const items = [
    { type: 'audio/mpeg', name: '访谈.mp3' },
    { type: 'image/png', name: '笔记.png' },
    { type: 'video/mp4', name: '片段.mp4' },
  ].map((item, i) => ({ ...item, path: 'media/' + String(i).repeat(64) + '.' + item.name.split('.')[1], size: 1024 }))
  const root = { ...makeNode('访谈记录'), media: items }
  for (const outline of [true, false]) {
    const html = await render('MindCanvas', { root, outline, selectedId: root.id })
    assert.match(html, /查看「访谈记录」的多媒体（3）/)
    assert.match(html, /class="preview compact"/)
    assert.match(html, /aria-label="查看图片 笔记.png"/)
    for (const kind of ['音频', '视频']) {
      assert.ok(html.includes('aria-label="播放' + kind + '"'))
      assert.ok(html.includes('aria-label="' + kind + '播放进度"'))
    }
    assert.equal((html.match(/type="range"/g) || []).length, 2)
    assert.equal((html.match(/aria-label="全屏播放"/g) || []).length, 1)
    assert.doesNotMatch(html, /上一段音频|上一段视频|autoplay|blob:/)
    assert.equal(html.includes('aria-label="调整图片大小"'), !outline)
    assert.doesNotMatch(html, /上一张节点图片|下一张节点图片/)
    const editing = await render('MindCanvas', { root, outline, selectedId: root.id, editingId: root.id })
    assert.doesNotMatch(editing, /class="badge|class="node-player/)
  }
  const dialog = await render('MediaDialog', { title: root.content, items, start: 1 })
  assert.match(dialog, /3 \/ 8/)
  for (const item of items) assert.ok(dialog.includes('移除 ' + item.name))
  assert.match(dialog, /选择多媒体文件/)
})

test('media badges show the chosen image, its resize preview and image-only navigation', async () => {
  const items = [
    { type: 'audio/mpeg', name: '音频.mp3' },
    { type: 'image/png', name: '第一张.png' },
    { type: 'video/mp4', name: '视频.mp4' },
    { type: 'image/jpeg', name: '第二张.jpg' },
  ]
  const props = { items, title: '相册', selected: true, resizing: true, imageIndex: 3,
    imageSize: { displayWidth: 300, displayHeight: 150 } }
  const gallery = await render('MediaBadge', props)
  assert.match(gallery, /查看图片 第二张.jpg/)
  assert.match(gallery, /双击查看大图/)
  assert.match(gallery, /width:300px;height:150px/)
  assert.match(gallery, /300 × 150/)
  assert.match(gallery, /调整图片大小/)
  assert.match(gallery, /上一张节点图片/)
  assert.match(gallery, /下一张节点图片/)
  assert.match(gallery, /2\/2/)
  assert.match(gallery, /查看「相册」的多媒体（4）/)
  const outline = await render('MediaBadge', { ...props, resizing: false, outline: true })
  assert.match(outline, /查看图片 第二张.jpg/)
  assert.doesNotMatch(outline, /300px|300 × 150|调整图片大小|上一张节点图片|下一张节点图片/)
  const tracks = await render('MediaBadge', { ...props, resizing: false, items: [items[0], items[2]], imageIndex: -1, imageSize: undefined })
  assert.match(tracks, /查看「相册」的多媒体（2）/)
  assert.doesNotMatch(tracks, /查看图片|调整图片大小|下一张节点图片/)
})

test('clips switch inside a single player per kind with a video-only fullscreen control', async () => {
  const audio = [1, 2, 3].map(i => ({ type: 'audio/wav', name: i + '.wav', path: 'audio' + i }))
  const video = [1, 2].map(i => ({ type: 'video/webm', name: i + '.webm', path: 'video' + i }))
  const root = { ...makeNode('录像'), media: [...audio, ...video] }
  const html = await render('MindCanvas', { root, selectedId: root.id })
  for (const kind of ['音频', '视频']) {
    assert.ok(html.includes('aria-label="上一段' + kind + '"'))
    assert.ok(html.includes('aria-label="下一段' + kind + '"'))
  }
  assert.equal((html.match(/class="node-player /g) || []).length, 2)
  assert.match(html, /1\/3/)
  assert.match(html, /1\/2/)
  const single = await render('NodePlayer', { kind: 'audio', tracks: audio })
  assert.match(single, /1\.wav/)
  assert.doesNotMatch(single, /全屏|视频/)
})

function renderProgress(deployment) {
  return render('ModelDeployment', {
    deployment: { status: 'running', modelId: 'test-model', phase: 'download', stage: '正在下载模型文件', error: '', ...deployment },
  })
}

test('model settings renders each service without contacting the backend on the server', async () => {
  const config = defaultModelConfig()
  const downloadProxy = defaultDownloadProxy()
  config.provider = 'ollama'
  const ollama = await render('ModelSettings', { config, downloadProxy })
  assert.match(ollama, /role="dialog" aria-modal="true" aria-labelledby="settings-heading"/)
  assert.match(ollama, /保存设置/)
  assert.match(ollama, /gemma4:e2b/)
  config.provider = 'local'
  const local = await render('ModelSettings', { config, downloadProxy })
  assert.match(local, /本地小模型/)
  config.provider = 'openai'
  const api = await render('ModelSettings', { config, downloadProxy })
  assert.match(api, /gpt-4o-mini/)
})

test('assistant starts on the chosen route, independent of saved defaults', async () => {
  const config = defaultModelConfig()
  const options = { config, downloadProxy: defaultDownloadProxy(), topic: '实验计划' }
  const api = await render('ModelSettings', { ...options, purpose: 'api' })
  assert.match(api, /使用 API 生成/)
  assert.match(api, /实验计划/)
  assert.match(api, /API Key/)
  config.provider = 'openai'
  const local = await render('ModelSettings', { ...options, purpose: 'local', webSearch: true })
  assert.match(local, /使用本地模型生成/)
  assert.match(local, /搜索词会发送/)
  assert.doesNotMatch(local, /API Key/)
})

test('paused progress retains its byte count without a misleading live rate', async () => {
  const html = await renderProgress({status: 'paused', scope: 'model-total', downloadedBytes: 20,
    totalBytes: 100, bytesPerSecond: 500, stage: '下载已暂停'})
  assert.match(html, /20%/)
  assert.match(html, /<button[^>]+class="transfer"[^>]*>.*继续下载<\/button>/s)
  assert.doesNotMatch(html, /500 B\/s/)
})

test('model settings renders actual model progress, files, and speed', async () => {
  const html = await renderProgress({ scope: 'model-total', downloadedBytes: 50 * 1024 ** 2,
    totalBytes: 100 * 1024 ** 2, bytesPerSecond: 2 * 1024 ** 2, completedFiles: 2,
    totalFiles: 5, currentFiles: ['model.safetensors'], elapsedSeconds: 25, downloadSource: 'HF 镜像（模型）' })
  assert.match(html, /50%/)
  assert.match(html, /暂停下载/)
  assert.match(html, /50\.0 MB/)
  assert.match(html, /100\.0 MB/)
  assert.match(html, /2\.0 MB\/s/)
  assert.match(html, /文件 2 \/ 5/)
  assert.match(html, /model\.safetensors/)
  assert.match(html, /已用时 25 秒/)
  assert.match(html, /下载源：HF 镜像（模型）/)
})

test('the background download can be paused and resumed during runtime setup and model transfer', async () => {
  for (const scope of ['runtime-file', 'model-total']) {
    for (const status of ['running', 'paused']) {
      const deployment = { modelId: 'm', scope, status, stage: '模型进度', downloadedBytes: 5, totalBytes: 10 }
      const html = await render('ModelDeployment', { deployment, name: 'MiniCPM5 1B', compact: true })
      assert.match(html, /MiniCPM5 1B/)
      assert.match(html, /50%/)
      assert.match(html, status === 'paused' ? /继续下载/ : /暂停下载/)
      assert.doesNotMatch(html, /disabled/)
      const pending = await render('ModelDeployment', { deployment, action: '正在处理…' })
      assert.match(pending, /<button[^>]*disabled/)
      assert.match(pending, /50%/)
    }
  }
})

test('unknown totals stay indeterminate and runtime estimates never claim completion', async () => {
  const unknown = await renderProgress({ scope: 'model-total', downloadedBytes: 50,
    totalBytes: null, bytesPerSecond: null, completedFiles: null, totalFiles: null,
    currentFiles: [], elapsedSeconds: 12 })
  assert.match(unknown, /暂时无法计算进度/)
  assert.match(unknown, /已用时 12 秒/)
  assert.doesNotMatch(unknown, /50%/)
  const estimate = await renderProgress({ phase: 'runtime', scope: 'runtime-file', downloadedBytes: 110,
    totalBytes: 100, bytesPerSecond: null, completedFiles: null, totalFiles: null,
    currentFiles: ['torch.whl'], elapsedSeconds: 12 })
  assert.match(estimate, /总大小为估算值/)
  assert.match(estimate, /99%/)
  assert.doesNotMatch(estimate, /100%/)
})

test('network settings renders the configured download proxy controls', async () => {
  const config = { enabled: true, httpProxy: 'http://127.0.0.1:7890', httpsProxy: '' }
  const html = await render('NetworkSettings', { config })
  assert.match(html, /aria-labelledby="network-settings-heading"/)
  assert.match(html, /网络设置/)
  assert.match(html, /HTTP 网址代理/)
  assert.match(html, /HTTPS 网址代理/)
  assert.match(html, /http:\/\/127\.0\.0\.1:7890/)
  assert.match(html, /不支持 SOCKS/)
})
