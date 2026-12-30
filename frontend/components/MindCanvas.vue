<template>
  <div ref="viewport" class="viewport" :class="{ outline, panning, sizing: !!resize }" @wheel="wheel" @lostpointercapture="lostCapture"
    @pointerdown="startPan" @pointermove="pointerMove" @pointerup="pointerEnd" @pointercancel="cancelDrag"
    @contextmenu.self.prevent>
    <div class="surface" @keydown="navigate" :style="outline ? undefined : { width: graph.width + 'px', height: graph.height + 'px',
      transform: 'translate(' + x + 'px,' + y + 'px) scale(' + zoom + ')' }">
      <svg v-if="!outline" class="connections" :width="graph.width" :height="graph.height" fill="none" aria-hidden="true">
        <path v-for="link in graph.links" :key="link.id" :d="link.path" :stroke="branchColor(link.branch)"
          :stroke-width="link.depth === 1 ? 2.8 : 1.9" :opacity="link.depth === 1 ? .93 : .7"/>
      </svg>
      <div v-for="box in graph.nodes" :key="box.node.id" class="topic"
        :class="[box.direction, { root: !box.depth, main: box.depth === 1, selected: box.node.id === selectedId,
          receiving: dropTarget === box.node.id, target: target === box.node.id, moving: dragging === box.node.id, editing: editingId === box.node.id }]"
        :style="position(box)" @dragenter="dragOver($event, box.node.id)" @dragover="dragOver($event, box.node.id)"
        @dragleave="dragLeave($event, box.node.id)" @drop="dropFiles($event, box.node.id)">
        <button v-if="box.node.children.length" class="fold" :class="{ closed: box.node.collapsed }"
          :aria-label="(box.node.collapsed ? '展开 ' : '收起 ') + box.node.content + ' 的子主题'" tabindex="-1"
          @click="$emit('toggle', box.node.id)">{{ box.node.collapsed ? box.node.children.length : '−' }}</button>
        <TopicInput v-if="editingId === box.node.id" ref="inputs" :text="initialText ?? box.node.content" :select-all="initialText === undefined"
          @finish="(text, action) => $emit('finish', text, action)" />
        <button v-else class="label" :aria-pressed="box.node.id === selectedId" :title="box.node.content"
          :data-topic="box.node.id" :tabindex="box.node.id === selectedId ? 0 : -1"
          @pointerdown="startBranch($event, box)" @click="select(box.node.id)" @dblclick="$emit('edit', box.node.id)"
          @contextmenu.prevent.stop="$emit('context', $event, box.node.id)">
          <span>{{ box.node.content }}</span>
        </button>
        <MediaBadge v-if="box.node.media?.length && editingId !== box.node.id" :items="box.node.media"
          :title="box.node.content" :outline="outline" :selected="selectedId === box.node.id" :resizing="resize?.id === box.node.id"
          :image-index="box.imageIndex" :image-size="box.imageSize" @select="selectPhoto(box.node.id)" @interact="$emit('select', box.node.id)"
          @view="$emit('view', box.node.id, $event)" @resize="startResize($event, box)"
          @cover="changeCover(box.node.id, $event)" @open="$emit('media', box.node.id, $event)"
          @contextmenu.prevent.stop="$emit('context', $event, box.node.id)" />
        <button v-if="box.node.id === selectedId && !editingId && !dragging" class="insert" tabindex="-1"
          aria-label="添加子主题" title="添加子主题 (Tab)" @click="$emit('insert')">+</button>
      </div>
    </div>
    <div v-if="dragging" class="ghost" :style="{ left: pointerX + 14 + 'px', top: pointerY + 14 + 'px' }">
      {{ target ? '松开后移为子主题' : '拖到另一个主题上' }}
    </div>
    <div v-if="!outline" class="zoom-bar" @pointerdown.stop>
      <button aria-label="缩小" title="缩小" @click="scale(zoom - .1)">−</button>
      <button class="ratio" title="恢复 100%" @click="scale(1)">{{ Math.round(zoom * 100) }}%</button>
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
import { findNode, themes, type MapTheme, type MindNode } from '../utils/mindmap'
import AppIcon from './AppIcon.vue'
import TopicInput from './TopicInput.vue'
import MediaBadge from './MediaBadge.vue'

const props = defineProps<{
  root: MindNode, selectedId: string, editingId?: string, initialText?: string,
  layout?: MapLayout, theme?: MapTheme, outline?: boolean, blocked?: boolean
}>()
const emit = defineEmits<{
  select: [id: string], edit: [id: string], toggle: [id: string], insert: [],
  finish: [text: string, action: 'confirm' | 'cancel' | 'child' | 'blur'],
  move: [source: string, target: string], context: [event: MouseEvent, id: string]
  media: [id: string, index: number], view: [id: string, index: number]
  files: [id: string, files: File[]], resize: [id: string, path: string, size: ImageSize]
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
const graph = computed(() => layoutMap(props.root, props.layout, covers, resize.value))
const palette = computed(() => themes[props.theme || 'iris'])
const branchColor = (index: number) => palette.value.colors[index % palette.value.colors.length]
const selected = computed(() => graph.value.nodes.find(box => box.node.id === props.selectedId))

function position(box: PlacedNode) {
  const color = { '--color': box.depth ? branchColor(box.branch) : palette.value.root }
  if (props.outline) return { ...color, marginLeft: box.depth * 24 + 'px' }
  return { ...color, '--media-height': box.mediaHeight + 'px', left: box.x + 'px', top: box.y + 'px', width: box.width + 'px', height: box.height + 'px' }
}

function fit(initial = false) {
  const el = viewport.value
  if (!el || props.outline) return
  const { width, height, nodes } = graph.value
  const max = Math.min(el.clientWidth / width, (el.clientHeight - 116) / height, 1.12)
  zoom.value = Math.max(initial ? 0.72 : 0.001, max)
  const center = selected.value || nodes[0]
  x.value = el.clientWidth / 2 - zoom.value * (zoom.value > max ? center.x + center.width / 2 : width / 2)
  y.value = el.clientHeight / 2 + 6 - zoom.value * (zoom.value > max ? center.y + center.height / 2 : height / 2)
}

function scale(value: number, px?: number, py?: number) {
  if (!viewport.value || props.outline) return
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
  y.value += Math.max(0, marginTop - top) - Math.max(0, bottom + 72 - el.clientHeight)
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
  if (props.outline) return
  // Preserve the same anchor for the last frame too, including an Escape rollback.
  const resizing = active ?? ending
  const anchor = previous.nodes.find(item => item.node.id === (resizing ?? props.selectedId)) || previous.nodes[0]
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
  fit(true)
  nextTick(() => reveal())
  let width = viewport.value!.clientWidth, height = viewport.value!.clientHeight
  observer = new ResizeObserver(() => {
    const el = viewport.value
    if (!el || props.outline) return
    x.value += (el.clientWidth - width) / 2
    y.value += (el.clientHeight - height) / 2
    width = el.clientWidth
    height = el.clientHeight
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
.viewport { position: absolute; inset: 0; overflow: hidden; user-select: none; cursor: grab; touch-action: none; }
.viewport.panning { cursor: grabbing; }
.viewport:not(.outline) .surface { position: absolute; transform-origin: top left; }
.connections { position: absolute; inset: 0; pointer-events: none; }
.topic { position: absolute; display: flex; justify-content: center; align-items: center; text-align: center; font-size: 14px; }
.label { display: flex; align-items: center; justify-content: center; width: 100%; height: 100%; outline: none; padding: 0 13px; text-align: inherit; color: #33394c; line-height: 1.4; border: 1px solid color-mix(in srgb, var(--color) 30%, #fff); border-radius: 9px; background: #fff; }
.label span { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 3; overflow: hidden; overflow-wrap: anywhere; white-space: pre-wrap; }
.viewport:not(.outline) .label { padding-bottom: var(--media-height); }
.main { font-size: 15px; font-weight: 600; }
.main .label { border-color: color-mix(in srgb, var(--color) 62%, #fff); background: color-mix(in srgb, var(--color) 13%, #fff); color: color-mix(in srgb, var(--color) 58%, #191831); border-radius: 11px; }
.root { font-size: 18px; font-weight: 700; }
.root .label { background: var(--color); color: white; border: 0; border-radius: 14px; box-shadow: 0 5px 14px color-mix(in srgb, var(--color) 23%, transparent); }
.label:hover { border-color: var(--color); }
.topic.selected .label, .topic.target .label { outline: 2px solid var(--color); outline-offset: 3px; }
.topic.target .label { outline-width: 3px; outline-color: #f08732; }
.topic.editing { z-index: 4; }
.viewport.sizing, .viewport.sizing * { cursor: nwse-resize !important; }
.topic.receiving { z-index: 5; border-radius: 10px; outline: 3px dashed #6346d5; outline-offset: 5px; box-shadow: 0 0 0 10px #8e74ea30; }
.topic.receiving::after { content: '松开添加媒体'; position: absolute; left: 50%; bottom: calc(100% + 12px); transform: translateX(-50%); pointer-events: none; padding: 6px 11px; font-size: 12px; font-weight: 500; color: white; background: #6043bf; border-radius: 7px; white-space: nowrap; }
.outline .topic.receiving::after { bottom: auto; right: 8px; left: auto; transform: none; }
.topic.moving { opacity: .48; }
.ghost { position: fixed; z-index: 8; pointer-events: none; padding: 9px 14px; border-radius: 8px; color: #fff; background: #28283eee; font-size: 12px; }
.fold, .insert { position: absolute; display: grid; place-items: center; width: 22px; height: 22px; border: 1px solid var(--color); border-radius: 50%; color: var(--color); background: white; line-height: 1; font-size: 15px; font-weight: 500; }
.fold { opacity: 0; }
.topic:hover .fold, .fold.closed, .topic.selected .fold { opacity: 1; }
.fold.closed { font-size: 11px; min-width: 22px; width: auto; padding-inline: 4px; border-radius: 12px; }
.right .fold { right: -27px; }
.left .fold { left: -27px; }
.down .fold { bottom: -27px; }
.insert { color: #fff; background: var(--color); font-size: 17px; box-shadow: 0 2px 5px #3f376119; }
.right .insert { right: -27px; }
.left .insert { left: -27px; }
.down .insert { bottom: -27px; }
.viewport:not(.outline) .topic:has(.fold) .insert { left: auto; right: -10px; top: -14px; bottom: auto; }
.fold:hover, .insert:hover { scale: 1.12; }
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
.outline .topic.selected .label, .outline .topic .label:hover { background: color-mix(in srgb,var(--color) 10%,white); color: var(--color); outline: none; }
.outline .fold { left: 0; top: auto; bottom: auto; opacity: 1; border-color: #e5e7f0; }
.outline .insert { top: auto; bottom: auto; left: auto; right: 0; }
.outline .topic:not(:has(.fold))::before { content: ''; position: absolute; left: 9px; height: 5px; width: 5px; background: var(--color); border-radius: 50%; }
@media(max-width: 700px) {
  .zoom-bar { bottom: 12px; left: 12px; }
  .outline { padding: 110px 8px 76px; }
  .outline .surface { padding: 15px; }
}
</style>
