<template>
  <WorkspaceDialog heading-id="project-heading" :title="labels[action][0]" :submit-label="labels[action][1]" :disabled="!!error"
    description="每个项目在 draft 下独立保存，媒体文件随项目一起管理。" @close="$emit('close')" @save="submit">
    <label for="project-title">项目名称</label>
    <input id="project-title" ref="input" v-model="name" maxlength="80" required autocomplete="off"
      :aria-invalid="!!error" aria-describedby="save-location">
    <fieldset v-if="action === 'create'">
      <legend>导图结构</legend>
      <button v-for="(label, key) in layouts" :key="key" type="button" :aria-pressed="layout === key" @click="layout = key">
        <AppIcon :name="key"/>{{ label }}
      </button>
    </fieldset>
    <div id="save-location">
      <AppIcon name="folder"/>
      <div>{{ unchanged ? '保存位置' : '预计保存位置' }}<strong>draft/{{ folder }}/project.json</strong>
        <small v-if="mediaCount">另有 {{ mediaCount }} 个媒体文件保存在同目录的 media/ 下</small></div>
    </div>
    <div v-if="error" role="alert">{{ error }}</div>
  </WorkspaceDialog>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { availableName, folderName, layouts, type MindMap } from '../utils/mindmap'
import { collectMedia } from '../utils/media'
import WorkspaceDialog from './WorkspaceDialog.vue'
import AppIcon from './AppIcon.vue'

const props = defineProps<{
  action: 'create' | 'save' | 'rename' | 'copy' | 'import'
  project: MindMap
  projects: MindMap[]
  folders: Record<string, string>
}>()
const emit = defineEmits<{ close: [], save: [name: string, layout: MindMap['layout']] }>()
const mediaCount = computed(() => collectMedia([props.project.root]).size)
const layout = ref(props.project.layout || 'mindmap')
const labels = {
  create: ['新建项目', '创建并打开'],
  save: ['保存项目', '保存'],
  rename: ['重命名项目', '保存'],
  copy: ['复制项目', '创建副本'],
  import: ['导入项目', '导入并打开'],
}
const input = ref<HTMLInputElement>()
const current = props.action === 'save' || props.action === 'rename'
const suggestName = (title: string) => availableName(title, props.projects, props.project.id, props.folders)
const name = ref(current ? props.project.title : suggestName(props.project.title))
const title = computed(() => name.value.trim())
const unchanged = computed(() => current && title.value === props.project.title)
const folder = computed(() => {
  const saved = props.folders[props.project.id]
  if (current && saved && folderName(props.project.title).toLowerCase() === folderName(title.value).toLowerCase()) return saved
  return title.value ? folderName(title.value) : '项目名'
})
const error = computed(() => {
  if (!title.value) return '请输入项目名称。'
  if (unchanged.value) return ''
  if (folderName(title.value) !== title.value) return '请使用有效的文件夹名称，避免保留名、特殊字符和末尾的点。'
  if (suggestName(title.value) !== title.value) return '项目名称已存在，请换一个名称。'
  return ''
})
onMounted(() => { input.value?.focus(); input.value?.select() })
function submit() {
  if (error.value) { input.value?.focus(); return }
  emit('save', title.value, props.action === 'create' ? layout.value : props.project.layout)
}
</script>

<style scoped>
fieldset { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 6px; margin-top: 20px; border: 0; }
legend { margin-bottom: 8px; color: #555766; font-size: 12px; font-weight: 600; }
fieldset button { display: grid; justify-items: center; gap: 6px; padding: 9px 0; border: 1px solid #e4e6ef; border-radius: 9px; background: white; font-size: 12px; color: #565971; }
fieldset button[aria-pressed=true] { color: #6846c6; border-color: #8971db; background: #f5f2ff; }
fieldset button:hover { border-color: #8971db; }
fieldset button svg { width: 34px; height: 30px; stroke-width: 1.4; }
@media (max-width: 430px) { fieldset { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
#save-location { display: flex; align-items: center; gap: 12px; margin-top: 16px; padding: 14px; background: #f5f4fd; border-radius: 10px; color: #74699f; font-size: 12px; }
svg { flex: none; width: 23px; height: 23px; }
small { display: block; margin-top: 5px; font-size: 11px; line-height: 1.5; }
strong { display: block; margin-top: 5px; color: #473e69; overflow-wrap: anywhere; font-weight: 500; }
</style>
