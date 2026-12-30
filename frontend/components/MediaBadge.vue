<template>
  <div class="attachments" :class="{ outline }" @pointerdown.stop>
    <div v-if="cover && imageSize" class="picture" :class="{ resizing, selected }"
      :style="outline ? undefined : { width: imageSize.displayWidth + 'px', height: imageSize.displayHeight + 'px' }">
      <button class="photo" :title="cover.name + ' · 双击查看大图'" :aria-label="'查看图片 ' + cover.name"
        tabindex="-1" @click.stop="$emit('select')" @dblclick.prevent.stop="$emit('view', imageIndex)"
        @keydown.enter.prevent.stop="$emit('view', imageIndex)">
        <MediaPreview :item="cover" compact />
      </button>
      <button v-if="!outline" class="resize-handle" title="拖动调整图片大小" aria-label="调整图片大小"
        tabindex="-1" @pointerdown.stop.prevent="$emit('resize', $event)" @click.stop @dblclick.stop>
        <svg width="14" height="14" viewBox="0 0 14 14" fill="none" aria-hidden="true">
          <path d="M3 11 11 3M7.5 11 11 7.5" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/>
        </svg>
      </button>
      <span v-if="resizing" class="size">{{ imageSize.displayWidth }} × {{ imageSize.displayHeight }}</span>
    </div>
    <NodePlayer v-if="tracks.video.length" kind="video" :tracks="tracks.video" @pointerdown="$emit('interact')"/>
    <NodePlayer v-if="tracks.audio.length" kind="audio" :tracks="tracks.audio" @pointerdown="$emit('interact')"/>
    <div class="controls">
      <button v-if="cycle" class="step" aria-label="上一张节点图片" tabindex="-1" @click.stop="change(-1)">‹</button>
      <button class="badge" :title="'管理多媒体 · ' + items.map(item => item.name).join('、')"
        :aria-label="'查看「' + title + '」的多媒体（' + items.length + '）'" tabindex="-1"
        @click.stop="$emit('open', Math.max(imageIndex, 0))">
        <span class="counts">
          <template v-for="kind in kinds" :key="kind">
            <span v-if="tracks[kind].length"><AppIcon :name="kind"/>{{ kind === 'image' && cycle ? position + '/' : '' }}{{ tracks[kind].length }}</span>
          </template>
        </span>
      </button>
      <button v-if="cycle" class="step" aria-label="下一张节点图片" tabindex="-1" @click.stop="change(1)">›</button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { ImageSize, MediaItem } from '../utils/media'
import NodePlayer from './NodePlayer.vue'
import AppIcon from './AppIcon.vue'
import MediaPreview from './MediaPreview.vue'

const props = defineProps<{
  items: MediaItem[], title: string, outline?: boolean, imageIndex: number, imageSize?: ImageSize,
  selected: boolean, resizing: boolean
}>()
const emit = defineEmits<{
  open: [index: number], select: [], interact: [], view: [index: number], cover: [path: string], resize: [event: PointerEvent]
}>()
const kinds = ['image', 'audio', 'video'] as const
const tracks = computed(() => ({
  image: props.items.filter(item => item.type.startsWith('image/')),
  audio: props.items.filter(item => item.type.startsWith('audio/')),
  video: props.items.filter(item => item.type.startsWith('video/')),
}))
const images = computed(() => tracks.value.image)
const cover = computed(() => props.items[props.imageIndex])
const position = computed(() => images.value.indexOf(cover.value) + 1)
const cycle = computed(() => images.value.length > 1 && !props.outline)
function change(step: number) {
  const length = images.value.length
  emit('cover', images.value[(position.value - 1 + step + length) % length].path)
}
</script>

<style scoped>
.attachments { position: absolute; bottom: 5px; left: 6px; right: 6px; display: flex; align-items: center; flex-direction: column; gap: 5px; }
button { display: flex; justify-content: center; align-items: center; background: transparent; border: 0; padding: 0; color: inherit; }
.picture { position: relative; color: #6551cc; }
.photo { width: 100%; height: 100%; border-radius: 6px; overflow: hidden; cursor: zoom-in; }
.picture:hover .photo, .resizing .photo { outline: 2px solid white; box-shadow: 0 0 0 3px #7354da; }
.resize-handle { position: absolute; right: -4px; bottom: -4px; width: 18px; height: 18px; border: 1.5px solid #fff; border-radius: 5px; background: #6448ca; color: white; box-shadow: 0 1px 5px #28234840; cursor: nwse-resize; touch-action: none; opacity: 0; }
.picture:hover .resize-handle, .resizing .resize-handle, .selected .resize-handle { opacity: 1; }
.size { position: absolute; top: 5px; left: 50%; transform: translateX(-50%); white-space: nowrap; padding: 3px 6px; border-radius: 4px; background: #161225bf; color: white; font-size: 11px; pointer-events: none; }
.controls, .counts, .counts span { display: flex; align-items: center; justify-content: center; }
.controls { gap: 3px; height: 22px; color: color-mix(in srgb, var(--color) 74%, #151928); }
.controls button { height: 100%; background: color-mix(in srgb, var(--color) 9%, white); border-radius: 6px; }
.controls button:hover { background: white; box-shadow: 0 0 0 1px var(--color); }
.step { width: 21px; font-size: 19px; line-height: 1; }
.counts { gap: 6px; font-size: 11px; font-weight: 600; padding: 0 7px; }
.counts span { gap: 3px; }
.counts svg { width: 14px; height: 14px; }
.attachments.outline { position: relative; flex-direction: row; inset: auto; min-height: 28px; max-width: 100%; flex-wrap: wrap; margin-left: 6px; }
.outline .picture { width: 36px; height: 28px; }
</style>
