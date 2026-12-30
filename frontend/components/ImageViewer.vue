<template>
  <dialog ref="dialog" class="image-viewer" aria-label="图片查看器" @cancel.prevent="close" @click.self="close"
    @keydown.stop="handleKey" @wheel.stop.prevent="wheel" @pointerdown.stop @paste.stop.prevent
    @dragover.stop.prevent @drop.stop.prevent @contextmenu.stop.prevent>
    <header @click.self="close">
      <AppIcon name="image"/>
      <div aria-live="polite">
        <h2 :title="current?.name">{{ current?.name || '图片查看器' }}</h2>
        <small v-if="width">{{ width }} × {{ height }} 像素</small>
      </div>
      <span v-if="images.length > 1" class="counter">{{ index + 1 }} / {{ images.length }}</span>
      <button aria-label="关闭大图" title="关闭大图 (Esc)" @click="close"><AppIcon name="close"/></button>
    </header>
    <div ref="stage" class="stage" @click.self="close">
      <p v-if="failed || !current" role="alert">无法打开图片，请检查文件是否完整。</p>
      <p v-else-if="!width" role="status">正在载入图片…</p>
      <img v-if="url && !failed" :key="url" :src="url" :alt="current?.name" draggable="false"
        :class="{ dragging: drag }" :style="{ visibility: width ? 'visible' : 'hidden',
          transform: 'translate(-50%, -50%) translate(' + x + 'px,' + y + 'px) scale(' + scale + ')' }"
        @load="loaded" @error="failed = true" @pointerdown.prevent="startDrag" @pointermove="move"
        @lostpointercapture="drag = null" @dblclick="reset(!fitted)" />
      <template v-if="images.length > 1">
        <button class="previous" aria-label="上一张" title="上一张 (←)" @click="step(-1)"><AppIcon name="down"/></button>
        <button class="next" aria-label="下一张" title="下一张 (→)" @click="step(1)"><AppIcon name="down"/></button>
      </template>
    </div>
    <footer @click.self="close">
      <div v-if="width" role="group" aria-label="图片缩放">
        <button aria-label="缩小" title="缩小 (-)" :disabled="scale <= minimum" @click="zoom(0.8)">−</button>
        <output>{{ Math.round(scale * 1000) / 10 }}%</output>
        <button aria-label="放大" title="放大 (+)" :disabled="scale >= maximum" @click="zoom(1.25)"><AppIcon name="plus"/></button>
        <i/>
        <button aria-label="原图" title="原始大小 (1)" :aria-pressed="!fitted && scale === 1" @click="reset(false)">原图</button>
        <button aria-label="适应窗口" title="适应窗口 (0)" :aria-pressed="fitted" @click="reset(true)"><AppIcon name="fit"/>适应窗口</button>
      </div>
    </footer>
  </dialog>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { MediaItem } from '../utils/media'
import { useMediaSource } from '../utils/useMediaSource'
import AppIcon from './AppIcon.vue'

const props = defineProps<{ items: MediaItem[], start: number }>()
const emit = defineEmits<{ close: [] }>()
const images = computed(() => props.items.filter(item => item.type.startsWith('image/')))
const index = ref(Math.max(0, images.value.indexOf(props.items[props.start])))
const current = computed(() => images.value[index.value])
const dialog = ref<HTMLDialogElement>()
const stage = ref<HTMLElement>()
const { url, failed } = useMediaSource(() => current.value)
const width = ref(0), height = ref(0)
const x = ref(0), y = ref(0), scale = ref(1)
const fitted = ref(true)
const fitScale = ref(1)
const minimum = computed(() => Math.min(0.1, fitScale.value / 2))
const maximum = computed(() => Math.max(8, fitScale.value * 2))
const drag = ref<{ id: number, x: number, y: number } | null>(null)

onMounted(() => {
  dialog.value!.showModal()
  window.addEventListener('resize', resize)
})
watch(current, () => {
  drag.value = null
  width.value = height.value = 0
})
onBeforeUnmount(() => window.removeEventListener('resize', resize))

function close() {
  dialog.value?.close()
  emit('close')
}
function step(delta: number) {
  const count = images.value.length
  if (count > 1) index.value = (index.value + delta + count) % count
}
function loaded(event: Event) {
  const image = event.target as HTMLImageElement
  width.value = image.naturalWidth
  height.value = image.naturalHeight
  fitted.value = true
  resize()
}
function resize() {
  const el = stage.value
  if (!el || !width.value) return
  const margin = images.value.length > 1 ? 144 : 48
  fitScale.value = Math.min(Math.max(1, el.clientWidth - margin) / width.value, Math.max(1, el.clientHeight - 12) / height.value)
  if (fitted.value) reset(true)
  else zoom(1)
}
function reset(fit: boolean) {
  fitted.value = fit
  scale.value = fit ? fitScale.value : 1
  x.value = y.value = 0
}
function pan(dx: number, dy: number) {
  const el = stage.value!
  // Leave a visible part of the picture within reach even after a long drag.
  const limit = (offset: number, pixels: number, viewport: number) => {
    const bound = viewport / 4 + Math.max(0, pixels * scale.value - viewport) / 2
    return Math.max(-bound, Math.min(bound, offset))
  }
  x.value = limit(dx, width.value, el.clientWidth)
  y.value = limit(dy, height.value, el.clientHeight)
}
function zoom(factor: number, px = 0, py = 0) {
  if (!width.value) return
  const next = Math.max(minimum.value, Math.min(maximum.value, scale.value * factor))
  const ratio = next / scale.value
  scale.value = next
  fitted.value = false
  pan(px + (x.value - px) * ratio, py + (y.value - py) * ratio)
}
function wheel(event: WheelEvent) {
  if (!event.deltaY || drag.value) return
  const box = stage.value!.getBoundingClientRect()
  zoom(event.deltaY < 0 ? 1.2 : 1 / 1.2, event.clientX - box.left - box.width / 2, event.clientY - box.top - box.height / 2)
}
function startDrag(event: PointerEvent) {
  if (event.button || !event.isPrimary) return
  const image = event.currentTarget as HTMLImageElement
  image.setPointerCapture(event.pointerId)
  drag.value = { id: event.pointerId, x: event.clientX - x.value, y: event.clientY - y.value }
}
function move(event: PointerEvent) {
  if (event.pointerId !== drag.value?.id) return
  pan(event.clientX - drag.value.x, event.clientY - drag.value.y)
}
function handleKey(event: KeyboardEvent) {
  switch (event.key) {
    case 'Escape': close(); break
    case 'ArrowLeft': step(-1); break
    case 'ArrowRight': step(1); break
    case '+': case '=': zoom(1.25); break
    case '-': zoom(0.8); break
    case '1': reset(false); break
    case '0': reset(true); break
    default: return
  }
  event.preventDefault()
}
</script>

<style scoped>
.image-viewer { position: fixed; inset: 0; margin: 0; padding: 0; border: none; width: 100vw; height: 100vh; max-width: none; max-height: none; color: #f5f6ff; background: #14151e; user-select: none; overflow: hidden; font-variant-numeric: tabular-nums; }
.image-viewer[open] { display: grid; grid-template-rows: 66px minmax(0,1fr) 80px; }
.image-viewer::backdrop { background: #14151e; }
header, footer, footer div, button { display: flex; align-items: center; }
header { padding: 0 22px; gap: 12px; }
header > svg { color: #c1b1ff; }
header div { min-width: 0; flex: 1; }
h2 { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 14px; font-weight: 600; }
small, .counter, p { font-size: 12px; color: #a9adc3; line-height: 1.6; }
.counter { padding: 3px 11px; border: 1px solid #ffffff1c; border-radius: 22px; }
button { border: 0; padding: 0 11px; height: 36px; gap: 6px; background: transparent; color: inherit; border-radius: 9px; font-size: 13px; }
button:hover:enabled { background: #ffffff1e; }
button[aria-pressed=true] { background: #7561d74d; color: #d9d1ff; }
.stage { position: relative; overflow: hidden; display: grid; place-items: center; }
.stage p { pointer-events: none; }
img { position: absolute; top: 50%; left: 50%; cursor: grab; touch-action: none; }
img.dragging { cursor: grabbing; }
.stage button { position: absolute; top: 50%; transform: translateY(-50%); height: 42px; padding: 0 12px; border-radius: 50%; background: #31323fe0; box-shadow: 0 2px 10px #0002; }
.stage button:hover { background: #555571; }
.previous { left: 18px; }
.previous svg { transform: rotate(90deg); }
.next { right: 18px; }
.next svg { transform: rotate(-90deg); }
footer { justify-content: center; }
footer div { padding: 5px; gap: 2px; background: #292a38; border: 1px solid #ffffff12; border-radius: 14px; box-shadow: 0 6px 24px #0002; }
footer button:first-child { font-size: 22px; padding: 0 13px; }
output { text-align: center; min-width: 60px; font-size: 13px; }
i { height: 20px; width: 1px; background: #ffffff24; margin: 0 6px; }
</style>
