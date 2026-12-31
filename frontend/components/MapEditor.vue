<template>
  <section class="board" aria-label="思维导图编辑区">
    <MindCanvas ref="canvas" :root="draft?.root ?? project.root" :selected-id="draft?.id ?? selectedId"
      :template="project.template" :tasks="plan?.tasks" @complete="toggleTask"
      :editing-id="draft?.id" :initial-text="draft?.text" :layout="project.layout" :theme="previewTheme ?? project.theme" :style-panel="stylePanel"
      :outline="outline" :blocked="blocked || mediaIndex !== null || viewer !== null"
      @files="dropFiles" @view="viewImage" @resize="resizePhoto" @select="select" @edit="edit" @finish="finish" @insert="insert('child')"
      @toggle="toggle" @move="move" @context="openContext" @media="openMedia" />
    <TemplateTools v-if="project.template" :project="project" :path="path" :plan="plan"
      @apply="applyChange" @locate="locate" @notify="notify" />
    <MediaDialog v-if="mediaIndex !== null" ref="mediaDialog" :items="topic.media || []" :title="topic.content"
      :start="mediaIndex" :dropped="dropped" @change="changeMedia" @view="viewImage(topic.id, $event)" @close="closeMedia" />
    <ImageViewer v-if="viewer" :items="viewer.items" :start="viewer.start" @close="closeViewer"/>
    <div class="tools floating" role="toolbar" aria-label="主题编辑">
      <div class="group">
        <button aria-label="撤销" title="撤销 (Ctrl+Z)" :disabled="!undoStack.length" @click="undo"><AppIcon name="undo" /></button>
        <button aria-label="重做" title="重做 (Ctrl+Y)" :disabled="!redoStack.length" @click="redo"><AppIcon name="redo" /></button>
      </div>
      <div class="group actions">
        <button v-for="item in inserts" :key="item.mode" :title="item.label + ' (' + item.key + ')'" :aria-label="item.label"
          :disabled="!parent && item.mode !== 'child'" @click="insert(item.mode)">
          <AppIcon :name="item.mode" /><span>{{ item.label }}</span>
        </button>
        <button title="删除分支 (Delete)" aria-label="删除分支" :disabled="!parent" @click="remove(false)"><AppIcon name="delete" /></button>
      </div>
      <div class="group">
        <button title="管理多媒体，也可以把图片、音频和视频拖放到主题上" aria-label="多媒体" aria-haspopup="dialog" @click="openMedia()"><AppIcon name="media"/><span>多媒体</span></button>
        <button title="结构与主题风格" aria-label="样式" :aria-expanded="popup === 'style'" @click="show('style')"><AppIcon name="palette" /><span>样式</span></button>
        <button title="查找主题 (Ctrl+F)" aria-label="查找主题" :aria-expanded="popup === 'search'" @click="show('search')"><AppIcon name="search" /></button>
        <button title="更多主题操作" aria-label="更多主题操作" :aria-expanded="popup === 'more'" @click="show('more')">•••</button>
      </div>
    </div>

    <div v-if="popup === 'style'" ref="stylePanel" class="floating popover formatting" aria-label="导图样式">
      <h3>结构</h3>
      <div class="choices">
        <button v-for="(label, key) in layouts" :key="key" :aria-pressed="(project.layout || 'mindmap') === key" @click="format({ layout: key })">
          <AppIcon :name="key" />{{ label }}
        </button>
      </div>
      <h3>主题风格 <small>悬停预览，点击应用</small></h3>
      <div class="choices palette" @mouseleave="previewTheme = undefined" @focusout="previewTheme = undefined">
        <button v-for="(theme, key) in themes" :key="key" :aria-pressed="(project.theme || 'iris') === key"
          @mouseenter="previewTheme = key" @focus="previewTheme = key" @click="format({ theme: key })">
          <svg viewBox="0 0 132 54" aria-hidden="true" :style="{ background: theme.paper }">
            <g v-for="(color, i) in theme.colors.slice(0,4)" :key="color" :color="color"
              :transform="`translate(66 27) scale(${i % 2 ? -1 : 1} ${i < 2 ? -1 : 1})`">
              <path d="M12 0 C20 0 17 12 26 12" stroke="currentColor" stroke-width="2.5" fill="none" />
              <rect x="24" y="6" width="18" height="12" rx="4" fill="currentColor" fill-opacity=".35"/>
              <path d="M42 12 C48 12 46 6 51 6 H61 M42 12 C48 12 46 18 51 18 H61" stroke="currentColor" stroke-width="1.4" fill="none"/>
              <path v-if="!theme.line || project.layout === 'tree'" d="M51 6 H61 M51 18 H61" stroke="currentColor" stroke-width="5" stroke-linecap="round"/>
            </g>
            <rect x="51" y="19" width="30" height="16" rx="5" :fill="theme.root"/>
          </svg>
          {{ theme.name }}
        </button>
      </div>
    </div>
    <div v-if="popup === 'search'" class="floating popover finder" role="search">
      <AppIcon name="search" />
      <input ref="searchBox" v-model="query" placeholder="查找主题" aria-label="查找主题" @keydown.enter.prevent="step($event.shiftKey ? -1 : 1)">
      <small aria-live="polite">{{ matches.length ? cursor + 1 : 0 }}/{{ matches.length }}</small>
      <button :disabled="!matches.length" aria-label="上一个结果" @click="step(-1)">↑</button>
      <button :disabled="!matches.length" aria-label="下一个结果" @click="step(1)">↓</button>
      <button aria-label="结束查找" @click="dismiss"><AppIcon name="close"/></button>
    </div>
    <div v-if="popup === 'more' || popup === 'context'" ref="menu" class="floating popover commands"
      :style="popup === 'context' ? contextStyle : undefined" role="menu" aria-label="主题操作" @keydown="menuKeys" @contextmenu.prevent>
      <button role="menuitem" @click="edit(selectedId)">编辑主题<kbd>F2</kbd></button>
      <button v-for="item in inserts" :key="item.mode" role="menuitem" :disabled="!parent && item.mode !== 'child'" @click="insert(item.mode)">{{ item.label }}<kbd>{{ item.key }}</kbd></button>
      <hr>
      <button role="menuitem" @click="copy">复制分支<kbd>Ctrl C</kbd></button>
      <button role="menuitem" :disabled="!clipboard" @click="paste">粘贴为子主题<kbd>Ctrl V</kbd></button>
      <button role="menuitem" :disabled="!parent || index < 1" @click="reorder(-1)">上移分支<kbd>Alt ↑</kbd></button>
      <button role="menuitem" :disabled="!parent || index >= parent.children.length - 1" @click="reorder(1)">下移分支<kbd>Alt ↓</kbd></button>
      <button role="menuitem" :disabled="!topic.children.length" @click="toggle(selectedId)">{{ topic.collapsed ? '展开分支' : '收起分支' }}<kbd>Space</kbd></button>
      <hr>
      <button role="menuitem" @click="openMedia()"><AppIcon name="media"/>多媒体</button>
      <button role="menuitem" @click="popup = null; $emit('assistant')"><AppIcon name="ai"/>灵感助手</button>
      <button role="menuitem" :disabled="!parent" @click="remove(true)">仅删除主题<kbd>Ctrl Del</kbd></button>
      <button role="menuitem" class="danger" :disabled="!parent" @click="remove(false)">删除分支<kbd>Del</kbd></button>
    </div>
    <div class="bottom-tools floating">
      <span :title="folder ? 'draft/' + folder + '/project.json' : ''">{{ total }} 个主题</span>
      <button aria-label="收起到一级" title="收起到一级" @click="fold(true)"><AppIcon name="collapse"/></button>
      <button aria-label="全部展开" title="全部展开" @click="fold(false)"><AppIcon name="expand"/></button>
      <button aria-label="快捷键" title="快捷键" :aria-expanded="popup === 'help'" @click="show('help')"><AppIcon name="keyboard"/></button>
    </div>
    <div v-if="popup === 'help'" class="floating help popover">
      <h3>常用快捷键</h3>
      <div v-for="[label, key] in shortcuts" :key="key">{{ label }}<kbd>{{ key }}</kbd></div>
    </div>
    <div v-if="notice" class="notice" role="status">{{ notice }}</div>
    <div v-else-if="showHints && !popup && !project.template" class="hints">
      <template v-if="draft"><kbd>Enter</kbd> 确认 <kbd>Tab</kbd> 继续添加子主题 <kbd>Esc</kbd> 取消</template>
      <template v-else-if="topic.media?.some(item => item.type.startsWith('image/'))">
        双击图片查看大图<span v-if="!outline">拖动图片右下角调整大小</span>
      </template>
      <template v-else><kbd>Tab</kbd> 子主题 <kbd>Enter</kbd> 同级主题 <span>{{ outline ? '双击编辑' : '拖动分支调整层级' }}</span></template>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowReactive, shallowRef, watch } from 'vue'
import AppIcon from './AppIcon.vue'
import ImageViewer from './ImageViewer.vue'
import MediaDialog from './MediaDialog.vue'
import MindCanvas from './MindCanvas.vue'
import TemplateTools from './TemplateTools.vue'
import { planState, placeIn, type Change } from '../utils/templateActions'
import type { ImageSize, MediaItem } from '../utils/media'
import { countNodes, findNode, findNodePath, layouts, makeNode, normalizeTree, themes, type MapTheme, type MindMap, type MindNode } from '../utils/mindmap'
import { expandAncestors, insertNode, moveBranch, removeBranch, reorderBranch, replaceNode, setCollapsed, type InsertMode } from '../utils/treeEdit'

const props = defineProps<{
  project: MindMap, selectedId: string, clipboard: MindNode | null, showHints: boolean, folder?: string,
  outline: boolean, blocked: boolean
}>()
const emit = defineEmits<{
  select: [id: string], change: [project: MindMap], copy: [node: MindNode], assistant: [], mapView: []
}>()
const canvas = ref<InstanceType<typeof MindCanvas>>()
const mediaDialog = ref<InstanceType<typeof MediaDialog>>()
const mediaIndex = ref<number | null>(null)
const dropped = shallowRef<File[]>()
const viewer = shallowRef<{ items: MediaItem[], start: number } | null>(null)
let pasteFallback: ReturnType<typeof setTimeout> | undefined
const menu = ref<HTMLElement>()
const searchBox = ref<HTMLInputElement>()
const path = computed(() => findNodePath(props.project.root, props.selectedId))
const parent = computed(() => path.value.at(-2))
const topic = computed(() => path.value.at(-1) || props.project.root)
const index = computed(() => parent.value?.children.indexOf(topic.value) ?? -1)
const total = computed(() => countNodes(props.project.root))
const plan = computed(() => props.project.template === 'plan' ? planState(props.project.root) : undefined)
const draft = shallowRef<{ root: MindNode, id: string, text?: string } | null>(null)
type Snapshot = { project: MindMap, selectedId: string }
const undoStack = shallowReactive<Snapshot[]>([])
const redoStack = shallowReactive<Snapshot[]>([])
type Panel = 'style' | 'search' | 'more' | 'context' | 'help'
const popup = ref<Panel | null>(null)
const previewTheme = ref<MapTheme>()
const stylePanel = ref<HTMLDivElement>()
const contextStyle = ref({})
const notice = ref('')
let timer: ReturnType<typeof setTimeout>
const inserts = [
  { mode: 'child', label: '子主题', key: 'Tab' },
  { mode: 'sibling', label: '同级主题', key: 'Enter' },
  { mode: 'parent', label: '父主题', key: 'Shift Tab' },
] as const
const shortcuts = [
  ...inserts.map(item => [item.label, item.key]),
  ['选择相邻主题', '↑ ↓ ← →'], ['编辑 / 取消', 'F2 / Esc'], ['主题内换行', 'Shift Enter'],
  ['收起 / 展开分支', 'Space'], ['上移 / 下移', 'Alt ↑ / ↓'], ['复制分支', 'Ctrl C'], ['粘贴分支或图片', 'Ctrl V'],
  ['删除分支', 'Del'], ['仅删除当前主题', 'Ctrl Del'], ['撤销 / 重做', 'Ctrl Z / Y'],
  ['添加媒体', '拖放文件到主题'], ['调整图片大小', '拖动图片右下角'], ['查看大图', '双击图片'],
  ['查找主题', 'Ctrl F'], ['适应画布', 'Ctrl 0'], ['保存项目', 'Ctrl S'],
]

function notify(text: string) {
  clearTimeout(timer)
  notice.value = text
  timer = setTimeout(() => { notice.value = '' }, 2600)
}
function focusTopic(focus = true) { nextTick(() => canvas.value?.reveal(focus)) }
function select(id: string) { emit('select', id) }
function dismiss() { popup.value = null; focusTopic() }
function show(panel: Panel) {
  if (popup.value === panel) { dismiss(); return }
  popup.value = panel
  nextTick(() => {
    if (panel === 'search') { searchBox.value?.focus(); searchBox.value?.select() }
    if (panel === 'more') menu.value?.querySelector('button')?.focus()
  })
}
function openContext(event: MouseEvent, id: string) {
  select(id)
  contextStyle.value = { position: 'fixed', top: '0', left: '0', transform: 'none' }
  popup.value = 'context'
  nextTick(() => {
    const el = menu.value
    if (!el) return
    const x = Math.max(8, Math.min(event.clientX, window.innerWidth - el.offsetWidth - 8))
    const y = Math.max(8, Math.min(event.clientY, window.innerHeight - el.offsetHeight - 8))
    contextStyle.value = { position: 'fixed', left: x + 'px', top: y + 'px', transform: 'none' }
    el.querySelector('button')?.focus()
  })
}
function menuKeys(event: KeyboardEvent) {
  if (!menu.value || !['ArrowUp', 'ArrowDown'].includes(event.key)) return
  const items = [...menu.value.querySelectorAll<HTMLButtonElement>('button:enabled')]
  const index = items.indexOf(document.activeElement as HTMLButtonElement)
  event.preventDefault()
  items[(index + (event.key === 'ArrowUp' ? -1 : 1) + items.length) % items.length].focus()
}
function outside(event: Event) {
  if (!popup.value || (event.target as Element).closest('.popover, .tools, .bottom-tools')) return
  popup.value = null
}

function snapshot(): Snapshot { return { project: props.project, selectedId: props.selectedId } }
function apply(project: MindMap, id: string, focus = true) {
  notice.value = ''
  // The project title belongs to the library and is independent of the undo history.
  emit('change', { ...project, title: props.project.title, updatedAt: Date.now() })
  select(id)
  focusTopic(focus)
}
function commit(project: MindMap, id: string, focus = true) {
  undoStack.push(snapshot())
  if (undoStack.length > 80) undoStack.shift()
  redoStack.length = 0
  apply(project, id, focus)
}
function commitRoot(root: MindNode, id: string, focus = true) {
  if (root !== props.project.root) commit({ ...props.project, root }, id, focus)
  else focusTopic(focus)
}
function applyChange({ root, id }: Change, focus = true) {
  popup.value = null
  commitRoot(root, id, focus)
}
function locate(id: string) {
  const root = props.project.root
  const expanded = expandAncestors(root, findNodePath(root, id))
  if (root === expanded) select(id)
  commitRoot(expanded, id)
}
function toggleTask(id: string) {
  const status = plan.value?.tasks.get(id)
  if (!status) return
  try { applyChange(placeIn(props.project.root, status === 'done' ? 'todo' : 'done', id)) }
  catch (error) { notify((error as Error).message) }
}
function history(from: Snapshot[], to: Snapshot[]) {
  const next = from.pop()
  if (!next) return
  popup.value = null
  to.push(snapshot())
  apply(next.project, next.selectedId)
}
function undo() { history(undoStack, redoStack) }
function redo() { history(redoStack, undoStack) }
function format(options: Pick<MindMap, 'theme' | 'layout'>) {
  if (options.layout && props.outline) emit('mapView')
  const updated = { ...props.project, ...options }
  if (updated.theme !== props.project.theme || updated.layout !== props.project.layout) commit(updated, props.selectedId, false)
  if (options.layout) dismiss()
}

function edit(id: string, text?: string) {
  popup.value = null
  select(id)
  draft.value = { root: props.project.root, id, text }
  focusTopic()
}
function insert(mode: InsertMode) {
  popup.value = null
  const node = makeNode(mode === 'parent' ? '父主题' : '新主题')
  try {
    const root = insertNode(props.project.root, props.selectedId, node, mode)
    if (root === props.project.root) return
    // Only the preview contains the new topic until the user confirms it.
    draft.value = { root, id: node.id }
    focusTopic()
  } catch (error) { notify((error as Error).message) }
}
function finish(text: string, action: 'confirm' | 'cancel' | 'child' | 'blur') {
  const pending = draft.value
  if (!pending) return
  draft.value = null
  const node = findNode(pending.root, pending.id)
  if (node && action !== 'cancel' && text) {
    const root = text === node.content ? pending.root : replaceNode(pending.root, { ...node, content: text })
    commitRoot(root, node.id, action !== 'blur')
    if (action === 'child') nextTick(() => insert('child'))
  } else if (action !== 'blur') focusTopic()
}
function toggle(id: string) {
  popup.value = null
  const root = props.project.root
  const node = findNode(root, id)
  if (node?.children.length) commitRoot(replaceNode(root, { ...node, collapsed: !node.collapsed }), id)
}
function fold(collapsed: boolean) {
  const root = setCollapsed(props.project.root, collapsed)
  commitRoot(root, collapsed ? (path.value[1]?.id || root.id) : props.selectedId)
  nextTick(() => canvas.value?.fit(true))
}
function remove(keep: boolean) {
  popup.value = null
  if (!parent.value) return
  const id = (keep && topic.value.children[0]?.id) || parent.value.children[index.value + 1]?.id
    || parent.value.children[index.value - 1]?.id || parent.value.id
  commitRoot(removeBranch(props.project.root, props.selectedId, keep), id)
}
function move(source: string, target: string) {
  try { commitRoot(moveBranch(props.project.root, source, target), source) }
  catch (error) { notify((error as Error).message) }
}
function reorder(offset: -1 | 1) {
  popup.value = null
  commitRoot(reorderBranch(props.project.root, props.selectedId, offset), props.selectedId)
}
function copy() {
  emit('copy', topic.value)
  // Replace stale image data when copying a branch. The tree itself stays in memory.
  void navigator.clipboard?.writeText(topic.value.content).catch(() => {})
  notify('已复制分支，可在任意项目中粘贴为子主题')
  dismiss()
}
function paste() {
  if (!props.clipboard) return
  popup.value = null
  try {
    const node = normalizeTree(props.clipboard)
    commitRoot(insertNode(props.project.root, props.selectedId, node, 'child'), node.id)
  } catch (error) { notify((error as Error).message) }
}

function openMedia(id = props.selectedId, index = 0) {
  popup.value = null
  select(id)
  mediaIndex.value = index
}
function closeMedia(message?: string) {
  mediaIndex.value = null
  dropped.value = undefined
  if (message) notify(message)
  focusTopic()
}
async function dropFiles(id: string, files: File[]) {
  if (draft.value) {
    canvas.value?.commitInput()
    await nextTick()
  }
  if (!findNode(props.project.root, id)) { notify('请先确认主题名称，再添加文件。'); return }
  dropped.value = files
  openMedia(id)
}
function viewImage(id: string, start: number) {
  const items = findNode(props.project.root, id)?.media
  if (!items?.[start]?.type.startsWith('image/')) return
  popup.value = null
  select(id)
  viewer.value = { items, start }
}
function closeViewer() {
  viewer.value = null
  if (mediaIndex.value === null) focusTopic()
}
function resizePhoto(id: string, path: string, size: ImageSize) {
  const node = findNode(props.project.root, id)
  if (!node?.media?.some(item => item.path === path)) return
  const media = node.media.map(item => item.path === path ? { ...item, ...size } : item)
  commitRoot(replaceNode(props.project.root, { ...node, media }), id)
}
function changeMedia(items: MediaItem[]) {
  const node = { ...topic.value }
  if (items.length) node.media = items
  else delete node.media
  commitRoot(replaceNode(props.project.root, node), node.id, false)
}
async function finishMedia() {
  await nextTick()
  return mediaDialog.value?.finish() ?? true
}
function pasteSelection(event: ClipboardEvent) {
  clearTimeout(pasteFallback)
  const target = event.target as HTMLElement
  if (event.defaultPrevented || props.blocked || popup.value || draft.value || viewer.value || dropped.value) return
  if (mediaIndex.value === null && target !== document.body && !target.closest('[data-topic]')) return
  const files = Array.from(event.clipboardData?.files || []).filter(file => file.type.startsWith('image/'))
  if (files.length) {
    event.preventDefault()
    if (mediaIndex.value === null) openMedia()
    nextTick(() => mediaDialog.value?.add(files))
  } else if (props.clipboard && mediaIndex.value === null) {
    event.preventDefault()
    paste()
  }
}

const query = ref('')
const cursor = ref(0)
const matches = computed(() => {
  const term = query.value.trim().toLowerCase()
  const ids: string[] = []
  if (term) {
    function visit(node: MindNode) {
      if (node.content.toLowerCase().includes(term)) ids.push(node.id)
      node.children.forEach(visit)
    }
    visit(props.project.root)
  }
  return ids
})
function step(offset: number) {
  if (!matches.value.length) return
  cursor.value = (cursor.value + offset + matches.value.length) % matches.value.length
  const id = matches.value[cursor.value]
  const root = expandAncestors(props.project.root, findNodePath(props.project.root, id))
  if (root !== props.project.root) commitRoot(root, id, false)
  else { select(id); focusTopic(false) }
}
watch(query, () => { cursor.value = 0; step(0) })
watch(popup, panel => {
  if (panel !== 'search') query.value = ''
  if (panel !== 'style') previewTheme.value = undefined
})
watch(() => props.outline, () => focusTopic())
watch(() => props.blocked, blocked => { if (blocked) popup.value = null })

function onKey(event: KeyboardEvent) {
  if (event.defaultPrevented || event.isComposing || props.blocked || draft.value || mediaIndex.value !== null || viewer.value) return
  const element = event.target as HTMLElement
  const ctrl = event.ctrlKey || event.metaKey
  const key = event.key
  if (key === 'Escape' && popup.value) { event.preventDefault(); dismiss(); return }
  if (element.closest('input, textarea, select, [contenteditable=true]')) return
  if (ctrl && key.toLowerCase() === 'f') {
    event.preventDefault()
    show('search')
    return
  }
  if (popup.value || (element !== document.body && !element.closest('[data-topic]'))) return
  if (ctrl) {
    switch (key.toLowerCase()) {
      case 'z': event.shiftKey ? redo() : undo(); break
      case 'y': redo(); break
      case 'c': copy(); break
      case 'v':
        // Let a native image paste win. The in-app branch still works with an empty system clipboard.
        clearTimeout(pasteFallback)
        if (props.clipboard) pasteFallback = setTimeout(() => {
          if (document.activeElement === element && !props.blocked && !draft.value && mediaIndex.value === null) paste()
        }, 0)
        return
      case 'delete': case 'backspace': remove(true); break
      case '0': canvas.value?.fit(); break
      default: return
    }
  } else if (event.altKey && (key === 'ArrowUp' || key === 'ArrowDown')) {
    reorder(key === 'ArrowUp' ? -1 : 1)
  } else if (!event.altKey) {
    switch (key) {
      case 'Tab': insert(event.shiftKey ? 'parent' : 'child'); break
      case 'Enter': insert(parent.value ? 'sibling' : 'child'); break
      case 'F2': edit(props.selectedId); break
      case ' ': toggle(props.selectedId); break
      case 'Backspace': case 'Delete': remove(false); break
      default:
        if (key.length !== 1) return
        edit(props.selectedId, key)
    }
  } else return
  event.preventDefault()
}

onMounted(() => {
  document.addEventListener('pointerdown', outside)
  window.addEventListener('paste', pasteSelection)
  window.addEventListener('keydown', onKey)
})
onBeforeUnmount(() => {
  clearTimeout(timer)
  clearTimeout(pasteFallback)
  document.removeEventListener('pointerdown', outside)
  window.removeEventListener('paste', pasteSelection)
  window.removeEventListener('keydown', onKey)
})
defineExpose({ commitRoot, notify, finishMedia, commitInput: () => canvas.value?.commitInput() })
</script>

<style scoped>
.board { flex: 1; position: relative; min-width: 0; }
.floating { position: absolute; z-index: 4; display: flex; align-items: center; padding: 5px; background: white; border-radius: 13px; border: 1px solid #e4e6ef; box-shadow: 0 6px 20px -6px #3339601a, 0 1px 4px #33396008; }
.tools { left: 50%; transform: translateX(-50%); top: 18px; }
.group { display: flex; gap: 2px; align-items: center; padding: 0 6px; }
.group + .group { border-left: 1px solid #e8e8ef; }
button { display: flex; align-items: center; justify-content: center; gap: 6px; min-width: 32px; height: 34px; padding: 0 8px; font-size: 13px; white-space: nowrap; border: 0; border-radius: 7px; color: #434960; background: transparent; }
button:hover:enabled, button[aria-pressed=true], button[aria-expanded=true] { background: #f1effd; color: #6649cf; }
.actions button:first-child { color: #694acd; }
.group button:disabled { opacity: .37; }
.tools .group:last-child button:last-child { letter-spacing: 1px; font-size: 11px; }
.bottom-tools { right: 20px; bottom: 18px; padding: 4px; }
.bottom-tools button { height: 30px; }
.bottom-tools span { font-size: 12px; border-right: 1px solid #e1e5ee; padding: 0 12px 0 9px; margin-right: 4px; color: #69718b; }
.hints, .notice { position: absolute; left: 50%; transform: translateX(-50%); bottom: 31px; font-size: 11px; color: #727992; pointer-events: none; white-space: nowrap; }
.hints span { margin-left: 16px; }
kbd { font: inherit; font-size: 11px; background: #f5f6fa; padding: 3px 6px; border-radius: 4px; color: #727992; }
.hints kbd { border: 1px solid #e0e3ed; background: #fff; margin: 0 3px 0 10px; }
.notice { padding: 10px 20px; border-radius: 8px; background: #2d3041; color: white; bottom: 76px; z-index: 6; font-size: 13px; max-width: 95%; white-space: normal; overflow-wrap: anywhere; }
.popover { z-index: 6; display: block; top: 72px; left: 50%; transform: translateX(-50%); padding: 14px; box-shadow: 0 10px 40px #2c244b19; overflow: auto; max-height: calc(100% - 82px); }
h3 { font-size: 13px; font-weight: 600; margin-bottom: 12px; }
.formatting { width: min(356px,96%); padding: 16px; }
.formatting h3 { display: flex; align-items: baseline; justify-content: space-between; }
.formatting small { font-weight: 400; font-size: 11px; color: #707990; }
@container editor (min-width: 920px) {
  .formatting { left: auto; right: 20px; transform: none; }
}
.choices { display: grid; grid-template-columns: repeat(4,1fr); gap: 6px; }
.choices + h3 { margin-top: 22px; }
.choices button { flex-direction: column; height: 72px; border: 1px solid #e6e6ef; padding: 0; font-size: 12px; }
.choices svg { width: 32px; height: 28px; stroke-width: 1.35; }
.choices button[aria-pressed=true] { border-color: #8671df; }
.palette { grid-template-columns: 1fr 1fr; gap: 9px; }
.palette button { padding: 4px 4px 7px; height: auto; border-radius: 9px; }
.palette svg { width: 100%; height: 58px; border-radius: 6px; }
.finder { display: flex; width: min(344px,96%); gap: 4px; padding: 7px 10px; color: #787f95; }
.finder button { min-width: 26px; padding: 0 4px; }
.finder input { flex: 1; width: 0; border: 0; outline: none; height: 30px; }
.commands { width: 228px; padding: 6px; }
.commands button { width: 100%; justify-content: flex-start; padding: 0 12px; }
.commands kbd { margin-left: auto; background: transparent; }
.commands .danger { color: #bb4b55; }
hr { border: 0; border-top: 1px solid #eeeef3; margin: 4px 8px; }
.help { inset: auto 20px 66px auto; transform: none; width: min(275px,94%); padding: 16px 20px; }
.help div { padding: 4px 0; display: flex; align-items: center; justify-content: space-between; font-size: 12px; color: #656c83; }
@container editor (max-width: 840px) { .hints { display: none; } }
@container editor (max-width: 680px) {
  .tools { top: 12px; max-width: 96%; }
  .tools button { min-width: 26px; padding: 0 5px; }
  .group { padding: 0 2px; gap: 0; }
  .tools span { display: none; }
  .bottom-tools { bottom: 12px; right: 12px; }
  .bottom-tools button { padding: 0 4px; min-width: 26px; }
  .bottom-tools span { display: none; }
  .popover:not(.help) { top: 65px; }
}
.board { container: editor / inline-size; }
</style>
