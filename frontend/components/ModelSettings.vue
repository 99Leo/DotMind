<template>
  <WorkspaceDialog heading-id="settings-heading" :title="invoking ? '选择 AI 模型' : '模型设置'"
    :description="invoking ? '为「' + topic + '」生成建议' : '管理本地模型和 API 连接。'"
    :submit-label="submitLabel" :disabled="local && !canUseLocal" size="wide"
    @close="$emit('close')" @save="save">
    <div class="providers" role="group" aria-label="模型来源">
      <button type="button" :aria-pressed="local" @click="draft.provider = 'local'"><AppIcon name="desktop"/>本地小模型</button>
      <button type="button" :aria-pressed="!local" @click="draft.provider = apiProvider"><AppIcon name="api"/>API</button>
    </div>
    <ModelDeployment v-if="active && status" :deployment="status.deployment" :name="active.name" :compact="!local"
      :action="action" :disabled="!!removing" @toggle="downloads.toggle" />
    <div v-if="local">
      <div class="heading">
        <strong>本地模型</strong>
        <span v-if="status?.freeBytes != null">磁盘剩余 {{ gb(status.freeBytes) }}</span>
        <button type="button" class="link" :disabled="loading || !!action" @click="refresh(true)">重新检测</button>
      </div>
      <p v-if="!status && loading" role="status">正在读取本机模型…</p>
      <template v-if="status">
        <p v-if="!status.hardware.supportedPython" role="alert">当前运行环境不支持模型下载。</p>
        <p v-else-if="!status.runtimeReady" class="note">下载时会自动安装或更新共享运行环境，可能额外占用数 GB。可关闭此窗口，下载期间请保持应用运行。</p>
        <div class="catalog">
          <div v-for="item in status.models" :key="item.id" class="model-row" :class="{ selected: item.id === draft.localModel }">
            <label :title="item.description">
              <input v-model="draft.localModel" type="radio" name="local-model" :value="item.id" :disabled="busy || paused || !!action || !!removing">
              <span>
                <strong>{{ item.name }}</strong>
                <em :class="{ ready: item.ready }">{{ modelState(item) }}</em>
                <small>约 {{ item.sizeGb }} GB · 建议显存 {{ Math.round(item.vramMb / 1024) }} GB
                  <a :href="`https://huggingface.co/${item.repo}`" target="_blank" rel="noopener noreferrer" @click.stop>详情 ↗</a>
                </small>
                <small v-if="item.id === draft.localModel && item.description">{{ item.description }}</small>
              </span>
            </label>
            <div v-if="removing === item.id" class="actions">
              <button type="button" @click="removing = ''">取消</button>
              <button type="button" class="confirm" @click="manage('delete', item)">确认删除</button>
            </div>
            <div v-else class="actions">
              <button v-if="busy && current(item)" type="button" :disabled="!!action" @click="manage('pause', item)">暂停</button>
              <button v-else-if="paused && current(item)" type="button" :disabled="!!action" @click="manage('resume', item)">继续下载</button>
              <button v-else-if="!item.ready" type="button" :disabled="!!action || busy || paused || !!removing || !status.hardware.supportedPython" @click="manage('deploy', item)">
                {{ item.downloaded ? '安装环境' : item.hasFiles ? '继续下载' : '下载' }}
              </button>
              <button v-if="item.hasFiles || item.downloaded || (paused && current(item))" type="button" class="remove"
                :disabled="!!action || busy || (paused && !current(item)) || !!removing" @click="removing = item.id">删除</button>
            </div>
            <div v-if="removing === item.id" class="warning" role="alert">
              将删除「{{ item.name }}」的模型文件和未完成的下载。共享运行环境、其他模型和导图都会保留。
            </div>
          </div>
        </div>
        <ModelDeployment v-if="!active && !action && status.deployment.modelId === draft.localModel" :deployment="status.deployment" />
        <p v-if="action && !active" role="status" class="notice">{{ action }}</p>
        <p v-else-if="notice" role="status" class="notice">{{ notice }}</p>
        <div class="heading">
          <span>{{ device }} · {{ status.hardware.runtime?.startsWith('cu') ? '优先使用显卡' : '使用 CPU 推理' }}</span>
          <button type="button" class="link" @click="$emit('network-settings')">下载代理{{ downloadProxy.enabled ? '已启用' : '设置' }}</button>
        </div>
      </template>
      <p class="privacy-note">模型保存在 models/weights，推理在本机完成。{{ webSearch && invoking ? '已开启联网查找，搜索词会发送给搜索服务。' : '下载完成后可离线使用。' }}</p>
    </div>
    <div v-else class="service">
      <label for="service-type">API 类型</label>
      <select id="service-type" v-model="draft.provider">
        <option value="openai">OpenAI 兼容 API</option>
        <option value="ollama">Ollama</option>
      </select>
      <label for="base-url">API 地址</label>
      <input id="base-url" v-model.trim="service.baseUrl" type="url" required maxlength="2048" autocomplete="off" spellcheck="false"
        :placeholder="draft.provider === 'ollama' ? 'http://127.0.0.1:11434/v1' : 'https://api.openai.com/v1'">
      <small>支持 OpenAI Chat Completions 接口。远程地址须使用 HTTPS。</small>
      <label for="model-name">模型名称</label>
      <input id="model-name" v-model.trim="service.model" required maxlength="200" spellcheck="false" :placeholder="draft.provider === 'ollama' ? 'gemma4:e2b' : 'gpt-4o-mini'">
      <label for="api-key">API Key <span>{{ draft.provider === 'ollama' ? '本机服务通常无需填写' : '按服务商要求填写' }}</span></label>
      <input id="api-key" v-model="service.apiKey" type="password" autocomplete="off" maxlength="4096" placeholder="仅本次运行有效">
      <small>只保存地址和模型名称。更改地址或退出应用后需重新输入密钥。</small>
      <p class="privacy-note">{{ invoking ? '点击生成后' : '调用时' }}，选中主题、导图上下文和补充内容将发送到上方 API 地址。{{ invoking && webSearch ? '搜索服务会收到搜索词，资料摘要也会发送给模型。' : '' }}</p>
    </div>
    <div v-if="localError && (local || active)" role="alert">{{ localError }}</div>
    <div v-if="error" role="alert">{{ error }}</div>
  </WorkspaceDialog>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import AppIcon from './AppIcon.vue'
import WorkspaceDialog from './WorkspaceDialog.vue'
import ModelDeployment from './ModelDeployment.vue'
import { useModelDownloads, type Command, type LocalModel } from '../utils/modelDownloads'
import { cloneModelConfig, selectedModelConfig, type ModelConfig, type ModelDialog } from '../utils/modelConfig'
import type { DownloadProxyConfig } from '../utils/downloadProxy'

const props = defineProps<{
  downloads?: ReturnType<typeof useModelDownloads>
  config: ModelConfig, downloadProxy: DownloadProxyConfig, purpose?: ModelDialog, topic?: string, webSearch?: boolean
}>()
const emit = defineEmits<{ close: [], save: [config: ModelConfig, name: string], download: [id: string], 'network-settings': [] }>()
const invoking = props.purpose === 'api' || props.purpose === 'local'
const draft = reactive(cloneModelConfig(props.config))
const apiProvider = ref<'openai' | 'ollama'>(draft.provider === 'ollama' ? 'ollama' : 'openai')
if (props.purpose === 'api') draft.provider = apiProvider.value
if (props.purpose === 'local') draft.provider = 'local'
const local = computed(() => draft.provider === 'local')
const service = computed(() => draft.provider === 'ollama' ? draft.ollama : draft.openai)
const downloads = props.downloads ?? useModelDownloads(() => props.downloadProxy)
const { status, active, busy, paused, action, loading, localError, refresh } = downloads
const error = ref('')
const notice = ref('')
const removing = ref('')
const selectedModel = computed(() => status.value?.models.find(item => item.id === draft.localModel))
const canUseLocal = computed(() => selectedModel.value?.ready && !loading.value && !busy.value && !paused.value && !action.value && !removing.value)
const current = (item: LocalModel) => item.id === status.value?.deployment.modelId
const submitLabel = computed(() => invoking ? (local.value ? '使用本地模型生成' : '使用 API 生成') : '保存设置')
const gb = (bytes: number) => (bytes / 1024 ** 3).toFixed(1) + ' GB'
const device = computed(() => status.value?.hardware.gpus.map(gpu =>
  gpu.name + (gpu.memoryMb ? ' ' + gb(gpu.memoryMb * 1024 ** 2) : '')).join('、') || '未检测到独立显卡')

function modelState(item: LocalModel) {
  if (current(item)) {
    if (paused.value) return '已暂停'
    if (busy.value) return '下载中'
  }
  if (item.ready) return '已就绪'
  if (item.downloaded) return '已下载'
  return item.hasFiles ? '部分下载' : ''
}

watch(status, data => {
  if (active.value) draft.localModel = active.value.id
  else if (data && !selectedModel.value) draft.localModel = data.models[0]?.id || ''
}, { immediate: true })

async function manage(command: Command, item: LocalModel) {
  if (command === 'delete' && removing.value !== item.id) return
  removing.value = notice.value = ''
  if (!await downloads.manage(command, item)) return
  if (command === 'deploy' || command === 'resume') {
    draft.localModel = item.id
    emit('download', item.id)
  }
  if (command === 'delete') notice.value = '已删除 ' + item.name + '，可随时重新下载。'
}
function save() {
  error.value = ''
  try {
    if (local.value && !canUseLocal.value) return
    const config = selectedModelConfig(props.config, draft, invoking)
    const name = local.value ? selectedModel.value!.name : (draft.provider === 'ollama' ? 'Ollama' : 'API') + ' · ' + service.value.model
    emit('save', config, name)
  } catch (cause) { error.value = (cause as Error).message }
}
watch(() => draft.provider, provider => {
  error.value = ''
  removing.value = ''
  if (provider === 'local') void refresh()
  else apiProvider.value = provider
})
for (const key of ['openai', 'ollama'] as const) {
  watch(() => draft[key].baseUrl, () => { draft[key].apiKey = '' }, { flush: 'sync' })
}
onMounted(() => { if (local.value) void refresh() })
</script>

<style scoped>
.providers { display: flex; gap: 4px; padding: 4px; background: #f1f2f8; border-radius: 11px; }
.providers button { flex: 1; display: flex; align-items: center; justify-content: center; gap: 7px; height: 38px; border: 0; border-radius: 8px; font-weight: 600; background: none; color: #686b7c; }
.providers button[aria-pressed=true] { background: #fff; color: #634bc1; box-shadow: 0 2px 6px #332a6614; }
.heading { display: flex; align-items: center; gap: 10px; margin-top: 17px; color: #73788d; font-size: 11px; }
.heading strong { color: #3c4057; font-size: 13px; }
.link, a { border: 0; background: none; color: #6951c7; text-decoration: none; }
.link { flex: none; margin-left: auto; padding: 2px; }
.link:hover, a:hover { text-decoration: underline; }
.note, .notice { margin-top: 9px; color: #74788d; line-height: 1.6; font-size: 11px; }
.notice { color: #28705e; }
.catalog { display: grid; gap: 7px; margin-top: 10px; }
.model-row { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; border-radius: 10px; border: 1px solid #e4e5ed; padding-right: 12px; }
.model-row .warning { flex: 0 0 100%; margin: 0 0 10px 6px; }
.model-row.selected { background: #f9f8ff; border-color: #9a87e6; }
.model-row label { display: flex; flex: 1; gap: 10px; padding: 11px 13px; align-items: center; cursor: pointer; }
.model-row input { accent-color: #7461cd; }
.model-row strong { font-size: 13px; color: #414457; }
.model-row em { margin-left: 8px; font-size: 11px; font-style: normal; color: #7661c4; }
.model-row em.ready { color: #278365; }
.model-row small, .service small { display: block; font-size: 11px; margin-top: 4px; color: #74778c; }
.model-row a { margin-left: 6px; }
.actions { display: flex; align-items: center; gap: 6px; }
.actions button { background: white; border: 1px solid #d6cff5; color: #6950c4; border-radius: 7px; font-weight: 600; font-size: 12px; padding: 7px 12px; }
.actions button:hover:enabled { background: #f0edff; }
.actions .remove { color: #b74450; border-color: transparent; background: transparent; }
.actions .remove:hover:enabled { background: #ffedf0; }
.actions .confirm, .actions .confirm:hover:enabled { color: white; background: #b74450; border-color: #b74450; }
button:disabled { opacity: .5; cursor: not-allowed; }
.service label span { color: #878897; font-weight: 400; }
</style>
