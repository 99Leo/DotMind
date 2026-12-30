<template>
  <div ref="frame" class="preview" :class="{ compact }">
    <template v-if="failed">
      <AppIcon v-if="compact" name="image"/>
      <p v-else role="alert">无法预览该文件，请检查文件是否完整或编码是否受支持。</p>
    </template>
    <template v-else-if="url">
      <img v-if="item.type.startsWith('image/')" :src="url" :alt="compact ? '' : item.name"
        draggable="false" decoding="async" @error="failed = true">
      <video v-else-if="item.type.startsWith('video/')" :src="url" controls preload="metadata" @error="failed = true"/>
      <template v-else>
        <AppIcon name="audio"/>
        <audio :src="url" controls preload="metadata" @error="failed = true"/>
      </template>
    </template>
    <small v-else-if="!compact" role="status">正在载入…</small>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import type { MediaItem } from '../utils/media'
import { useMediaSource } from '../utils/useMediaSource'
import AppIcon from './AppIcon.vue'

const props = defineProps<{ item: MediaItem, compact?: boolean }>()
const frame = ref<HTMLElement>()
const { url, failed } = useMediaSource(() => props.item, props.compact ? frame : undefined)
</script>

<style scoped>
.preview { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 26px; width: 100%; height: 100%; overflow: hidden; color: #797b93; background: #f2f3f9; }
img, video { display: block; width: 100%; height: 100%; object-fit: contain; }
video { background: #171823; }
audio { width: min(420px,90%); }
svg { width: 86px; height: 86px; padding: 20px; border-radius: 24px; background: #e7e2fc; color: #7859d8; }
p { max-width: 280px; line-height: 1.7; text-align: center; }
.compact { background: #e9ebf2; }
.compact img { object-fit: contain; }
.compact svg { width: 20px; height: 20px; padding: 0; }
</style>
