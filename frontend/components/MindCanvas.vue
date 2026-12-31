<template>
  <div ref="viewport" class="viewport" :class="[template, { outline, panning, sizing: !!resize, columns }]" :style="{ '--paper': palette.paper }" @wheel="wheel" @lostpointercapture="lostCapture"
    @pointerdown="startPan" @pointermove="pointerMove" @pointerup="pointerEnd" @pointercancel="cancelDrag"
    @contextmenu.self.prevent>
    <div class="surface" @keydown="navigate" :style="outline ? undefined : { width: graph.width + 'px', height: graph.height + 'px',
      transform: 'translate(' + frame.x + 'px,' + frame.y + 'px) scale(' + frame.zoom + ')' }">
      <svg v-if="!outline" class="connections" :width="graph.width" :height="graph.height" fill="none" aria-hidden="true">
        <path v-for="link in graph.links" :key="link.id" :d="link.path"
          :style="{ color: layout === 'tree' && link.depth === 1 ? '#a1abc2' : branchColor(palette, link.branch) }"
          :class="{ active: trail.has(link.id), fine: link.depth > 2, ribbon: link.ribbon }"/>
      </svg>
      <div v-for="box in graph.nodes" :key="box.node.id" class="topic"
        :class="[box.direction, { root: !box.depth, main: box.depth === 1, line: box.underlined, selected: box.node.id === selectedId,
          receiving: dropTarget === box.node.id, target: target === box.node.id, moving: dragging === box.node.id, editing: editingId === box.node.id }]"
        :style="position(box)" :data-role="template && box.node.role" :data-stage="tasks?.get(box.node.id)"
        @dragenter="dragOver($event, box.node.id)" @dragover="dragOver($event, box.node.id)"
        @dragleave="dragLeave($event, box.node.id)" @drop="dropFiles($event, box.node.id)">
        <button v-if="box.node.children.length" class="fold" :class="{ closed: box.node.collapsed }"
          :aria-label="(box.node.collapsed ? '展开 ' : '收起 ') + box.node.content + ' 的子主题'" tabindex="-1"
          @click="$emit('toggle', box.node.id)"><template v-if="box.node.collapsed">{{ box.node.children.length }}</template><span v-else/></button>
        <TopicInput v-if="editingId === box.node.id" ref="inputs" :text="initialText ?? box.node.content" :select-all="initialText === undefined"
          @resize="editorHeight = $event"
          @finish="(text, action) => $emit('finish', text, action)" />
        <button v-else class="label" :aria-pressed="box.node.id === selectedId" :title="box.node.content"
          :data-topic="box.node.id" :tabindex="box.node.id === selectedId ? 0 : -1"
          @pointerdown="startBranch($event, box)" @click="select(box.node.id)" @dblclick="$emit('edit', box.node.id)"
          @contextmenu.prevent.stop="$emit('context', $event, box.node.id)">
          <span>{{ box.node.content }}</span>
          <b v-if="columns && !outline && box.depth === 1 && box.node.role && stages.includes(box.node.role as Stage) && box.node.content.length <= 7"
            class="task-count">{{ box.node.children.length }}</b>
        </button>
        <button v-if="columns && !outline && tasks?.has(box.node.id) && editingId !== box.node.id" class="task-check"
          role="checkbox" :aria-checked="tasks.get(box.node.id) === 'done'" :aria-label="'完成任务 ' + box.node.content"
          :title="tasks.get(box.node.id) === 'done' ? '移回待办' : '标记完成'" @click="$emit('complete', box.node.id)">
          <AppIcon v-if="tasks.get(box.node.id) === 'done'" name="check"/>
        </button>
        <MediaBadge v-if="box.node.media?.length && editingId !== box.node.id" :items="box.node.media"
          :title="box.node.content" :outline="outline" :selected="selectedId === box.node.id" :resizing="resize?.id === box.node.id"
          :image-index="box.imageIndex" :image-size="box.imageSize" @select="selectPhoto(box.node.id)" @interact="$emit('select', box.node.id)"
          @view="$emit('view', box.node.id, $event)" @resize="startResize($event, box)"
          @cover="changeCover(box.node.id, $event)" @open="$emit('media', box.node.id, $event)"
          @contextmenu.prevent.stop="$emit('context', $event, box.node.id)" />
        <button v-if="box.node.id === selectedId && !editingId && !dragging" class="insert" tabindex="-1"
          aria-label="添加子主题" title="添加子主题 (Tab)" @click="$emit('insert')"><AppIcon name="plus"/></button>
      </div>
    </div>
    <div v-if="dragging" class="ghost" :style="{ left: pointerX + 14 + 'px', top: pointerY + 14 + 'px' }">
      {{ target ? '松开后移为子主题' : '拖到另一个主题上' }}
    </div>
    <div v-if="!outline" class="zoom-bar" @pointerdown.stop>
      <button aria-label="缩小" title="缩小" @click="scale(zoom - .1)">−</button>
      <button class="ratio" title="恢复 100%" @click="scale(1)">{{ Math.round(frame.zoom * 100) }}%</button>
      <button aria-label="放大" title="放大" @click="scale(zoom + .1)">+</button>
      <i/>
      <button aria-label="适应画布" title="适应画布 (Ctrl+0)" @click="fit()"><AppIcon name="fit"/></button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowReactive, shallowRef, watch } from 'vue'
import { layoutMap, type MapLayout, type PlacedNode } from '../utils/mapLayout'
import { resizeImage, type ImageSize } from '../utils/media'
import { branchColor, findNode, findNodePath, themes, type MapTheme, type MindNode, type MindMap } from '../utils/mindmap'
import { stages, type Stage } from '../utils/templateActions'
import AppIcon from './AppIcon.vue'
import TopicInput from './TopicInput.vue'
import MediaBadge from './MediaBadge.vue'

const props = defineProps<{
  root: MindNode, selectedId: string, editingId?: string, initialText?: string,
  layout?: MapLayout, theme?: MapTheme, outline?: boolean, blocked?: boolean, stylePanel?: HTMLElement
  template?: MindMap['template'], tasks?: ReadonlyMap<string, Stage>
}>()
const emit = defineEmits<{
  select: [id: string], edit: [id: string], toggle: [id: string], insert: [],
  finish: [text: string, action: 'confirm' | 'cancel' | 'child' | 'blur'],
  move: [source: string, target: string], context: [event: MouseEvent, id: string]
  media: [id: string, index: number], view: [id: string, index: number]
  files: [id: string, files: File[]], resize: [id: string, path: string, size: ImageSize]
  complete: [id: string]
}>()
const viewport = ref<HTMLDivElement>()
const inputs = ref<InstanceType<typeof TopicInput>[]>([])
const zoom = ref(1)
const x = ref(0)
const y = ref(0)
const covers = shallowReactive(new Map<string, string>())
const dropTarget = ref('')
type Resize = { id: string, path: string, pointer: number, x: number, y: number, start: ImageSize, size: ImageSize }
const resize = shallowRef<Resize>()
const palette = computed(() => themes[props.theme || 'iris'])
const columns = computed(() => props.template === 'plan' && props.layout === 'tree')
const editorHeight = ref(0)
watch(() => props.editingId, () => { editorHeight.value = 0 })
watch(editorHeight, () => { if (props.editingId) reveal(false) }, { flush: 'post' })
const graph = computed(() => layoutMap(props.root, props.layout, {
  covers, preview: resize.value, underline: palette.value.line, columns: columns.value, reading: props.template === 'notes',
  editor: props.editingId && !props.outline ? { id: props.editingId, height: editorHeight.value } : undefined,
}))
const trail = computed(() => new Set(findNodePath(props.root, props.selectedId).map(node => node.id)))
const selected = computed(() => graph.value.nodes.find(box => box.node.id === props.selectedId))
const viewportSize = shallowRef({ width: 0, height: 0 })
const extraSpace = computed(() => props.template && viewportSize.value.width <= 1000 ? 62 : 0)
// Preview the whole map beside the style panel without moving the user's camera.
const frame = computed(() => {
  const { width, height } = viewportSize.value
  if (props.stylePanel && width >= 920 && !props.outline) {
    const free = props.stylePanel.offsetLeft
    const map = graph.value
    const scale = Math.min(free / map.width, (height - extraSpace.value - 116) / map.height, 1.12)
    return { x: (free - map.width * scale) / 2, y: (height - extraSpace.value - map.height * scale) / 2 + 6, zoom: scale }
  }
  return { x: x.value, y: y.value, zoom: zoom.value }
})

function position(box: PlacedNode) {
  const color = { '--color': box.depth ? branchColor(palette.value, box.branch) : palette.value.root }
  if (props.outline) return { ...color, marginLeft: box.depth * 24 + 'px' }
  return { ...color, '--media-height': box.mediaHeight + 'px', left: box.x + 'px', top: box.y + 'px', width: box.width + 'px', height: box.height + 'px' }
}

let autoFit = true
function fit(initial = false) {
  const el = viewport.value
  if (!el || props.outline) return
  autoFit = true
  const { width, height, nodes } = graph.value
  const available = el.clientHeight - extraSpace.value
  const max = Math.min(el.clientWidth / width, (available - 116) / height, 1.12)
  zoom.value = Math.max(initial ? 0.72 : 0.001, max)
  const center = selected.value || nodes[0]
  x.value = el.clientWidth / 2 - zoom.value * (zoom.value > max ? center.x + center.width / 2 : width / 2)
  y.value = available / 2 + 6 - zoom.value * (zoom.value > max ? center.y + center.height / 2 : height / 2)
}

function scale(value: number, px?: number, py?: number) {
  if (!viewport.value || props.outline) return
  autoFit = false
  const next = Math.max(.1, Math.min(2.5, value))
  const cx = px ?? viewport.value.clientWidth / 2
  const cy = py ?? viewport.value.clientHeight / 2
  x.value = cx - (cx - x.value) * next / zoom.value
  y.value = cy - (cy - y.value) * next / zoom.value
  zoom.value = next
}
function wheel(event: WheelEvent) {
  if (resize.value) { event.preventDefault(); return }
  if (props.outline || (event.target as Element).closest('textarea')) return
  event.preventDefault()
  const rect = viewport.value!.getBoundingClientRect()
  scale(zoom.value * Math.exp(-Math.sign(event.deltaY) * .11), event.clientX - rect.left, event.clientY - rect.top)
}

function reveal(focus = true) {
  const el = viewport.value
  const box = selected.value
  if (!el || !box) return
  const topic = el.querySelector<HTMLElement>('.topic.selected .label, .topic.selected textarea')
  if (focus) topic?.focus({ preventScroll: true })
  if (props.outline) {
    topic?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
    return
  }
  if (zoom.value < .65 && props.editingId) {
    scale(1)
    nextTick(() => reveal(focus))
    return
  }
  const rect = el.getBoundingClientRect()
  const actual = topic?.getBoundingClientRect()
  const left = actual ? actual.left - rect.left : box.x * zoom.value + x.value
  const top = actual ? actual.top - rect.top : box.y * zoom.value + y.value
  const right = left + (actual?.width ?? box.width * zoom.value)
  const bottom = top + (actual?.height ?? box.height * zoom.value)
  const marginTop = el.clientWidth < 720 ? 110 : 84
  x.value += Math.max(0, 38 - left) - Math.max(0, right + 38 - el.clientWidth)
  y.value += Math.max(0, marginTop - top) - Math.max(0, bottom + 72 + extraSpace.value - el.clientHeight)
}
function select(id: string) {
  if (ignoreClick) return
  emit('select', id)
  nextTick(() => reveal())
}

function selectPhoto(id: string) {
  emit('select', id)
  nextTick(() => viewport.value?.querySelector<HTMLElement>('.topic.selected .label')?.focus({ preventScroll: true }))
}
function changeCover(id: string, path: string) {
  selectPhoto(id)
  covers.set(id, path)
  nextTick(() => reveal(false))
}

function dragOver(event: DragEvent, id: string) {
  if (!event.dataTransfer?.types.includes('Files') || props.blocked || resize.value || drag) return
  event.preventDefault()
  event.stopPropagation()
  event.dataTransfer.dropEffect = 'copy'
  dropTarget.value = id
}
function dragLeave(event: DragEvent, id: string) {
  if (dropTarget.value !== id) return
  if (event.relatedTarget instanceof Node && (event.currentTarget as HTMLElement).contains(event.relatedTarget)) return
  dropTarget.value = ''
}
function dropFiles(event: DragEvent, id: string) {
  dropTarget.value = ''
  if (!event.dataTransfer?.files.length || props.blocked || resize.value || drag) return
  event.preventDefault()
  event.stopPropagation()
  // The native FileList is readable only during this event.
  emit('files', id, Array.from(event.dataTransfer.files))
}

function startResize(event: PointerEvent, box: PlacedNode) {
  if (props.outline || props.blocked || drag || !box.imageSize || event.button !== 0 || !event.isPrimary) return
  const item = box.node.media?.[box.imageIndex]
  if (!item) return
  autoFit = false
  inputs.value[0]?.commit()
  selectPhoto(box.node.id)
  resize.value = { id: box.node.id, path: item.path, pointer: event.pointerId, x: event.clientX,
    y: event.clientY, start: box.imageSize, size: box.imageSize }
  ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
}
function endResize(commit: boolean) {
  const current = resize.value
  if (!current) return
  resize.value = undefined
  const { id, path, size, start } = current
  if (commit && (size.displayWidth !== start.displayWidth || size.displayHeight !== start.displayHeight)) {
    emit('resize', id, path, size)
  }
}
function lostCapture(event: PointerEvent) {
  if (resize.value?.pointer === event.pointerId) endResize(false)
}
function resizeKey(event: KeyboardEvent) {
  if (!resize.value) return
  event.stopPropagation()
  event.preventDefault()
  if (event.key === 'Escape') endResize(false)
}
watch(() => [props.blocked, props.outline, props.root], () => {
  dropTarget.value = ''
  const current = resize.value
  if (current && (props.blocked || props.outline ||
      !findNode(props.root, current.id)?.media?.some(item => item.path === current.path))) endResize(false)
})

// Keep the same topic under the pointer when editing reflows the tree.
watch([graph, () => resize.value?.id], ([next, active], [previous, ending]) => {
  if (props.outline || props.stylePanel) return
  // Preserve the same anchor for the last frame too, including an Escape rollback.
  const resizing = active ?? ending
  // Keep a fitted board in view as its lists grow. Respect manual panning and zoom.
  if (props.template && autoFit && !resizing && !props.editingId) {
    fit(true)
    return
  }
  const before = previous.nodes.find(item => item.node.id === (resizing ?? props.selectedId))
  const moved = props.template && !resizing && before && before.branch !== selected.value?.branch
  const anchor = before && !moved ? before : previous.nodes[0]
  const after = next.nodes.find(item => item.node.id === anchor.node.id)
  if (!after) return
  if (resizing && anchor.imageSize && after.imageSize) {
    // Pin the image's top-left while other branches move out of its way.
    const beforeInset = (anchor.width - anchor.imageSize.displayWidth) / 2
    const afterInset = (after.width - after.imageSize.displayWidth) / 2
    x.value += (anchor.x + beforeInset - after.x - afterInset) * zoom.value
    y.value += (anchor.y - after.y) * zoom.value
    return
  }
  x.value += (anchor.x - after.x + (anchor.width - after.width) / 2) * zoom.value
  y.value += (anchor.y - after.y + (anchor.height - after.height) / 2) * zoom.value
})
watch(() => [props.layout, props.outline], () => {
  fit(true)
  nextTick(() => reveal(false))
}, { flush: 'post' })
// Play one clip at a time across nodes and the media dialog.
function onPlay(event: Event) {
  if (!(event.target instanceof HTMLMediaElement)) return
  for (const el of document.querySelectorAll<HTMLMediaElement>('audio, video')) {
    if (el !== event.target && !el.paused) el.pause()
  }
}
let observer: ResizeObserver
onMounted(() => {
  document.addEventListener('play', onPlay, true)
  window.addEventListener('keydown', resizeKey, true)
  viewportSize.value = { width: viewport.value!.clientWidth, height: viewport.value!.clientHeight }
  fit(true)
  nextTick(() => reveal())
  observer = new ResizeObserver(() => {
    const el = viewport.value
    if (!el) return
    const { width, height } = viewportSize.value
    viewportSize.value = { width: el.clientWidth, height: el.clientHeight }
    if (props.outline) return
    if (props.template && autoFit) fit(true)
    else {
      x.value += (el.clientWidth - width) / 2
      y.value += (el.clientHeight - height) / 2
    }
    nextTick(() => reveal(false))
  })
  observer.observe(viewport.value!)
})
onBeforeUnmount(() => {
  observer.disconnect()
  document.removeEventListener('play', onPlay, true)
  window.removeEventListener('keydown', resizeKey, true)
})
defineExpose({ fit, reveal, commitInput() { endResize(true); inputs.value[0]?.commit() } })

function navigate(event: KeyboardEvent) {
  const current = selected.value
  if (!current || props.editingId || !event.key.startsWith('Arrow') || event.altKey || event.ctrlKey || event.metaKey) return
  event.preventDefault()
  const nodes = graph.value.nodes
  const direction = event.key === 'ArrowLeft' || event.key === 'ArrowUp' ? -1 : 1
  if (props.outline) {
    const next = nodes[nodes.indexOf(current) + direction]
    if (next) select(next.node.id)
    return
  }
  const horizontal = event.key === 'ArrowLeft' || event.key === 'ArrowRight'
  let best = Infinity
  let neighbor: PlacedNode | undefined
  for (const item of nodes) {
    const dx = item.x + item.width / 2 - current.x - current.width / 2
    const dy = item.y + item.height / 2 - current.y - current.height / 2
    const forward = direction * (horizontal ? dx : dy)
    if (forward < 6) continue
    const score = forward + Math.abs(horizontal ? dy : dx) * 1.8
    if (score < best) { best = score; neighbor = item }
  }
  if (neighbor) select(neighbor.node.id)
}

let drag: { pointer: number, x: number, y: number, startX: number, startY: number, node?: MindNode } | null = null
let ignoreClick = false
const panning = ref(false)
const dragging = ref('')
const target = ref('')
const pointerX = ref(0)
const pointerY = ref(0)

function start(event: PointerEvent, node?: MindNode) {
  if (event.button !== 0 || !event.isPrimary) return
  drag = { pointer: event.pointerId, x: event.clientX, y: event.clientY, startX: x.value, startY: y.value, node }
  ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
}
function startPan(event: PointerEvent) {
  if (props.outline || (event.target as Element).closest('.topic')) return
  start(event)
}
function startBranch(event: PointerEvent, box: PlacedNode) {
  if (box.depth && !props.outline) start(event, box.node)
}
function pointerMove(event: PointerEvent) {
  const current = resize.value
  if (current && current.pointer === event.pointerId) {
    const size = resizeImage(current.start, event.clientX - current.x, event.clientY - current.y, zoom.value)
    if (size.displayWidth !== current.size.displayWidth || size.displayHeight !== current.size.displayHeight) {
      resize.value = { ...current, size }
    }
    return
  }
  if (!drag || drag.pointer !== event.pointerId) return
  const dx = event.clientX - drag.x, dy = event.clientY - drag.y
  if (!panning.value && !dragging.value && Math.hypot(dx, dy) < 5) return
  if (drag.node) {
    dragging.value = drag.node.id
    pointerX.value = event.clientX
    pointerY.value = event.clientY
    const id = document.elementFromPoint(event.clientX, event.clientY)?.closest('.topic')?.querySelector<HTMLElement>('[data-topic]')?.dataset.topic
    target.value = id && !findNode(drag.node, id) ? id : ''
  } else {
    panning.value = true
    autoFit = false
    x.value = drag.startX + dx
    y.value = drag.startY + dy
  }
}
function pointerEnd(event: PointerEvent) {
  if (resize.value?.pointer === event.pointerId) { endResize(true); return }
  if (!drag || drag.pointer !== event.pointerId) return
  if (dragging.value) {
    ignoreClick = true
    setTimeout(() => { ignoreClick = false }, 0)
    if (target.value) emit('move', dragging.value, target.value)
  }
  cancelDrag()
}
function cancelDrag() {
  endResize(false)
  drag = null
  panning.value = false
  dragging.value = target.value = ''
}
</script>

<style scoped>
.viewport { position: absolute; inset: 0; overflow: hidden; user-select: none; cursor: grab; touch-action: none; background: var(--paper); }
.viewport.panning { cursor: grabbing; }
.viewport:not(.outline) .surface { position: absolute; transform-origin: top left; }
.connections { position: absolute; inset: 0; pointer-events: none; stroke-linecap: round; stroke-linejoin: round; }
.connections path { stroke: currentColor; stroke-width: 2; opacity: .68; }
.connections .fine { stroke-width: 1.65; opacity: .56; }
.connections .active { opacity: 1; stroke-width: 2.6; }
.connections .ribbon { fill: currentColor; stroke: none; opacity: .93; }
.connections .ribbon.active { opacity: 1; stroke: currentColor; stroke-width: 1; }
.topic {
  --ink: color-mix(in srgb, var(--color) 48%, #13182e);
  --tint: color-mix(in srgb, var(--color) 17%, #fff);
  --ring: color-mix(in srgb, var(--color) 75%, #fff);
  position: absolute; display: flex; justify-content: center; align-items: center;
  text-align: center; font-size: 15px; line-height: 22px;
}
.label {
  display: flex; align-items: center; justify-content: center; width: 100%; height: 100%;
  outline: none; padding: 0 10px; text-align: inherit; color: #313b51;
  border: 1px solid color-mix(in srgb, var(--color) 32%, white); border-radius: 10px; background: white;
}
.label span { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 3; overflow: hidden; overflow-wrap: anywhere; white-space: pre-wrap; text-wrap: balance; }
.viewport:not(.outline) .label { padding-bottom: var(--media-height); }
.main { font-size: 17px; line-height: 24px; font-weight: 600; }
.main .label { border: none; padding-inline: 16px; background: var(--tint); color: var(--ink); border-radius: 14px; }
.root { font-size: 21px; line-height: 29px; font-weight: 700; }
.root .label {
  padding-inline: 20px; border: none; border-radius: 18px; color: white;
  background: linear-gradient(125deg, color-mix(in srgb, var(--color) 79%, #958aff), var(--color));
  box-shadow: 0 7px 18px -6px color-mix(in srgb, var(--color) 39%, transparent);
}
.label:hover { background-color: var(--tint); }
.task-count {
  margin-left: 9px; min-width: 21px; padding: 0 5px; font-size: 12px; line-height: 21px;
  border-radius: 12px; color: var(--ink); background: #ffffffb3; font-variant-numeric: tabular-nums;
}
.columns:not(.outline) .topic[data-stage] .label { text-align: left; justify-content: flex-start; padding-left: 36px; }
.columns:not(.outline) .topic[data-stage] .label span { text-wrap: wrap; }
.plan .topic[data-stage=done] .label span { color: #637889; text-decoration: line-through; }
.task-check {
  position: absolute; left: 11px; top: calc((100% - var(--media-height)) / 2 - 8px);
  width: 16px; height: 16px; display: grid; place-items: center; border: 1.5px solid #95a5bc;
  border-radius: 5px; color: white; background: white;
}
.task-check:hover { border-color: var(--color); box-shadow: 0 0 0 3px var(--tint); }
.task-check[aria-checked=true] { background: #198669; border-color: #198669; }
.task-check svg { width: 13px; height: 13px; stroke-width: 3; }
.notes:not(.outline) .topic[data-role=quote]:not(.root, .main) .label {
  color: var(--ink); background: #fffcf1; border-left: 4px solid var(--ring); text-align: left; padding-inline: 13px;
}
.notes:not(.outline) .topic[data-role=quote]:not(.root, .main) .label span { -webkit-line-clamp: 10; text-wrap: wrap; }
.notes .topic[data-role=reflection] .label span { color: #176953; }
.ideas .topic[data-role=shortlist] .label { box-shadow: inset 0 0 0 1px var(--ring); }
.main .label:hover { background-color: color-mix(in srgb, var(--color) 23%, white); }
.viewport:not(.outline) .line .label { background: transparent; border: 0; border-radius: 7px; }
.viewport:not(.outline) .line:is(:hover, .selected) .label { background: color-mix(in srgb, var(--color) 9%, transparent); color: var(--ink); }
.topic.editing .topic-input { border-color: var(--color); outline-color: var(--tint); }
.topic.selected .label, .topic.target .label { outline: 2px solid var(--ring); outline-offset: 3px; }
.topic.root.selected .label { outline-color: color-mix(in srgb, var(--color) 34%, white); }
.topic.line.selected .label { outline-offset: 0; }
.topic.target .label { outline-width: 3px; outline-color: #f08732; }
.topic.editing { z-index: 4; }
.viewport.sizing, .viewport.sizing * { cursor: nwse-resize !important; }
.topic.receiving { z-index: 5; border-radius: 10px; outline: 3px dashed #6346d5; outline-offset: 5px; box-shadow: 0 0 0 10px #8e74ea30; }
.topic.receiving::after { content: '松开添加媒体'; position: absolute; left: 50%; bottom: calc(100% + 12px); transform: translateX(-50%); pointer-events: none; padding: 6px 11px; font-size: 12px; font-weight: 500; color: white; background: #6043bf; border-radius: 7px; white-space: nowrap; }
.outline .topic.receiving::after { bottom: auto; right: 8px; left: auto; transform: none; }
.topic.moving { opacity: .48; }
.ghost { position: fixed; z-index: 8; pointer-events: none; padding: 9px 14px; border-radius: 8px; color: #fff; background: #28283eee; font-size: 12px; }
.fold, .insert {
  position: absolute; display: grid; place-items: center; z-index: 1; width: 21px; height: 21px;
  border: 1px solid var(--ring); border-radius: 50%; color: var(--ink); background: white; line-height: 1;
}
.fold { opacity: 0; }
.fold span { width: 9px; height: 1.5px; background: currentColor; border-radius: 2px; }
.fold::before, .insert::before { content: ''; position: absolute; inset: -6px; border-radius: inherit; }
.topic:hover .fold, .fold.closed, .topic.selected:not(.root) .fold, .outline .fold { opacity: 1; }
.fold.closed { font-size: 11px; font-weight: 600; min-width: 21px; width: auto; padding-inline: 5px; border-radius: 12px; }
.right :is(.fold, .insert) { right: -26px; }
.left :is(.fold, .insert) { left: -26px; }
.down :is(.fold, .insert) { bottom: -26px; }
.viewport:not(.outline) .line .fold { bottom: -10px; }
.insert { color: white; background: color-mix(in srgb, var(--color) 85%, #20234a); border-color: white; box-shadow: 0 2px 5px #272f5126; }
.insert svg { width: 15px; height: 15px; stroke-width: 2.3; }
.viewport:not(.outline) .topic:has(.fold) .insert { right: -10px; top: -11px; bottom: auto; }
.viewport:not(.outline) .left:has(.fold) .insert { left: -10px; right: auto; }
.viewport:not(.outline) .root:has(.fold):not(:hover) .insert { opacity: 0; }
.fold:hover, .insert:hover { scale: 1.1; }
.zoom-bar { position: absolute; left: 20px; bottom: 18px; display: flex; gap: 2px; align-items: center; padding: 4px; border: 1px solid #e4e5ed; border-radius: 10px; background: white; box-shadow: 0 3px 14px #3238590a; cursor: default; }
.zoom-bar i { height: 16px; width: 1px; margin: 0 4px; background: #e6e6ef; }
.zoom-bar button { border: none; display: grid; place-items: center; border-radius: 6px; background: transparent; color: #505971; height: 30px; width: 30px; font-size: 18px; }
.zoom-bar .ratio { width: 44px; font-size: 12px; font-variant-numeric: tabular-nums; }
.zoom-bar button:hover { color: #6449c8; background: #f4f2fd; }
.outline { cursor: default; touch-action: auto; overflow: auto; background: #f8f9fc; padding: 90px 16px 76px; scroll-padding-block: 100px 80px; }
.outline .surface { width: min(100%, 850px); min-height: 100%; margin: 0 auto; background: white; padding: 28px; border-radius: 14px; border: 1px solid #e5e7f0; }
.outline .topic { position: relative; justify-content: flex-start; min-height: 42px; min-width: 190px; padding: 0 28px; text-align: left; }
.outline .topic:has(.node-player) { flex-wrap: wrap; row-gap: 5px; padding-block: 7px; }
.outline .topic.root { margin-bottom: 12px; }
.outline .topic .label { justify-content: flex-start; width: auto; height: auto; padding: 7px 9px; background: none; color: #31364c; border-radius: 6px; box-shadow: none; border: 0; }
.outline .label span { display: block; }
.outline .topic.selected .label, .outline .topic .label:hover { background: var(--tint); color: var(--ink); outline: none; }
.outline .fold { left: 0; right: auto; top: auto; bottom: auto; opacity: 1; border-color: #e5e7f0; }
.outline .insert { top: auto; bottom: auto; left: auto; right: 0; }
.outline .topic:not(:has(.fold))::before { content: ''; position: absolute; left: 9px; height: 5px; width: 5px; background: var(--color); border-radius: 50%; }
@container editor (max-width: 1000px) {
  .outline:is(.ideas,.notes,.plan) { padding-bottom: 145px; scroll-padding-bottom: 145px; }
}
@media(max-width: 700px) {
  .zoom-bar { bottom: 12px; left: 12px; }
  .outline { padding: 110px 8px 76px; }
  .outline .surface { padding: 15px; }
}
</style>
