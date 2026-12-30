import { computed, onBeforeUnmount, ref, shallowRef } from 'vue'
import type { DownloadProxyConfig } from './downloadProxy'

export type Deployment = {
  status: string
  modelId: string | null
  phase?: string
  stage: string
  error: string
  runtimeDetail?: string
  downloadSource?: string
  downloadedBytes?: number
  totalBytes?: number | null
  bytesPerSecond?: number | null
  completedFiles?: number | null
  totalFiles?: number | null
  currentFiles?: string[]
  elapsedSeconds?: number
  scope?: string
}
export type LocalModel = {
  id: string, name: string, repo: string, sizeGb: number, vramMb: number, description: string,
  downloaded: boolean, ready: boolean, hasFiles: boolean
}
type LocalStatus = {
  hardware: { gpus: { name: string, memoryMb: number | null }[], runtime: string, supportedPython: boolean }
  models: LocalModel[]
  deployment: Deployment
  runtimeReady: boolean
  freeBytes: number | null
}
const commands = { deploy: '正在准备下载', pause: '正在暂停下载', resume: '正在继续下载', delete: '正在删除模型' }
export type Command = keyof typeof commands

// The window owns a single download. Closing settings must not stop polling or
// lose a command that the desktop worker is still acknowledging.
export function useModelDownloads(proxy: () => DownloadProxyConfig) {
  const status = shallowRef<LocalStatus | null>(null)
  const loading = ref(false)
  const action = ref('')
  const commandError = ref('')
  const refreshError = ref('')
  const localError = computed(() => commandError.value || refreshError.value)
  const paused = computed(() => status.value?.deployment.status === 'paused')
  const busy = computed(() => status.value?.deployment.status === 'running')
  const active = computed(() => busy.value || paused.value
    ? status.value?.models.find(item => item.id === status.value?.deployment.modelId) : undefined)
  let timer: ReturnType<typeof setTimeout> | undefined
  let sequence = 0
  let disposed = false

  async function refresh(hardware = false) {
    if (disposed || action.value) return
    clearTimeout(timer)
    const ticket = ++sequence
    loading.value = true
    if (hardware) commandError.value = ''
    try {
      const response = await fetch('/api/local-models' + (hardware ? '?refresh=1' : ''), { cache: 'no-store' })
      const data = await response.json()
      if (!response.ok) throw new Error(data.error || '无法读取本地模型状态。')
      if (ticket !== sequence) return
      status.value = data
      refreshError.value = ''
    } catch (cause) {
      if (ticket === sequence) refreshError.value = cause instanceof TypeError ? '暂时无法更新下载进度。' : (cause as Error).message
    } finally {
      if (ticket === sequence) {
        loading.value = false
        if (busy.value || (paused.value && refreshError.value)) timer = setTimeout(() => refresh(), 1500)
      }
    }
  }

  async function manage(command: Command, item: LocalModel) {
    const previous = status.value
    if (disposed || !previous || action.value) return false
    clearTimeout(timer)
    sequence++ // An earlier poll must not undo this command.
    action.value = commands[command] + '…'
    commandError.value = refreshError.value = ''
    const downloading = command === 'deploy' || command === 'resume'
    try {
      const response = await fetch('/api/local-models/' + command, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ modelId: item.id, downloadProxy: downloading ? proxy() : undefined }),
      })
      const data = await response.json()
      if (!response.ok) throw new Error(data.error || '模型操作失败，请重试。')
      if (disposed) return false

      // Use the acknowledgement immediately. Disk and hardware status can be
      // slower, and a failed first poll must still leave the pause button usable.
      if (command === 'delete') {
        status.value = { ...previous,
          models: previous.models.map(model => model.id === item.id
            ? { ...model, hasFiles: false, downloaded: false, ready: false } : model),
          deployment: previous.deployment.modelId === item.id
            ? { status: 'idle', modelId: null, stage: '', error: '' } : previous.deployment }
      } else {
        status.value = { ...previous, deployment: {
          ...(command === 'deploy' ? {} : previous.deployment),
          modelId: item.id, status: command === 'pause' ? 'paused' : 'running',
          stage: command === 'pause' ? '下载已暂停' : commands[command], bytesPerSecond: null, error: '',
        } }
      }
      return true
    } catch (cause) {
      commandError.value = cause instanceof TypeError ? '暂时无法管理本地模型，请重试。' : (cause as Error).message
      return false
    } finally {
      action.value = ''
      void refresh()
    }
  }

  function toggle() {
    if (active.value) void manage(paused.value ? 'resume' : 'pause', active.value)
  }
  onBeforeUnmount(() => { disposed = true; sequence++; clearTimeout(timer) })
  return { status, active, paused, busy, loading, action, localError, refresh, manage, toggle }
}
