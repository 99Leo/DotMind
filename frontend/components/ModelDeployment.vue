<template>
  <div v-if="deployment.status !== 'idle' && deployment.modelId" class="deploy-status"
    :class="{ compact, active, paused, failed: deployment.status === 'error' }">
    <div class="task-heading" role="status">
      <strong v-if="name">{{ name }}</strong>
      <span>{{ deployment.stage }}</span>
    </div>
    <button v-if="active" class="transfer" type="button" :disabled="!!action || disabled" @click="$emit('toggle')">
      <AppIcon :name="paused ? 'play' : 'pause'"/>{{ action || (paused ? '继续下载' : '暂停下载') }}
    </button>
    <div v-if="active || (deployment.status === 'ready' && deployment.scope === 'model-total')" class="download-progress">
      <div class="progress-heading"><span v-if="!compact">{{ deployment.scope === 'runtime-file' ? '当前运行组件（总大小为估算值）' : deployment.scope === 'model-total' ? '模型文件' : '准备中' }}</span><strong v-if="progressPercent !== null">{{ progressPercent }}%</strong></div>
      <progress v-if="progressPercent !== null" :value="progressPercent" max="100" aria-label="下载进度" />
      <progress v-else-if="isDeploying" aria-label="正在处理，暂时无法计算进度" />
      <div v-if="deployment.scope" class="progress-details"><span>已处理 {{ formatSize(deployment.downloadedBytes || 0) }}<template v-if="deployment.totalBytes"> / {{ deployment.scope === 'runtime-file' ? '约 ' : '' }}{{ formatSize(deployment.totalBytes) }}</template></span><span v-if="isDeploying && deployment.bytesPerSecond && deployment.bytesPerSecond > 0">{{ formatSize(deployment.bytesPerSecond) }}/s</span></div>
      <div v-if="!compact && (deployment.totalFiles != null || deployment.elapsedSeconds != null)" class="progress-details"><span v-if="deployment.totalFiles != null">文件 {{ deployment.completedFiles || 0 }} / {{ deployment.totalFiles }}</span><span v-if="deployment.elapsedSeconds != null">已用时 {{ formatElapsed(deployment.elapsedSeconds) }}</span></div>
      <small v-if="!compact && deployment.currentFiles?.length" class="progress-file">{{ deployment.currentFiles.join('、') }}</small>
    </div>
    <template v-if="!compact">
      <p v-if="paused">已保留当前进度。保持应用运行，随时可以继续下载。</p>
      <p v-else-if="deployment.runtimeDetail && deployment.phase === 'runtime'">{{ deployment.runtimeDetail }}</p>
      <p v-if="deployment.downloadSource">下载源：{{ deployment.downloadSource }}</p>
      <p v-if="deployment.error">{{ deployment.error }}</p>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'

import type { Deployment } from '../utils/modelDownloads'
import AppIcon from './AppIcon.vue'

const props = defineProps<{ deployment: Deployment, name?: string, compact?: boolean, action?: string, disabled?: boolean }>()
defineEmits<{ toggle: [] }>()
const paused = computed(() => props.deployment.status === 'paused')
const isDeploying = computed(() => props.deployment.status === 'running')
const active = computed(() => isDeploying.value || paused.value)
const progressPercent = computed(() => {
  const item = props.deployment
  if (!item.totalBytes || item.totalBytes <= 0 || !item.scope) return null
  const ceiling = item.scope === 'runtime-file' && item.status !== 'ready' ? 99 : 100
  return Math.min(ceiling, Math.max(0, Math.floor((item.downloadedBytes || 0) / item.totalBytes * 100)))
})

function formatSize(bytes: number) {
  if (bytes < 1024) return `${Math.max(0, Math.round(bytes))} B`
  if (bytes < 1024 ** 2) return `${Math.round(bytes / 1024)} KB`
  return bytes >= 1024 ** 3 ? `${(bytes / 1024 ** 3).toFixed(1)} GB` : `${(bytes / 1024 ** 2).toFixed(1)} MB`
}
function formatElapsed(seconds: number) {
  const whole = Math.max(0, Math.floor(seconds))
  return whole >= 60 ? `${Math.floor(whole / 60)} 分 ${whole % 60} 秒` : `${whole} 秒`
}
</script>

<style scoped>
.deploy-status { margin-top: 12px; padding: 10px; border-radius: 8px; background: #f2faf6; color: #598d76; font-size: 11px; }
.deploy-status.active { position: sticky; top: -19px; z-index: 2; display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 0 12px; align-items: center; padding: 10px 14px; color: #524486; background: #f6f4ff; border: 1px solid #e1dbfb; box-shadow: 0 3px 10px #2f21520a; }
.task-heading { display: flex; align-items: center; flex-wrap: wrap; gap: 4px 10px; font-size: 12px; font-weight: 500; }
.task-heading strong { font-size: 13px; }
.transfer { display: inline-flex; align-items: center; justify-content: center; gap: 5px; padding: 7px 12px; color: #fff; background: #6b51ce; font-size: 12px; font-weight: 600; border: 0; border-radius: 7px; }
.transfer:hover:enabled { background: #5639be; }
.transfer svg { width: 14px; height: 14px; stroke-width: 3; fill: currentColor; }
.active .download-progress, .active p { grid-column: 1 / -1; }
.active .progress-heading strong, .active .progress-details, .active .progress-file { color: #6b618e; }
.active .download-progress progress::-webkit-progress-bar { background: #ded9f5; }
.active .download-progress progress::-webkit-progress-value { background: #745adc; }
.active.paused .download-progress progress::-webkit-progress-value { background: #998dbf; }
.active.compact { grid-template-columns: auto minmax(80px, 300px) auto; justify-content: center; gap: 14px; padding-block: 6px; }
.compact .transfer { grid-area: 1 / 3; }
.compact .download-progress { grid-area: 1 / 2; display: flex; align-items: center; gap: 8px; margin: 0; }
.compact .progress-details { flex: none; margin-top: 0; }
.compact .progress-details span + span { display: none; }
.compact .task-heading { font-size: 11px; }
.compact .task-heading strong { font-size: 12px; }
.deploy-status.failed { background: #fff5f2; color: #b55e52; }
.deploy-status p { margin: 5px 0 0; line-height: 1.5; }
.download-progress { margin-top: 9px; }
.progress-heading, .progress-details { display: flex; justify-content: space-between; gap: 10px; font-size: 10px; }
.progress-heading strong { color: #51876e; }
.download-progress progress { display: block; width: 100%; height: 7px; margin: 6px 0; overflow: hidden; border: 0; border-radius: 99px; background: #dcece3; accent-color: #69a88a; }
.download-progress progress::-webkit-progress-bar { border-radius: 99px; background: #dcece3; }
.download-progress progress::-webkit-progress-value { border-radius: 99px; background: #69a88a; }
.progress-details { margin-top: 4px; color: #729584; }
.progress-file { display: block; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; margin-top: 5px; color: #729584; font-size: 10px; }
</style>
