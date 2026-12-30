<template>
  <dialog ref="dialog" aria-labelledby="media-title" :class="{ populated: current && !dropped, quick: !!dropped }" :aria-busy="!!pending"
    @cancel.prevent="close" @click.self="close" @keydown.stop>
    <div v-if="dropped" id="media-title" role="status">正在添加 {{ dropped.length }} 个文件…</div>
    <div v-else class="content">
      <header>
        <AppIcon name="media"/>
        <div><h2 id="media-title">主题多媒体</h2><p :title="title">{{ title }}</p></div>
        <small>{{ items.length }} / {{ MAX_MEDIA_PER_NODE }}</small>
        <button aria-label="关闭多媒体" title="关闭 (Esc)" :disabled="!!pending" @click="close"><AppIcon name="close"/></button>
      </header>
      <div v-if="current" class="gallery">
        <MediaPreview :key="current.path" :item="current" :class="{ picture: isImage }"
          :title="isImage ? '双击查看大图' : undefined" @dblclick.stop="isImage && emit('view', index)"/>
        <div class="files">
          <div v-for="(item, i) in items" :key="item.path" class="row" :class="{ active: i === index }">
            <button class="file" :title="item.name" :aria-pressed="i === index" @click="index = i">
              <AppIcon :name="item.type.startsWith('image/') ? 'image' : item.type.startsWith('audio/') ? 'audio' : 'video'"/>
              <span><strong>{{ item.name }}</strong><small>{{ sizeLabel(item.size) }}</small></span>
            </button>
            <button class="remove" :aria-label="'移除 ' + item.name" title="从主题中移除" :disabled="!!pending" @click="remove(i)">
              <AppIcon name="delete"/>
            </button>
          </div>
        </div>
      </div>
      <div v-else class="empty">
        <AppIcon name="image"/>
        <strong>为主题添加图片、音频或视频</strong>
        <p>也可以直接拖放文件到主题，或按 <kbd>Ctrl + V</kbd> 粘贴图片</p>
      </div>
      <div v-if="error" role="alert">{{ error }}</div>
      <footer>
        <p>PNG · JPG · GIF · WebP · MP3 · WAV · MP4 · WebM<br>单个文件最大 {{ sizeLabel(MAX_MEDIA_BYTES) }}</p>
        <input ref="picker" type="file" aria-label="选择多媒体文件" :accept="MEDIA_ACCEPT" multiple hidden @change="pick">
        <button class="add" :disabled="!!pending || items.length >= MAX_MEDIA_PER_NODE" @click="picker?.click()">
          <AppIcon name="plus"/>{{ pending ? '正在添加…' : '添加文件' }}
        </button>
      </footer>
    </div>
  </dialog>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref, shallowRef } from 'vue'
import { MEDIA_ACCEPT, MAX_MEDIA_BYTES, MAX_MEDIA_PER_NODE, uploadMedia, type MediaItem } from '../utils/media'
import AppIcon from './AppIcon.vue'
import MediaPreview from './MediaPreview.vue'

const props = defineProps<{ title: string, items: MediaItem[], start: number, dropped?: File[] }>()
const emit = defineEmits<{ close: [message?: string], view: [index: number], change: [items: MediaItem[]] }>()
const dialog = ref<HTMLDialogElement>()
const picker = ref<HTMLInputElement>()
const index = ref(props.start)
const current = computed(() => props.items[index.value])
const isImage = computed(() => current.value?.type.startsWith('image/'))
const pending = shallowRef<Promise<boolean>>()
const error = ref('')
onMounted(async () => {
  dialog.value?.showModal()
  if (!props.dropped) return
  const before = props.items.length
  add(props.dropped)
  await pending.value
  await nextTick()
  const added = props.items.length - before
  const message = added ? '已添加 ' + added + ' 个文件。' : ''
  dialog.value?.close()
  emit('close', (message + error.value) || '这些文件已在此主题中。')
})

function sizeLabel(bytes: number) {
  if (bytes < 1024) return bytes + ' B'
  if (bytes < 1024 ** 2) return Math.ceil(bytes / 1024) + ' KB'
  return Number((bytes / 1024 ** 2).toFixed(1)) + ' MB'
}
function close() {
  if (pending.value) return
  dialog.value?.close()
  emit('close')
}
function remove(i: number) {
  error.value = ''
  const items = props.items.filter((_, at) => at !== i)
  if (i < index.value || index.value >= items.length) index.value = Math.max(0, index.value - 1)
  emit('change', items)
}
function pick() {
  if (!picker.value) return
  add(Array.from(picker.value.files || []))
  picker.value.value = ''
}
function add(files: File[]) {
  if (pending.value || !files.length) return
  error.value = ''
  if (props.items.length + files.length > MAX_MEDIA_PER_NODE) {
    error.value = '每个主题最多添加 ' + MAX_MEDIA_PER_NODE + ' 个文件。'
    return
  }
  pending.value = upload(files).finally(() => { pending.value = undefined })
}
async function upload(files: File[]) {
  // Read sequentially to bound memory and commit the batch as one undo step.
  const items = [...props.items]
  let selected = index.value
  for (const file of files) {
    try {
      if (file.size > MAX_MEDIA_BYTES) throw new Error('超过 ' + sizeLabel(MAX_MEDIA_BYTES) + '，请选择更小的文件。')
      const item = await uploadMedia(file)
      const existing = items.findIndex(other => other.path === item.path)
      if (existing < 0) items.push(item)
      selected = existing < 0 ? items.length - 1 : existing
    } catch (cause) {
      if (!error.value) error.value = '无法添加「' + file.name + '」。' + (cause instanceof Error ? cause.message : '请稍后重试。')
      else error.value = '有多个文件无法添加，请检查文件格式和大小。'
    }
  }
  index.value = selected
  if (items.length !== props.items.length) emit('change', items)
  return !error.value
}
defineExpose({ add, finish: () => pending.value ?? Promise.resolve(!error.value) })
</script>

<style scoped>
dialog { margin: auto; width: min(490px,94vw); max-height: 94vh; padding: 0; border: none; border-radius: 17px; box-shadow: 0 20px 80px #19133142; color: #31354b; }
dialog.quick { margin: auto auto 68px; width: max-content; padding: 10px 18px; border-radius: 10px; background: #31354b; color: white; font-size: 13px; animation: appear .14s .16s both; }
dialog.quick::backdrop { background: transparent; }
@keyframes appear { from { opacity: 0; } to { opacity: 1; } }
.picture { cursor: zoom-in; }
dialog.populated { width: min(890px,94vw); }
dialog::backdrop { background: #21233863; }
header, footer, button, .row { display: flex; align-items: center; }
header, footer { padding: 16px 20px; gap: 14px; }
header { border-bottom: 1px solid #edeef4; }
header > svg { padding: 9px; width: 40px; height: 40px; color: #7250d5; background: #f1efff; border-radius: 11px; }
header div { min-width: 0; flex: 1; }
h2 { font-size: 16px; font-weight: 650; }
p, small { color: #81869b; font-size: 12px; line-height: 1.65; }
header p, strong { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
button { color: #656b81; justify-content: center; border: 0; background: transparent; padding: 7px; border-radius: 7px; }
button:enabled:hover { background: #f2f3f8; }
.empty { display: grid; justify-items: center; gap: 8px; padding: 36px 10px; font-size: 14px; }
.empty svg { width: 56px; height: 56px; padding: 14px; border-radius: 18px; color: #7757d7; background: #f0edff; margin-bottom: 7px; }
kbd { background: #f5f5f8; border: 1px solid #e9eaf0; padding: 1px 4px; font: inherit; border-radius: 4px; }
.gallery { display: grid; grid-template-columns: minmax(0,1fr) min(250px,35%); grid-template-rows: minmax(0,1fr); height: min(54vh,460px); }
.files { overflow: auto; padding: 10px; }
.row { border-radius: 9px; padding-right: 4px; }
.row:hover { background: #f7f8fb; }
.active { background: #f2efff; }
.file { min-width: 0; flex: 1; gap: 9px; text-align: left; padding: 9px; }
.file span { min-width: 0; flex: 1; }
.file strong { display: block; font-size: 12px; font-weight: 600; }
.file small { font-size: 11px; }
.active .file { color: #6648c2; }
.remove { color: #898ca1; }
.remove svg { width: 15px; height: 15px; }
.remove:enabled:hover { color: #c73b50; background: #ffeded; }
[role=alert] { font-size: 12px; padding: 10px 20px; color: #ae394d; overflow-wrap: anywhere; background: #fff3f5; }
footer { border-top: 1px solid #edeef4; justify-content: space-between; }
footer p { font-size: 11px; }
.add { gap: 5px; padding: 9px 15px; white-space: nowrap; color: white; background: #7052d3; }
.add:enabled:hover { background: #5f42c1; }
</style>
