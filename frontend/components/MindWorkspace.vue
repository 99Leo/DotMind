<template>
  <div class="workspace" :class="{ editing: activeMap }" @dragover="guardDrop" @drop="guardDrop">
    <template v-if="ready">
      <header class="topbar">
        <div v-if="activeMap" class="breadcrumb">
          <button class="back" aria-label="返回我的项目" @click="showProject('')"><AppIcon name="back" />我的项目</button>
          <b>/</b>
          <h1 :aria-label="activeMap.title">
            <button title="重命名项目" aria-label="重命名项目" @click="openMapRename(activeId)">
              <span>{{ activeMap.title }}</span><AppIcon name="edit" />
            </button>
          </h1>
        </div>
        <div v-else class="brand"><span><AppIcon name="spark" /></span>DotMind</div>
        <div v-if="activeMap" class="view-switch" role="group" aria-label="视图切换">
          <button :aria-pressed="view === 'map'" @click="view = 'map'"><AppIcon name="mindmap" />导图</button>
          <button :aria-pressed="view === 'outline'" @click="view = 'outline'"><AppIcon name="list" />大纲</button>
        </div>
        <div class="top-actions">
          <span v-if="activeMap || saveStatus !== '已保存'" class="save-status" :class="{ error: saveError }" role="status">
            <span class="save-dot" />{{ saveStatus }}
          </span>
          <button v-if="activeMap" class="top-button" title="保存项目 (Ctrl+S)" aria-label="保存项目" @click="openSave"><AppIcon name="save" /><span>保存</span></button>
          <div v-if="activeMap" class="menu-anchor"><button class="top-button" aria-haspopup="menu" :aria-expanded="openMenu === 'export'" @click.stop="toggleMenu('export')" @keydown.down.prevent="focusMenu('export')"><AppIcon name="export" />导出<AppIcon name="down" class="menu-chevron" /></button>
            <div v-if="openMenu === 'export'" class="popup-menu" role="menu" aria-label="导出格式"><button role="menuitem" @click="exportMap('json'); closeMenu()"><span>▤</span><span>导出为 JSON<small>包含媒体文件，可再次编辑</small></span></button><button role="menuitem" @click="exportMap('md'); closeMenu()"><span>☷</span><span>导出为 Markdown<small>仅导出文字大纲</small></span></button></div>
          </div>
          <div class="menu-anchor"><button class="top-button" aria-haspopup="menu" :aria-expanded="openMenu === 'import'" @click.stop="toggleMenu('import')" @keydown.down.prevent="focusMenu('import')"><AppIcon name="import" />{{ activeMap ? '导入' : '导入项目' }}<AppIcon name="down" class="menu-chevron" /></button>
            <div v-if="openMenu === 'import'" class="popup-menu" role="menu" aria-label="导入格式"><button role="menuitem" @click="chooseImport('json')"><span>▤</span><span>导入 JSON<small>DotMind 导图文件</small></span></button><button role="menuitem" @click="chooseImport('md')"><span>☷</span><span>导入 Markdown<small>标题与列表转为导图</small></span></button></div>
          </div>
          <button v-if="activeMap" class="top-button ai" :aria-expanded="assistantOpen" @click="assistantOpen = !assistantOpen"><AppIcon name="ai" />灵感助手</button>
          <input ref="importInput" type="file" :accept="importFormat === 'json' ? '.json,application/json' : '.md,.markdown,text/markdown,text/plain'" hidden @change="importMap">
          <div class="menu-anchor"><button class="top-button settings" title="设置与备份" aria-label="设置与备份" aria-haspopup="menu" :aria-expanded="openMenu === 'more'" @click.stop="toggleMenu('more')" @keydown.down.prevent="focusMenu('more')"><AppIcon name="settings" /><span>设置</span></button>
            <div v-if="openMenu === 'more'" class="popup-menu" role="menu" aria-label="设置与备份"><button role="menuitem" @click="openBasicSettings"><span>⚙</span><span>基础设置<small>视图与操作提示</small></span></button><button role="menuitem" @click="openSettings"><span>✳</span><span>模型设置<small>配置 AI 服务</small></span></button><button role="menuitem" @click="openNetworkSettings()"><span>◈</span><span>网络设置<small>配置下载代理</small></span></button><div class="menu-divider" /><button role="menuitem" @click="exportWorkspace(); closeMenu()"><span>↥</span><span>备份整个工作区<small>包含全部导图、媒体和设置</small></span></button></div>
          </div>
        </div>
      </header>

      <ModelDeployment v-if="activeDownload && modelStatus && !modelDialog" class="background-download"
        :deployment="modelStatus.deployment" :name="activeDownload.name" :action="downloadAction" compact
        @toggle="downloads.toggle"/>
      <div v-if="saveError" class="save-error" role="alert"><span>{{ saveError }}</span><button @click="exportWorkspace">导出备份</button><button v-if="!saveConflict" @click="retrySave">重试保存</button></div>
      <div v-if="message" class="feedback-bar" role="status"><span>{{ message }}</span><button aria-label="关闭提示" @click="message = ''">×</button></div>

      <ProjectLibrary v-if="!activeMap" :projects="maps" :folders="folders" :context-id="contextMapId"
        @create="createProject" @open="showProject" @context="openMapContext" @item-key="onMapItemKeydown" />
      <main v-else class="editor-body">
        <MapEditor ref="editor" :key="activeId" :project="activeMap" :selected-id="selectedId"
          :outline="view === 'outline'" :clipboard="clipboard" :show-hints="preferences.showHints" :folder="folders[activeId]"
          :blocked="!!(openMenu || projectDialog || basicSettingsOpen || modelDialog || networkSettingsOpen)"
          @change="replaceMap" @select="selectedId = $event" @copy="clipboard = $event"
          @assistant="assistantOpen = true" @map-view="view = 'map'" />
        <aside v-if="assistantOpen" class="inspiration-panel" aria-label="灵感助手">
          <div class="panel-heading">
            <div class="assistant-icon"><AppIcon name="ai"/></div>
            <div><h2>灵感助手</h2><p>围绕选中的主题拓展思路</p></div>
            <button aria-label="关闭灵感助手" @click="assistantOpen = false"><AppIcon name="close"/></button>
          </div>
          <div class="panel-scroll">
            <div class="focus-card"><div class="mini-label">当前探索节点</div><div class="focus-title"><span>◉</span><strong>{{ selectedNode?.content }}</strong></div><p>{{ selectedPath.join(' / ') }}</p></div>
            <div class="panel-section"><div class="section-title">选择思考方式 <span>✦</span></div><p class="section-description">让问题带你去更远的地方</p>
              <div class="mode-grid"><button v-for="item in modes" :key="item.id" :class="{ active: mode === item.id }" @click="mode = item.id"><span :class="item.id">{{ item.icon }}</span><strong>{{ item.label }}</strong><small>{{ item.description }}</small></button></div>
            </div>
            <div class="panel-section"><label class="section-title" for="instruction">补充你的想法或困惑 <span class="optional">选填</span></label><textarea id="instruction" v-model="instruction" maxlength="2000" placeholder="例如：我想帮助新手养成阅读习惯，但时间和预算有限…" rows="3" /></div>
            <div class="research-box">
              <label class="research-toggle"><input v-model="webSearch" type="checkbox"><span>联网查找相关资料</span></label>
              <p v-if="webSearch">搜索词会发送给 Bing，必要时也发送给维基百科；生成建议时，资料摘要会交给所选模型。</p>
              <template v-if="webSearch">
                <label class="search-label" for="research-query">搜索词 <span>留空使用当前节点</span></label>
                <div class="research-input"><input id="research-query" v-model="searchQuery" maxlength="160" :placeholder="selectedNode?.content || '输入搜索词'"><button type="button" :disabled="researchLoading || loading || !selectedNode" @click="searchSources">{{ researchLoading ? '查找中…' : '查找' }}</button></div>
                <div v-if="research" class="research-results" aria-live="polite">
                  <div class="research-heading">{{ research.status === 'ok' ? `相关资料 · ${research.provider}` : '资料搜索' }}<small>搜索：{{ research.query }}</small></div>
                  <p v-if="research.message" class="research-message">{{ research.message }}</p>
                  <ul v-if="research.sources.length"><li v-for="source in research.sources" :key="source.id"><a :href="source.url" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">{{ source.id }}. {{ source.title }} ↗</a><small v-if="source.snippet">{{ source.snippet }}</small></li></ul>
                  <small v-if="research.sources.length" class="research-disclaimer">结果为搜索摘要，请打开来源核对。</small>
                  <a class="more-research" :href="`https://www.bing.com/search?q=${encodeURIComponent(research.query)}`" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">打开网页搜索更多 ↗</a>
                </div>
              </template>
            </div>
            <div v-if="preview" ref="previewPanel" class="preview"><div class="preview-heading"><div><strong>{{ preview.source }}</strong><p>将添加到「{{ preview.targetLabel }}」</p></div><button aria-label="关闭建议" @click="preview = null">×</button></div>
              <label v-for="(item, index) in preview.items" :key="index" class="suggestion"><input v-model="preview.checked[index]" type="checkbox"><span>{{ item.content }}<small v-if="item.children?.length">{{ item.children.map(child => child.content).join(' · ') }}</small><span v-if="item.sourceIds?.length" class="suggestion-sources"><a v-for="source in preview.sources.filter(entry => item.sourceIds?.includes(entry.id))" :key="source.id" :href="source.url" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer" @click.stop>来源 {{ source.id }} ↗</a></span></span></label>
              <div class="preview-actions"><button @click="preview = null">放弃</button><button class="apply-button" :disabled="!selectedSuggestions.length" @click="applySuggestions">加入选中项 ({{ selectedSuggestions.length }})</button></div>
            </div>
            <div v-else class="assistant-tip"><span>✧</span><p><strong>一个小提示</strong><br>先选择一个节点，再从不同角度探索。好的问题，往往比答案更有价值。</p></div>
          </div>
          <div class="panel-bottom">
            <div class="call-heading">
              <strong>用 AI 探索</strong>
              <button class="offline-button" :disabled="loading" @click="usePrompts">内置思考提示 →</button>
            </div>
            <div v-if="loading" class="calling" role="status"><AppIcon name="ai"/>正在用 {{ callLabel }} 生成建议…</div>
            <div v-else class="call-options" role="group" aria-label="选择 AI 调用方式">
              <button :disabled="webSearch && researchLoading" @click="modelDialog = 'local'">
                <AppIcon name="desktop"/><span>本地小模型<small>下载或选择模型</small></span>
              </button>
              <button :disabled="webSearch && researchLoading" @click="modelDialog = 'api'">
                <AppIcon name="api"/><span>API<small>连接模型服务</small></span>
              </button>
            </div>
          </div>
        </aside>
      </main>
    </template>
    <main v-else class="loading-workspace"><div v-if="loadError" class="load-error"><strong>无法打开工作区</strong><p>{{ loadError }}</p><button @click="loadWorkspace">重试</button></div><span v-else>正在打开项目库…</span></main>

    <ProjectDialog v-if="projectDialog" :action="projectDialog.action" :project="projectDialog.project"
      :projects="maps" :folders="folders" @close="projectDialog = null" @save="saveProject" />

    <WorkspaceDialog v-if="basicSettingsOpen" heading-id="basic-settings-heading" title="基础设置" description="调整工作区的默认显示方式。"
      @close="basicSettingsOpen = false" @save="saveBasicSettings">
      <label for="default-view">默认打开视图</label>
      <select id="default-view" v-model="preferencesDraft.defaultView"><option value="map">导图</option><option value="outline">大纲</option></select>
      <label class="preference-check"><input v-model="preferencesDraft.showHints" type="checkbox">显示画布操作提示和快捷键</label>
      <div class="privacy-note">导图和媒体自动保存在 draft/项目名/ 下。</div>
    </WorkspaceDialog>

    <ModelSettings v-if="modelDialog" v-show="!networkSettingsOpen" :downloads="downloads" :config="config" :download-proxy="downloadProxy"
      :purpose="modelDialog" :topic="selectedNode?.content" :web-search="webSearch"
      @close="modelDialog = null" @save="saveSettings" @download="config.localModel = $event" @network-settings="openNetworkSettings" />
    <NetworkSettings v-if="networkSettingsOpen" :config="downloadProxy" @close="closeNetworkSettings" @save="saveNetworkSettings" />

    <Teleport to="body"><div v-if="openMenu === 'context' && contextMap" class="context-menu" role="menu" :aria-label="`${contextMap.title} 的操作`" :style="{ left: `${contextPosition.x}px`, top: `${contextPosition.y}px` }" @contextmenu.prevent>
      <div class="context-title">{{ contextMap.title }}</div><button role="menuitem" @click="showProject(contextMapId)"><span>↗</span>打开项目</button><button role="menuitem" @click="openMapRename(contextMapId)"><span>✎</span>重命名</button><button role="menuitem" @click="duplicateSelectedMap(contextMapId)"><span>▣</span>复制项目</button><div class="menu-divider" /><button role="menuitem" @click="exportMap('json', contextMapId); closeMenu()"><span>↥</span>导出 JSON</button><button role="menuitem" @click="exportMap('md', contextMapId); closeMenu()"><span>☷</span>导出 Markdown</button><div class="menu-divider" /><button class="danger" role="menuitem" @click="deleteMap(contextMapId)"><span>⌫</span>删除项目</button>
    </div></Teleport>
  </div>
</template>

<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from 'vue'
import WorkspaceDialog from './WorkspaceDialog.vue'
import AppIcon from './AppIcon.vue'
import ModelDeployment from './ModelDeployment.vue'
import { useModelDownloads } from '../utils/modelDownloads'
import ProjectLibrary from './ProjectLibrary.vue'
import ProjectDialog from './ProjectDialog.vue'
import MapEditor from './MapEditor.vue'
import {
  duplicateMap, newProject, projectTemplates, findNodePath, fromSuggestions, makeId,
  markdown, normalizeTree, offlineSuggestions, parseMarkdown, restoreMap,
} from '../utils/mindmap'
import type { MindMap, MindNode, ProjectTemplate, Suggestion, TemplateSeed } from '../utils/mindmap'
import { defaultModelConfig, requestModelConfig, restoreModelConfig, storedModelConfig } from '../utils/modelConfig'
import type { ModelConfig, ModelDialog } from '../utils/modelConfig'
import { defaultDownloadProxy, restoreDownloadProxy } from '../utils/downloadProxy'
import type { DownloadProxyConfig } from '../utils/downloadProxy'
import { expandAncestors, replaceNode } from '../utils/treeEdit'
import { importProject, portableJson } from '../utils/projectFiles'
import { attachDesktop, createAutosave } from '../utils/desktop'

const ModelSettings = defineAsyncComponent(() => import('./ModelSettings.vue'))
const NetworkSettings = defineAsyncComponent(() => import('./NetworkSettings.vue'))

// Map versions are immutable. Replacing the list triggers autosave without watching every node.
const maps = shallowRef<MindMap[]>([])
const activeId = ref('')
const selectedId = ref('')
const activeMap = computed(() => maps.value.find(map => map.id === activeId.value))
const editor = ref<InstanceType<typeof MapEditor>>()
const assistantOpen = ref(false)
const clipboard = shallowRef<MindNode | null>(null)
const selectedBranch = computed(() => activeMap.value ? findNodePath(activeMap.value.root, selectedId.value) : [])
const selectedNode = computed(() => selectedBranch.value.at(-1))
const selectedPath = computed(() => selectedBranch.value.map(node => node.content))
const view = ref<'map' | 'outline'>('map')
const preferences = reactive<{ defaultView: 'map' | 'outline', showHints: boolean }>({ defaultView: 'map', showHints: true })
const preferencesDraft = reactive({ ...preferences })
const downloadProxy = reactive<DownloadProxyConfig>(defaultDownloadProxy())
const saveStatus = ref('正在加载')
const saveError = ref('')
const saveConflict = ref(false)
const loadError = ref('')
const ready = ref(false)
const importInput = ref<HTMLInputElement | null>(null)
const importFormat = ref<'json' | 'md'>('json')
const folders = shallowRef<Record<string, string>>({})
const projectDialog = shallowRef<{ action: 'create' | 'save' | 'rename' | 'copy' | 'import', project: MindMap } | null>(null)
const openMenu = ref<'export' | 'import' | 'more' | 'context' | null>(null)
const contextMapId = ref('')
const contextMap = computed(() => maps.value.find(map => map.id === contextMapId.value))
const contextPosition = reactive({ x: 0, y: 0 })
const basicSettingsOpen = ref(false)
const modelDialog = ref<ModelDialog | null>(null)
const callLabel = ref('')
const previewPanel = ref<HTMLElement>()
const networkSettingsOpen = ref(false)
const instruction = ref('')
const webSearch = ref(false)
const searchQuery = ref('')
const mode = ref('ideas')
const loading = ref(false)
const researchLoading = ref(false)
const message = ref('')
const config = reactive<ModelConfig>(defaultModelConfig())
const downloads = useModelDownloads(() => downloadProxy)
const { status: modelStatus, active: activeDownload, action: downloadAction } = downloads
watch(activeDownload, (current, previous) => {
  if (modelDialog.value || current || !previous) return
  const task = modelStatus.value?.deployment
  if (task?.status === 'ready') message.value = previous.name + ' 下载完成，可以使用了。'
  if (task?.status === 'error') message.value = task.error || '模型下载中断，请在模型设置中重试。'
})
watch(downloads.localError, error => {
  if (error && !modelDialog.value) message.value = error
})
const modes = [
  { id: 'ideas', label: '发散创意', description: '探索新可能', icon: '✧' },
  { id: 'questions', label: '启发提问', description: '发现新问题', icon: '?' },
  { id: 'perspectives', label: '多元视角', description: '换个角度看', icon: '◈' },
  { id: 'actions', label: '行动拆解', description: '让想法落地', icon: '↗' },
]
type ResearchSource = { id: number, title: string, url: string, snippet: string }
type ResearchResult = { query: string, status: 'ok' | 'empty' | 'error', provider: string, sources: ResearchSource[], message: string }
type Preview = { mapId: string, targetId: string, targetLabel: string, source: string, items: Suggestion[], checked: boolean[], sources: ResearchSource[] }
const research = ref<ResearchResult | null>(null)
const preview = ref<Preview | null>(null)
const selectedSuggestions = computed(() => {
  const current = preview.value
  return current ? current.items.filter((_, index) => current.checked[index]) : []
})
let revision = ''
let lastOpenedId = ''
let detachDesktop: (() => void) | undefined
let loadingWorkspace = false
let controller: AbortController | null = null
let researchController: AbortController | null = null
let menuTrigger: HTMLElement | null = null
watch([activeId, selectedId], () => { research.value = null; researchController?.abort(); researchController = null; researchLoading.value = false })

// Ignore drops outside a topic, and never let the desktop view open the file.
function guardDrop(event: DragEvent) {
  if (event.dataTransfer?.types.includes('Files')) {
    event.preventDefault()
    event.dataTransfer.dropEffect = 'none'
  }
}

function closeMenu(restoreFocus = false) {
  openMenu.value = null
  contextMapId.value = ''
  if (restoreFocus) nextTick(() => menuTrigger?.focus())
}
function toggleMenu(menu: 'export' | 'import' | 'more') {
  if (openMenu.value === menu) { closeMenu(); return }
  menuTrigger = document.activeElement instanceof HTMLElement ? document.activeElement : null
  contextMapId.value = ''
  openMenu.value = menu
}
function focusMenu(menu: 'export' | 'import' | 'more') {
  if (openMenu.value !== menu) toggleMenu(menu)
  nextTick(() => document.querySelector<HTMLButtonElement>('.popup-menu [role="menuitem"]')?.focus())
}
function closeMenuIfOutside(event: Event) {
  if (openMenu.value && !(event.target as Element)?.closest('.menu-anchor, .context-menu, .map-more')) closeMenu()
}
function closeContextOnScroll() { if (openMenu.value === 'context') closeMenu() }
function showMapContext(id: string, x: number, y: number, trigger: HTMLElement | null) {
  if (!maps.value.some(map => map.id === id)) return
  menuTrigger = trigger
  contextMapId.value = id
  contextPosition.x = x
  contextPosition.y = y
  openMenu.value = 'context'
  nextTick(() => {
    const menu = document.querySelector<HTMLElement>('.context-menu')
    if (!menu) return
    const bounds = menu.getBoundingClientRect()
    contextPosition.x = Math.max(8, Math.min(x, window.innerWidth - bounds.width - 8))
    contextPosition.y = Math.max(8, Math.min(y, window.innerHeight - bounds.height - 8))
    menu.querySelector<HTMLButtonElement>('[role="menuitem"]')?.focus()
  })
}
function openMapContext(event: MouseEvent, id: string) {
  const target = event.currentTarget as HTMLElement
  if (event.type === 'click' && openMenu.value === 'context' && contextMapId.value === id) { closeMenu(); return }
  const bounds = target.getBoundingClientRect()
  const trigger = event.type === 'contextmenu' ? target.querySelector<HTMLElement>('.map-select') : target
  showMapContext(id, event.type === 'contextmenu' ? event.clientX : bounds.right, event.type === 'contextmenu' ? event.clientY : bounds.bottom, trigger)
}
function onMapItemKeydown(event: KeyboardEvent, id: string) {
  if (event.key !== 'ContextMenu' && !(event.shiftKey && event.key === 'F10')) return
  event.preventDefault()
  const target = event.currentTarget as HTMLElement
  const bounds = target.getBoundingClientRect()
  showMapContext(id, bounds.left + 20, bounds.bottom, target.querySelector<HTMLElement>('.map-select'))
}

function workspaceSnapshot() {
  return {
    version: 1,
    maps: maps.value,
    activeId: lastOpenedId,
    model: storedModelConfig(config),
    preferences: { defaultView: preferences.defaultView, showHints: preferences.showHints },
    downloadProxy: { ...downloadProxy },
  }
}
const { schedule, flush: persist } = createAutosave(writeWorkspace)
function markDirty() {
  if (!ready.value || saveConflict.value) return
  saveError.value = ''
  saveStatus.value = '等待保存'
  schedule()
}
watch([maps, () => storedModelConfig(config), preferences, downloadProxy], markDirty, { flush: 'sync' })

async function writeWorkspace() {
  if (saveConflict.value) return false
  saveStatus.value = '正在保存'
  try {
    const response = await fetch('/api/workspace', {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ workspace: workspaceSnapshot(), revision }),
    })
    const result = await response.json()
    if (response.status === 409) {
      saveConflict.value = true
      throw new Error(result.error || '项目库已被其他程序修改。请先导出当前修改，再重新打开应用。')
    }
    if (!response.ok || typeof result.revision !== 'string') throw new Error(result.error || '保存失败，请检查 draft 文件夹的写入权限。')
    revision = result.revision
    folders.value = result.folders || {}
    saveError.value = ''
    saveStatus.value = '已保存'
    return true
  } catch (error) {
    saveError.value = error instanceof TypeError ? '修改尚未保存。请重试或导出备份。' : (error as Error).message
    saveStatus.value = saveConflict.value ? '保存冲突' : '保存失败'
    return false
  }
}
function retrySave() { if (!saveConflict.value) { saveError.value = ''; void persist() } }

async function loadWorkspace() {
  if (loadingWorkspace || ready.value) return
  loadingWorkspace = true
  loadError.value = ''
  try {
    const response = await fetch('/api/workspace', { cache: 'no-store' })
    const result = await response.json()
    if (!response.ok) throw new Error(result.error || '无法读取项目库。')
    const data = result.workspace
    if (!data || data.version !== 1 || !Array.isArray(data.maps) || !data.model || typeof result.revision !== 'string') throw new Error('工作区文件格式无效，原文件未被修改。')
    maps.value = data.maps.map((map: unknown) => restoreMap(map, true))
    lastOpenedId = data.activeId
    Object.assign(config, restoreModelConfig(data.model))
    preferences.defaultView = data.preferences?.defaultView === 'outline' ? 'outline' : 'map'
    preferences.showHints = data.preferences?.showHints !== false
    Object.assign(downloadProxy, restoreDownloadProxy(data.downloadProxy))
    revision = result.revision
    folders.value = result.folders || {}
    ready.value = true
    saveStatus.value = '已保存'
  } catch (error) {
    loadError.value = error instanceof TypeError ? '无法读取本地项目库。请重试或重新打开应用。' : (error as Error).message
  } finally { loadingWorkspace = false }
}
onMounted(() => {
  detachDesktop = attachDesktop(window.chrome?.webview, async () => {
    editor.value?.commitInput()
    const mediaReady = await editor.value?.finishMedia()
    await nextTick()
    return await persist() && mediaReady !== false
  })
  window.addEventListener('keydown', onKeyDown)
  document.addEventListener('pointerdown', closeMenuIfOutside)
  document.addEventListener('focusin', closeMenuIfOutside)
  document.addEventListener('scroll', closeContextOnScroll, true)
  void loadWorkspace()
})
onBeforeUnmount(() => {
  controller?.abort()
  researchController?.abort()
  detachDesktop?.()
  window.removeEventListener('keydown', onKeyDown)
  document.removeEventListener('pointerdown', closeMenuIfOutside)
  document.removeEventListener('focusin', closeMenuIfOutside)
  document.removeEventListener('scroll', closeContextOnScroll, true)
})

function replaceMap(next: MindMap) {
  maps.value = maps.value.map(map => map.id === next.id ? next : map)
}
function showProject(id: string) {
  closeMenu()
  projectDialog.value = null
  editor.value?.commitInput()
  assistantOpen.value = false
  basicSettingsOpen.value = networkSettingsOpen.value = false
  modelDialog.value = null
  if (activeId.value === id) return
  if (activeId.value && !id) void persist()
  controller?.abort()
  loading.value = false
  preview.value = null
  message.value = instruction.value = searchQuery.value = ''
  webSearch.value = false
  view.value = preferences.defaultView
  activeId.value = id
  if (id) lastOpenedId = id
  selectedId.value = activeMap.value?.root.id || ''
  window.scrollTo(0, 0)
}

watch(() => activeMap.value?.title, title => { document.title = (title || '我的项目') + ' · DotMind' })

function canAddProject() {
  if (maps.value.length < 100) return true
  message.value = '项目库最多支持 100 个项目。'
  return false
}
function createProject(template: ProjectTemplate) {
  if (!canAddProject()) return
  const title = template === 'blank' ? '未命名项目' : projectTemplates.find(item => item.id === template)!.title
  projectDialog.value = { action: 'create', project: newProject(title, template) }
}
function openSave() {
  closeMenu()
  if (activeMap.value) projectDialog.value = { action: 'save', project: activeMap.value }
}
function openMapRename(id: string) {
  const project = maps.value.find(map => map.id === id)
  closeMenu()
  if (project) projectDialog.value = { action: 'rename', project }
}
function duplicateSelectedMap(id: string) {
  const source = maps.value.find(map => map.id === id)
  closeMenu()
  if (source && canAddProject()) projectDialog.value = { action: 'copy', project: duplicateMap(source) }
}
function saveProject(title: string, layout: MindMap['layout'], seed?: TemplateSeed) {
  if (!projectDialog.value) return
  const { action, project } = projectDialog.value
  projectDialog.value = null
  if (action === 'save' || action === 'rename') {
    if (project.title !== title) replaceMap({ ...project, title, updatedAt: Date.now() })
    else if (action === 'save') markDirty()
  } else {
    const next = action === 'create' ? newProject(title, project.template, seed) : project
    maps.value = [{ ...next, layout, title, updatedAt: Date.now() }, ...maps.value]
    showProject(next.id)
  }
  void persist()
}
function deleteMap(id: string) {
  const target = maps.value.find(project => project.id === id)
  closeMenu()
  if (!target || !window.confirm('删除项目「' + target.title + '」及其导图和媒体文件？此操作无法撤销。')) return
  maps.value = maps.value.filter(project => project.id !== id)
  if (id === lastOpenedId) lastOpenedId = maps.value[0]?.id || ''
  void persist()
}
function onKeyDown(event: KeyboardEvent) {
  if (event.defaultPrevented || event.isComposing || document.querySelector('dialog[open]')) return
  if (event.key === 'Escape') {
    if (openMenu.value) { event.preventDefault(); closeMenu(true); return }
    if (networkSettingsOpen.value) { closeNetworkSettings(); return }
    if (modelDialog.value || projectDialog.value || basicSettingsOpen.value) {
      modelDialog.value = null; projectDialog.value = null; basicSettingsOpen.value = false
      event.preventDefault()
    }
    return
  }
  if (openMenu.value && (event.target as HTMLElement)?.closest('.popup-menu, .context-menu') && ['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) {
    const items = Array.from(document.querySelectorAll<HTMLButtonElement>(openMenu.value === 'context' ? '.context-menu [role="menuitem"]' : '.popup-menu [role="menuitem"]'))
    const index = items.indexOf(document.activeElement as HTMLButtonElement)
    const next = event.key === 'Home' ? 0 : event.key === 'End' ? items.length - 1 : (index + (event.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length
    if (items.length) { event.preventDefault(); items[next].focus() }
    return
  }
  if (!activeMap.value || modelDialog.value || networkSettingsOpen.value || projectDialog.value || basicSettingsOpen.value) return
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
    event.preventDefault()
    editor.value?.commitInput()
    nextTick(openSave)
  }
}

function downloadFile(name: string, data: Blob) {
  const url = URL.createObjectURL(data)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = name
  anchor.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
let exporting = false
async function exportJson(name: string, document: object, projects: MindMap[]) {
  if (exporting) return
  exporting = true
  message.value = '正在准备导图和媒体文件…'
  try {
    const file = await portableJson(document, projects.map(project => project.root))
    downloadFile(name, file)
    message.value = ''
  } catch (error) {
    message.value = '导出失败，请检查项目的媒体文件。' + (error instanceof Error ? error.message : '')
  } finally { exporting = false }
}
function exportMap(format: 'json' | 'md', id = activeId.value) {
  const map = maps.value.find(item => item.id === id)
  if (!map) return
  const name = map.title.replace(/[\\/:*?"<>|]/g, '_') + '.' + format
  if (format === 'md') downloadFile(name, new Blob([markdown(map.root)], { type: 'text/markdown;charset=utf-8' }))
  else void exportJson(name, { format: 'dotmind', version: 1, title: map.title, root: map.root, layout: map.layout, theme: map.theme, template: map.template }, [map])
}
function exportWorkspace() {
  void exportJson('dotmind-workspace-backup.json', workspaceSnapshot(), maps.value)
}
function chooseImport(format: 'json' | 'md') {
  closeMenu()
  importFormat.value = format
  nextTick(() => importInput.value?.click())
}
async function importMap(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  try {
    if (!canAddProject()) return
    let map: MindMap
    if (importFormat.value === 'json') {
      message.value = '正在读取导图和媒体文件…'
      map = await importProject(file)
      message.value = ''
    } else {
      if (file.size > 1024 * 1024) throw new Error('Markdown 文件不能超过 1 MB。')
      const content = await file.text()
      const title = file.name.replace(/\.(md|markdown)$/i, '').trim().slice(0, 80) || '导入的导图'
      map = { id: makeId(), title, updatedAt: Date.now(), root: parseMarkdown(content, title) }
    }
    projectDialog.value = { action: 'import', project: map }
  } catch (error) { message.value = error instanceof Error ? `导入失败：${error.message}` : '导入失败，请检查文件内容。' }
}
function openBasicSettings() { closeMenu(); Object.assign(preferencesDraft, preferences); basicSettingsOpen.value = true }
function saveBasicSettings() {
  Object.assign(preferences, preferencesDraft)
  view.value = preferences.defaultView
  basicSettingsOpen.value = false
  message.value = '基础设置已更新。'
}
function openSettings() { closeMenu(); modelDialog.value = 'settings' }
function saveSettings(value: ModelConfig, name: string) {
  const invoking = modelDialog.value !== 'settings'
  modelDialog.value = null
  Object.assign(config, value)
  if (invoking) void generate(value, name)
  else message.value = '模型设置已更新。'
}
function openNetworkSettings() { closeMenu(); networkSettingsOpen.value = true }
function closeNetworkSettings() { networkSettingsOpen.value = false }
function saveNetworkSettings(value: DownloadProxyConfig) { Object.assign(downloadProxy, value); closeNetworkSettings(); message.value = '下载代理设置已更新。' }
function showSuggestions(source: string, items: Suggestion[], mapId = activeId.value, targetId = selectedId.value, targetLabel = selectedNode.value?.content || '', sources: ResearchSource[] = []) {
  preview.value = { mapId, targetId, targetLabel, source, items, checked: items.map(() => true), sources }; message.value = ''
  nextTick(() => previewPanel.value?.scrollIntoView({ block: 'nearest' }))
}
function usePrompts() { if (selectedNode.value) showSuggestions('内置思考提示', offlineSuggestions(selectedNode.value.content, mode.value, instruction.value)) }
async function searchSources() {
  if (!selectedNode.value || researchLoading.value || loading.value) return
  const query = searchQuery.value.trim() || selectedNode.value.content
  const mapId = activeId.value, targetId = selectedId.value
  const currentController = new AbortController(); researchController = currentController
  researchLoading.value = true; research.value = null
  try {
    const response = await fetch('/api/research', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, signal: currentController.signal,
      body: JSON.stringify({ query }),
    })
    const data = await response.json()
    if (!response.ok) throw new Error(data.error || '资料搜索失败，请重试。')
    if (activeId.value === mapId && selectedId.value === targetId) research.value = data
  } catch (cause) {
    if ((cause as Error).name !== 'AbortError' && activeId.value === mapId && selectedId.value === targetId) {
      research.value = { query, status: 'error', provider: '', sources: [], message: cause instanceof TypeError ? '暂时无法搜索资料，请稍后再试。' : (cause as Error).message }
    }
  } finally { if (researchController === currentController) { researchLoading.value = false; researchController = null } }
}
async function generate(chosen: ModelConfig, name: string) {
  if (!activeMap.value || !selectedNode.value || loading.value || (webSearch.value && researchLoading.value)) return
  const mapId = activeId.value, targetId = selectedId.value, targetLabel = selectedNode.value.content
  const path = selectedPath.value, useWebSearch = webSearch.value, query = searchQuery.value.trim()
  controller = new AbortController(); const currentController = controller
  callLabel.value = name
  loading.value = true; message.value = ''; preview.value = null
  try {
    const response = await fetch('/api/brainstorm', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, signal: currentController.signal,
      body: JSON.stringify({ config: requestModelConfig(chosen), topic: targetLabel, mode: mode.value, instruction: instruction.value, context: markdown(activeMap.value.root).slice(0, 12000), path, webSearch: useWebSearch, searchQuery: useWebSearch ? query : '' }),
    })
    const data = await response.json()
    if (!response.ok) throw new Error(data.error || '生成失败，请检查模型设置。')
    if (!Array.isArray(data.suggestions) || !data.suggestions.length) throw new Error('模型没有返回可用建议，请重试。')
    if (activeId.value === mapId) {
      if (selectedId.value === targetId && useWebSearch && data.research) research.value = data.research
      showSuggestions(data.device ? `${name} · ${data.device}` : name, data.suggestions, mapId, targetId, targetLabel, data.research?.sources || [])
    }
  } catch (error) {
    if ((error as Error).name !== 'AbortError') message.value = error instanceof TypeError ? '暂时无法生成建议，请稍后重试或使用内置思考提示。' : (error as Error).message
  } finally { if (controller === currentController) { loading.value = false; controller = null } }
}
function applySuggestions() {
  if (!preview.value || !activeMap.value || preview.value.mapId !== activeId.value) return
  const targetId = preview.value.targetId
  const targetPath = findNodePath(activeMap.value.root, targetId)
  const target = targetPath.at(-1)
  if (!target) { message.value = '目标节点已不存在，请重新生成建议。'; preview.value = null; return }
  const additions = fromSuggestions(selectedSuggestions.value)
  const expanded = expandAncestors(activeMap.value.root, targetPath)
  const root = replaceNode(expanded, { ...target, children: [...target.children, ...additions], collapsed: false })
  try {
    normalizeTree(root, true)
  } catch { message.value = '加入后导图将超过 500 个节点或 12 层，请减少建议或选择更浅的节点。'; return }
  editor.value?.commitRoot(root, targetId)
  editor.value?.notify(`已加入 ${additions.length} 条建议，可随时撤销。`)
  preview.value = null
  message.value = ''
}
</script>

<style scoped>
.workspace { display: flex; flex-direction: column; width: 100%; min-height: 100vh; background: #f7f8fc; color: #2d3041; font-family: Inter, 'PingFang SC', 'Microsoft YaHei', sans-serif; font-size: 13px; }
.workspace.editing { height: 100dvh; min-height: 360px; }
.brand { display: flex; gap: 11px; align-items: center; font-size: 20px; font-weight: 750; letter-spacing: -.6px; white-space: nowrap; }
.brand span, .assistant-icon { display: grid; place-items: center; flex: none; line-height: 1; }
.brand span { border-radius: 11px; width: 36px; height: 36px; background: linear-gradient(130deg,#8868f0,#6646d5); color: white; }
.brand svg { width: 26px; height: 26px; stroke-width: 2.2px; }
.save-dot { display: inline-block; flex: none; border-radius: 50%; background: #64b197; }
.loading-workspace { display: grid; flex: 1; place-items: center; color: #9295a4; }
.load-error { max-width: 420px; padding: 24px; text-align: center; }
.load-error strong { color: #4a4c5c; font-size: 16px; }
.load-error p { margin: 10px 0 16px; font-size: 12px; line-height: 1.6; }
.load-error button, .save-error button { padding: 7px 12px; border: 1px solid #d9c3a9; border-radius: 6px; background: #fff; color: #8d6845; white-space: nowrap; }
.topbar { display: flex; align-items: center; justify-content: space-between; flex: 0 0 72px; gap: 12px; padding: 0 max(6%, calc((100% - 1160px) / 2)); border-bottom: 1px solid #e7e9f0; background: white; }
.editing .topbar { flex-basis: 64px; padding: 0 20px; }
.editing .top-button { border-color: transparent; color: #50576e; }
.editing .top-button:hover { border-color: #e4e2f1; }
.editing .top-button.ai { color: white; background: #7052d3; }
.editing .top-button.ai:hover, .editing .top-button.ai[aria-expanded=true] { background: #593cc1; }
.editing .settings span { display: none; }
.breadcrumb { display: flex; align-items: center; min-width: 0; gap: 11px; color: #a2a4b0; white-space: nowrap; }
.breadcrumb b { color: #d2d3dc; font-weight: 400; }
.breadcrumb button { border: none; background: none; color: inherit; }
.breadcrumb .back { display: flex; align-items: center; gap: 7px; color: #6355ac; }
.breadcrumb h1 { min-width: 0; color: #292e46; font-size: 16px; }
.breadcrumb h1 button { display: flex; align-items: center; max-width: 100%; gap: 11px; }
.breadcrumb h1 span { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.breadcrumb h1 button:hover { color: #7156cf; }
.breadcrumb h1 svg { color: #969ab0; flex: none; width: 14px; }
.top-actions { display: flex; align-items: center; gap: 8px; }
.save-status { display: flex; align-items: center; gap: 6px; margin-right: 9px; color: #999ca8; white-space: nowrap; font-size: 11px; }
.save-dot { margin-top: 0; width: 6px; height: 6px; }
.save-status.error .save-dot { background: #d47b65; }
.save-error { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 12px 28px 0; padding: 10px 12px; border: 1px solid #f1ddc6; border-radius: 8px; background: #fff8ef; color: #8d6845; font-size: 11px; line-height: 1.5; }
.save-error span { flex: 1 1 240px; }
.workspace .background-download { flex: none; top: 0; margin: 0; border-radius: 0; border-width: 0 0 1px; }
.feedback-bar { display: flex; align-items: center; gap: 10px; margin: 10px 28px 0; padding: 9px 12px; border: 1px solid #e9e5f6; border-radius: 8px; background: #faf9ff; color: #6f668e; font-size: 11px; line-height: 1.5; }
.feedback-bar span { flex: 1; }
.feedback-bar button { border: 0; background: transparent; color: #aaa4ba; font-size: 18px; line-height: 1; }
.top-button { display: flex; align-items: center; justify-content: center; gap: 7px; height: 36px; padding: 0 12px; border: 1px solid #e2e4ee; border-radius: 8px; background: #fff; color: #525971; white-space: nowrap; }
.top-button:hover, .top-button[aria-expanded="true"] { border-color: #ccc5ee; color: #6c59c6; background: #faf9ff; }
.top-button svg { width: 16px; }
.top-button.settings { border-color: transparent; }
.menu-anchor { position: relative; flex: none; }
.top-button .menu-chevron { width: 12px; color: #8b8c9f; }
.popup-menu, .context-menu { z-index: 20; width: 205px; padding: 6px; border: 1px solid #e8e7ef; border-radius: 10px; background: #fff; box-shadow: 0 12px 32px #34304720; }
.popup-menu { position: absolute; top: calc(100% + 8px); right: 0; }
.popup-menu button, .context-menu button { display: flex; align-items: center; gap: 10px; width: 100%; border: 0; border-radius: 6px; background: transparent; color: #555868; text-align: left; }
.popup-menu button { min-height: 48px; padding: 8px 9px; }
.popup-menu button:hover, .popup-menu button:focus-visible, .context-menu button:hover, .context-menu button:focus-visible { outline: none; background: #f4f1fc; color: #6c59c6; }
.popup-menu button > span:first-child, .context-menu button > span { display: inline-grid; flex: 0 0 20px; place-items: center; color: #9384c5; font-size: 15px; }
.popup-menu small { display: block; margin-top: 3px; color: #aaa8b6; font-size: 10px; font-weight: 400; }
.menu-divider { height: 1px; margin: 5px 4px; background: #eeeeF3; }
.context-menu { position: fixed; font-family: Inter, 'PingFang SC', 'Microsoft YaHei', sans-serif; }
.context-title { overflow: hidden; padding: 8px 10px 10px; color: #aaa6b6; font-size: 10px; text-overflow: ellipsis; white-space: nowrap; }
.context-menu button { height: 34px; padding: 0 9px; font-size: 12px; }
.context-menu button.danger, .context-menu button.danger > span { color: #c7756c; }
.context-menu button.danger:hover, .context-menu button.danger:focus-visible { background: #fff3f1; }
.view-switch { display: flex; flex: none; padding: 3px; border: 1px solid #e8e8ef; border-radius: 8px; background: #f6f6fb; }
.view-switch button { display: flex; align-items: center; justify-content: center; gap: 5px; height: 28px; min-width: 64px; border: 0; border-radius: 6px; background: transparent; color: #74778a; font-size: 12px; }
.view-switch button[aria-pressed="true"] { background: #fff; color: #6b59c4; box-shadow: 0 2px 6px #34344912; font-weight: 600; }
.view-switch svg { width: 16px; height: 16px; }
.editor-body { position: relative; display: flex; flex: 1; min-height: 0; isolation: isolate; }
.inspiration-panel { display: flex; flex-direction: column; flex: 0 0 330px; min-height: 0; background: white; border-left: 1px solid #e2e4ed; }
.panel-heading { display: flex; flex: 0 0 78px; align-items: center; gap: 10px; padding: 0 19px; border-bottom: 1px solid #efeff3; }
.assistant-icon { width: 37px; height: 37px; border-radius: 10px; background: #f0edfc; color: #806cd3; font-size: 23px; }
.panel-heading h2 { font-size: 14px; }
.panel-heading p { margin-top: 5px; color: #aaaab6; font-size: 10px; }
.panel-heading button { display: grid; place-items: center; width: 30px; height: 30px; margin-left: auto; border: none; background: transparent; border-radius: 7px; color: #777b8c; }
.panel-heading button:hover { background: #f2f0fb; }
.panel-scroll { flex: 1; min-height: 0; padding: 18px; overflow-y: auto; }
.focus-card { padding: 13px 14px; border: 1px solid #e9e5fa; border-radius: 9px; background: #faf9ff; }
.mini-label { color: #a6a1b7; font-size: 10px; }
.focus-title { display: flex; align-items: center; gap: 8px; margin-top: 9px; color: #554c7c; font-size: 12px; }
.focus-title span { color: #907cda; }
.focus-card p { overflow: hidden; margin-top: 7px; color: #b0acbc; text-overflow: ellipsis; white-space: nowrap; font-size: 10px; }
.panel-section { margin-top: 22px; }
.section-title { display: block; color: #505261; font-size: 12px; font-weight: 700; }
.section-title > span:not(.optional) { margin-left: 4px; color: #bdafea; }
.section-description { margin-top: 5px; color: #b1b2bd; font-size: 10px; }
.mode-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 12px; }
.mode-grid button { display: grid; grid-template-columns: 25px 1fr; grid-template-rows: 17px 16px; align-items: center; padding: 10px 7px; border: 1px solid #ebebf1; border-radius: 8px; background: #fff; color: #646675; text-align: left; }
.mode-grid button:hover, .mode-grid button.active { border-color: #b6a9e7; background: #faf9ff; }
.mode-grid button > span { grid-row: 1 / 3; color: #9481d9; font-size: 19px; text-align: center; }
.mode-grid button > span.questions { color: #d6a068; font-weight: 600; }
.mode-grid button > span.perspectives { color: #6dafaa; }
.mode-grid button > span.actions { color: #db8e9b; }
.mode-grid strong { font-size: 11px; }
.mode-grid small { color: #b0b1bd; font-size: 9px; }
.optional { margin-left: 5px; color: #b5b5c0; font-size: 10px; font-weight: 400; }
textarea { width: 100%; margin-top: 10px; padding: 10px 11px; resize: vertical; border: 1px solid #e9e9ef; border-radius: 8px; color: #555868; line-height: 1.6; font-size: 11px; }
textarea::placeholder, input::placeholder { color: #bdbdc7; }
.research-box { margin-top: 15px; padding: 11px; border: 1px solid #eae8f4; border-radius: 8px; background: #fcfbff; }
.research-toggle { display: flex; align-items: center; gap: 7px; color: #5c5772; font-size: 11px; font-weight: 700; cursor: pointer; }
.research-toggle input { margin: 0; accent-color: #7966d0; }
.research-box > p { margin: 7px 0 0; color: #9a98a8; font-size: 10px; line-height: 1.5; }
.search-label { display: block; margin: 10px 0 5px; color: #777487; font-size: 10px; }
.search-label span { color: #aaa8b7; }
.research-input { display: flex; gap: 5px; }
.research-input input { min-width: 0; flex: 1; height: 32px; padding: 0 8px; border: 1px solid #e7e5ef; border-radius: 6px; background: white; color: #555868; font-size: 10px; }
.research-input button { flex: none; padding: 0 9px; border: 1px solid #ddd7f1; border-radius: 6px; background: white; color: #7663bd; font-size: 10px; }
.research-results { margin-top: 12px; border-top: 1px solid #edebf5; padding-top: 10px; }
.research-heading { color: #615b7b; font-size: 11px; font-weight: 700; }
.research-heading small { display: block; overflow: hidden; margin-top: 4px; color: #aaa7b6; font-size: 10px; font-weight: 400; text-overflow: ellipsis; white-space: nowrap; }
.research-results ul { display: grid; gap: 9px; margin: 9px 0 0; padding: 0; list-style: none; }
.research-results li a, .more-research, .suggestion-sources a { color: #7461bd; font-size: 10px; text-decoration: none; overflow-wrap: anywhere; }
.research-results li a:hover, .more-research:hover, .suggestion-sources a:hover { text-decoration: underline; }
.research-results li small, .research-disclaimer, .research-message { display: block; margin-top: 3px; color: #9a98a7; font-size: 10px; line-height: 1.5; }
.more-research { display: inline-block; margin-top: 8px; }
.suggestion-sources { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 5px; }
.assistant-tip { display: flex; gap: 9px; margin-top: 12px; padding: 12px; border: 1px solid #f0edf8; border-radius: 8px; background: #fbfaff; color: #a29bab; }
.assistant-tip > span { color: #b5a6e5; font-size: 17px; }
.assistant-tip p { font-size: 10px; line-height: 1.8; }
.assistant-tip strong { color: #817b92; font-size: 10px; }
.preview { margin-top: 16px; padding-top: 15px; border-top: 1px solid #efeff3; }
.preview-heading { display: flex; justify-content: space-between; margin-bottom: 9px; }
.preview-heading strong { color: #5f567a; font-size: 12px; }
.preview-heading p { margin-top: 4px; color: #aaa6b5; font-size: 10px; }
.preview-heading button { align-self: flex-start; border: 0; background: transparent; color: #aaa; font-size: 19px; }
.suggestion { display: flex; gap: 8px; align-items: flex-start; margin-top: 7px; padding: 9px; border: 1px solid #ededf3; border-radius: 7px; color: #646575; font-size: 11px; line-height: 1.5; }
.suggestion input { margin-top: 2px; accent-color: #7966d0; }
.suggestion small { display: block; margin-top: 4px; color: #aaa6b3; font-size: 10px; }
.preview-actions { display: flex; gap: 8px; margin-top: 12px; }
.preview-actions button { height: 32px; padding: 0 12px; border: 1px solid #e8e7ed; border-radius: 6px; background: #fff; color: #7b7b89; font-size: 10px; }
.preview-actions .apply-button { flex: 1; border-color: #7866cb; background: #7866cb; color: #fff; }
.panel-bottom { padding: 13px 18px 17px; border-top: 1px solid #efeff3; background: #fff; }
.call-heading { display: flex; align-items: center; justify-content: space-between; margin-bottom: 10px; font-size: 12px; color: #45485b; }
.offline-button { padding: 3px 0; border: 0; color: #7461bd; background: transparent; font-size: 11px; }
.offline-button:hover { text-decoration: underline; }
.call-options { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
.call-options button, .calling { display: flex; align-items: center; justify-content: center; gap: 8px; min-height: 56px; padding: 7px; border: 1px solid #ded8fa; border-radius: 10px; background: #f6f4ff; color: #644ac6; text-align: left; font-size: 13px; font-weight: 600; }
.call-options button:hover:enabled { border-color: #9074dc; background: #eeebff; }
.call-options button:last-child { color: #266aab; background: #f2f7ff; border-color: #d7e6fb; }
.call-options button:last-child:hover:enabled { border-color: #86b6ed; background: #e7f1ff; }
.call-options button svg { width: 20px; height: 20px; }
.call-options small { display: block; margin-top: 3px; font-size: 10px; font-weight: 400; }
.calling, .preview-heading strong { overflow-wrap: anywhere; }
.calling { font-size: 12px; }
.preference-check { display: flex; align-items: center; gap: 8px; margin-top: 20px; font-weight: 400; }
.preference-check input { width: 15px; height: 15px; margin: 0; accent-color: #7461cd; }
@media (min-width: 1200px) {
  .editing .topbar { display: grid; grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr); }
  .editing .top-actions { justify-self: end; }
}
@media (max-width: 1180px) {
  .topbar { padding: 0 4%; }
  .editing .top-actions { gap: 4px; }
  .editing .top-button { padding: 0 7px; }
  .editing .top-button .menu-chevron, .editing .top-button span { display: none; }
}
@media (max-width: 940px) {
  .inspiration-panel { position: absolute; width: min(340px, 100%); top: 0; bottom: 0; right: 0; z-index: 7; box-shadow: -12px 0 32px #32314a13; }
  .editing .topbar { padding: 0 12px; }
  .save-status { font-size: 11px; margin-right: 0; }
  .editing .top-button { font-size: 12px; gap: 4px; }
}
@media (max-width: 780px) {
  .brand { font-size: 16px; gap: 7px; }
  .brand span { height: 31px; width: 31px; }
  .topbar, .editing .topbar { flex-basis: auto; gap: 6px; padding-block: 10px; flex-wrap: wrap; }
  .breadcrumb { flex: 1; }
  .breadcrumb h1 { font-size: 14px; }
  .top-actions { gap: 4px; }
  .top-button { padding: 0 8px; font-size: 12px; gap: 4px; }
  .top-button.settings span, .editing .top-button:not(.settings):not(.ai) svg { display: none; }
  .editing .top-button:not(.settings) span { display: inline; }
  .save-status { margin-right: auto; font-size: 10px; }
  .save-error, .feedback-bar { margin: 6px 10px; }
  .editing .top-actions { width: 100%; }
  .editing .popup-menu { position: fixed; top: 96px; right: 4%; }
}
@media (max-width: 410px) {
  .editing .top-button { padding: 0 4px; }
  .view-switch button { min-width: 54px; }
  .editing .top-button.ai svg { display: none; }
}
</style>
