<template>
  <section ref="frame" class="node-player" :class="[kind, { full, idle }]" tabindex="-1" :aria-label="label + '播放器'"
    :style="{ '--player-height': size.height + 'px', '--player-width': size.width + 'px' }"
    @pointermove="showControls" @keydown.stop="keyDown" @dblclick.stop @click.stop @contextmenu.prevent.stop
    @wheel="guardWheel">
    <component :is="kind" v-if="url" :key="url" ref="player" :src="url" :muted="muted" preload="metadata"
      playsinline disablepictureinpicture @loadedmetadata="loaded" @durationchange="updateDuration"
      @timeupdate="updateTime" @play="playing = true" @pause="playing = false" @ended="playing = false"
      @click="toggle" @error="failed = true"/>
    <div class="caption">
      <AppIcon :name="kind"/>
      <span :title="track.name">{{ track.name }}</span>
      <template v-if="tracks.length > 1">
        <button :aria-label="'上一段' + label" @click="change(-1)"><AppIcon name="back"/></button>
        <small>{{ index + 1 }}/{{ tracks.length }}</small>
        <button class="next" :aria-label="'下一段' + label" @click="change(1)"><AppIcon name="back"/></button>
      </template>
    </div>
    <div v-if="failed" class="failure" role="alert">无法播放，请检查文件或编码</div>
    <div v-if="!failed || full" class="bar">
      <button class="toggle" :disabled="!url || failed" :aria-label="(playing ? '暂停' : '播放') + label"
        :title="!url ? '正在载入…' : playing ? '暂停' : '播放'" @click="toggle">
        <AppIcon :name="playing ? 'pause' : 'play'"/>
      </button>
      <input type="range" min="0" :max="duration || 1" step="0.01" :disabled="!duration || !url || failed"
        :value="elapsed" :aria-label="label + '播放进度'" :aria-valuetext="clock(elapsed) + ' / ' + clock(duration)"
        :style="{ '--progress': (duration ? elapsed / duration * 100 : 0) + '%' }" @input="seek"/>
      <span class="time">{{ clock(elapsed) }} / {{ duration ? clock(duration) : '--:--' }}</span>
      <button :title="muted ? '取消静音' : '静音'" :aria-label="muted ? '取消静音' : '静音'" @click="muted = !muted">
        <AppIcon :name="muted ? 'muted' : 'speaker'"/>
      </button>
      <button v-if="kind === 'video'" class="fullscreen" :title="full ? '退出全屏 (Esc)' : '全屏播放'"
        :aria-label="full ? '退出全屏' : '全屏播放'" @click="toggleFullscreen">
        <AppIcon :name="full ? 'restore' : 'fullscreen'"/>
      </button>
    </div>
    <span v-if="screenError" class="screen-error" role="alert">无法进入全屏，请重试</span>
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { PLAYER_SIZE } from '../utils/mapLayout'
import type { MediaItem } from '../utils/media'
import { useMediaSource } from '../utils/useMediaSource'
import AppIcon from './AppIcon.vue'

const props = defineProps<{ kind: 'audio' | 'video', tracks: MediaItem[] }>()
const label = computed(() => props.kind === 'video' ? '视频' : '音频')
const size = computed(() => PLAYER_SIZE[props.kind])
const frame = ref<HTMLElement>()
const player = ref<HTMLMediaElement>()
const chosen = ref('')
const index = computed(() => Math.max(0, props.tracks.findIndex(item => item.path === chosen.value)))
const track = computed(() => props.tracks[index.value])
const playing = ref(false)
const muted = ref(false)
const elapsed = ref(0)
const duration = ref(0)
const full = ref(false)
const screenError = ref(false)
const idle = ref(false)
let hideTimer: ReturnType<typeof setTimeout> | undefined
const keepLoaded = computed(() => playing.value || full.value)
const { url, failed } = useMediaSource(() => track.value, frame, keepLoaded)

function change(delta: number) {
  const n = props.tracks.length
  chosen.value = props.tracks[(index.value + delta + n) % n].path
}
watch(() => track.value.path, () => {
  player.value?.pause()
  playing.value = false
  elapsed.value = duration.value = 0
})
onBeforeUnmount(() => {
  clearTimeout(hideTimer)
  player.value?.pause()
  if (full.value) window.chrome?.webview?.postMessage('video-windowed')
})

function clock(seconds: number) {
  const minutes = Math.floor(seconds / 60)
  return minutes + ':' + String(Math.floor(seconds % 60)).padStart(2, '0')
}
function updateDuration() {
  const el = player.value
  if (!el) return
  const end = el.seekable.length ? el.seekable.end(el.seekable.length - 1) : 0
  duration.value = Number.isFinite(el.duration) ? el.duration : Number.isFinite(end) ? end : 0
}
function loaded() {
  updateDuration()
  // Paused clips can be unloaded when the node leaves the viewport.
  if (player.value && elapsed.value > 0 && elapsed.value < duration.value) player.value.currentTime = elapsed.value
}
function updateTime() {
  const el = player.value
  if (el && !el.seeking) elapsed.value = el.currentTime
}
function seek(event: Event) {
  const el = player.value
  if (!el || !duration.value) return
  elapsed.value = (event.target as HTMLInputElement).valueAsNumber
  el.currentTime = elapsed.value
}
async function toggle() {
  const el = player.value
  if (!el) return
  if (!el.paused) { el.pause(); return }
  try { await el.play() }
  catch (error) {
    if (player.value === el && (error as Error).name !== 'AbortError') failed.value = true
  }
}

function showControls() {
  clearTimeout(hideTimer)
  idle.value = false
  if (full.value && playing.value) hideTimer = setTimeout(() => { idle.value = true }, 2500)
}
watch([full, playing], showControls)

function toggleFullscreen() {
  const panel = frame.value
  if (!panel) return
  screenError.value = false
  if (full.value) {
    panel.hidePopover()
    panel.removeAttribute('popover')
  } else {
    // The top layer escapes the map's pan/zoom transform without detaching
    // the video. WinForms controls the actual display and window bounds.
    panel.setAttribute('popover', 'manual')
    try { panel.showPopover() }
    catch {
      panel.removeAttribute('popover')
      screenError.value = true
      return
    }
  }
  full.value = !full.value
  window.chrome?.webview?.postMessage(full.value ? 'video-fullscreen' : 'video-windowed')
  panel.focus({ preventScroll: true })
}
function guardWheel(event: WheelEvent) {
  if (full.value) { event.stopPropagation(); event.preventDefault() }
}
function keyDown(event: KeyboardEvent) {
  showControls()
  if (event.key === 'Escape' && full.value) {
    event.preventDefault()
    toggleFullscreen()
  } else if (event.key === 'Tab' && full.value) {
    event.preventDefault()
    const controls = Array.from(frame.value!.querySelectorAll<HTMLElement>('button:enabled,input:enabled'))
    const at = controls.indexOf(document.activeElement as HTMLElement)
    const next = event.shiftKey ? (at <= 0 ? controls.length - 1 : at - 1) : (at + 1) % controls.length
    controls[next]?.focus()
  } else if (event.key === ' ' && !(event.target instanceof HTMLButtonElement)) {
    event.preventDefault()
    void toggle()
  }
}
</script>

<style scoped>
.node-player {
  position: relative; flex: none; width: min(100%, var(--player-width)); height: var(--player-height);
  display: flex; flex-direction: column; justify-content: space-between; overflow: hidden;
  font-size: 12px; font-weight: 500; line-height: 1.25; text-align: left; font-variant-numeric: tabular-nums;
  border-radius: 8px; cursor: default; outline: none;
  --rail: #dadce8; --accent: #7253d5;
}
.audio { background: #f6f6fc; color: #40445a; box-shadow: inset 0 0 0 1px #2520440e; }
.video { background: #11121a; color: white; --rail: #ffffff55; --accent: #b9aaff; }
video { position: absolute; inset: 0; height: 100%; width: 100%; object-fit: contain; cursor: pointer; }
audio { display: none; }
.caption, .bar { position: relative; display: flex; align-items: center; padding-inline: 6px; gap: 4px; }
.caption { height: 26px; padding-left: 10px; gap: 5px; }
.caption > svg { flex: none; height: 14px; width: 14px; color: var(--accent); }
.caption span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; flex: 1; }
.caption small { font-size: 11px; }
.caption button { width: 18px; height: 20px; }
.next svg { transform: rotate(180deg); }
.bar { height: 32px; padding-bottom: 4px; }
.video .caption { padding-top: 2px; height: 32px; background: linear-gradient(#060610bc, transparent); }
.video .bar { padding-top: 8px; height: 42px; background: linear-gradient(transparent, #05050ae0); }
button { width: 23px; height: 24px; border: none; border-radius: 5px; flex: none; display: grid; place-items: center; background: transparent; color: inherit; }
button:hover:enabled { background: #8f89c533; }
button svg { width: 16px; height: 16px; }
.toggle { border-radius: 50%; width: 24px; }
.audio .toggle { background: #7253d5; color: white; }
.audio .toggle:hover:enabled { background: #573bb2; }
.toggle svg { fill: currentColor; stroke-width: 2.8; width: 15px; height: 15px; }
.time { flex: none; white-space: nowrap; font-size: 10px; margin-left: 3px; }
input { appearance: none; cursor: pointer; flex: 1; min-width: 18px; height: 22px; background: transparent; touch-action: none; }
input:disabled { cursor: default; }
input::-webkit-slider-runnable-track { border-radius: 4px; height: 4px; background: linear-gradient(to right, var(--accent) var(--progress), var(--rail) var(--progress)); }
input::-webkit-slider-thumb { appearance: none; margin-top: -3px; height: 10px; width: 10px; border-radius: 50%; background: var(--accent); }
input:enabled:hover::-webkit-slider-thumb { box-shadow: 0 0 0 3px #9180d751; }
.failure, .screen-error { position: relative; text-align: center; font-size: 12px; padding: 6px; }
.screen-error { position: absolute; inset: 40% 0 auto; background: #121427c9; }
.node-player.full { position: fixed; inset: 0; width: 100vw; height: 100vh; margin: 0; border: 0; border-radius: 0; --accent: #bcadff; }
.full .caption, .full .bar { height: 70px; gap: 12px; padding-inline: 20px; font-size: 16px; }
.full button { width: 40px; height: 40px; }
.full button svg { width: 24px; height: 24px; }
.full .time, .full small { font-size: 14px; }
.full .caption, .full .bar { transition: opacity .2s; }
.full.idle .caption:not(:hover), .full.idle .bar:not(:hover) { opacity: 0; }
.full.idle video { cursor: none; }
</style>
