<template>
  <WorkspaceDialog heading-id="project-heading" :class="template" :title="scenario?.title ?? labels[action][0]"
    :submit-label="scenario?.submit ?? labels[action][1]" :disabled="!!(error || listError)"
    :description="scenario?.description ?? '每个项目在 draft 下独立保存，媒体文件随项目一起管理。'" @close="$emit('close')" @save="submit">
    <div v-if="scenario" class="structure">
      <AppIcon :name="layout"/><b>{{ layouts[layout] }}</b>
      <span v-for="branch in project.root.children" :key="branch.id">{{ branch.role === 'chapter' && chapter.trim() || branch.content }}</span>
    </div>
    <label for="project-title">{{ template === 'notes' ? '书名（项目名称）' : '项目名称' }}</label>
    <input id="project-title" ref="input" v-model="name" maxlength="80" required autocomplete="off"
      :aria-invalid="!!error" aria-describedby="save-location">
    <div v-if="template === 'notes'" class="book">
      <div>
        <label for="book-author">作者 <span>选填</span></label>
        <input id="book-author" v-model="author" maxlength="80" autocomplete="off" placeholder="作者姓名">
      </div>
      <div>
        <label for="book-chapter">起始章节 <span>选填</span></label>
        <input id="book-chapter" v-model="chapter" maxlength="80" autocomplete="off" placeholder="例如，第一章 观察">
      </div>
    </div>
    <template v-else-if="template">
      <label for="template-focus">{{ isPlan ? '交付目标' : '中心问题' }} <span>选填</span></label>
      <input id="template-focus" v-model="focusText" maxlength="160" autocomplete="off"
        :placeholder="isPlan ? '例如，月底前发布首个可试用版本' : '想解决什么问题？留空时使用项目名称'">
      <label for="template-items">{{ isPlan ? '待办清单' : '初始想法' }} <span>选填 · 每行一条，最多 8 条</span></label>
      <textarea id="template-items" ref="list" v-model="entries" rows="3" :aria-invalid="!!listError"
        :placeholder="isPlan ? '留空使用预设任务。也可以填入自己的任务，例如\n绘制原型\n邀请用户试用' : '随手写下想法，稍后也可以在灵感池里继续添加。'" />
    </template>
    <fieldset v-else-if="action === 'create'">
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
    <div v-if="error || listError" role="alert">{{ error || listError }}</div>
  </WorkspaceDialog>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { availableName, folderName, layouts, type MindMap, type TemplateSeed } from '../utils/mindmap'
import { collectMedia } from '../utils/media'
import WorkspaceDialog from './WorkspaceDialog.vue'
import AppIcon from './AppIcon.vue'

const props = defineProps<{
  action: 'create' | 'save' | 'rename' | 'copy' | 'import'
  project: MindMap
  projects: MindMap[]
  folders: Record<string, string>
}>()
const emit = defineEmits<{ close: [], save: [name: string, layout: MindMap['layout'], seed?: TemplateSeed] }>()
const mediaCount = computed(() => collectMedia([props.project.root]).size)
const layout = ref(props.project.layout || 'mindmap')
const labels = {
  create: ['新建项目', '创建并打开'],
  save: ['保存项目', '保存'],
  rename: ['重命名项目', '保存'],
  copy: ['复制项目', '创建副本'],
  import: ['导入项目', '导入并打开'],
}
const scenarios = {
  ideas: {
    title: '头脑风暴', submit: '开始构思', description: '围绕一个问题收集想法，换个角度再筛选可行方案。',
  },
  plan: {
    title: '项目规划', submit: '开始规划', description: '确定要交付的成果，再把任务从待办推进到完成。',
  },
  notes: {
    title: '读书笔记', submit: '开始阅读', description: '按章节整理观点、原文摘录和自己的感想。',
  },
}
const template = props.action === 'create' ? props.project.template : undefined
const scenario = template ? scenarios[template] : undefined
const isPlan = template === 'plan'
const author = ref('')
const chapter = ref('')
const focusText = ref('')
const list = ref<HTMLTextAreaElement>()
const entries = ref('')
const items = computed(() => entries.value.split(/\r?\n/).map(line => line.trim()).filter(Boolean))
const listError = computed(() => {
  if (items.value.length > 8) return '一次最多添加 8 条，创建后可继续添加。'
  if (items.value.some(line => line.length > 160)) return '每条内容不能超过 160 个字符。'
  return ''
})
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
  if (listError.value) { list.value?.focus(); return }
  if (!template) return emit('save', title.value, props.action === 'create' ? layout.value : props.project.layout)
  const seed = template === 'notes' ? { author: author.value.trim(), chapter: chapter.value.trim() }
    : isPlan ? { goal: focusText.value.trim(), items: items.value }
    : { question: focusText.value.trim(), items: items.value }
  emit('save', title.value, layout.value, seed)
}
</script>

<style scoped>
.ideas { --accent: #6846c6; }
.plan { --accent: #235fb7; }
.notes { --accent: #117b68; }
.structure { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; border-radius: 9px; padding: 10px 12px; font-size: 12px; color: var(--accent); background: color-mix(in srgb, var(--accent) 7%, white); }
.structure b { border-right: 1px solid color-mix(in srgb, var(--accent) 25%, white); padding-right: 12px; margin-right: 4px; }
.structure span { max-width: 11em; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.structure span + span::before { content: '·'; margin-right: 8px; }
label span { font-weight: 400; color: #71778d; margin-left: 5px; }
.book { display: grid; grid-template-columns: 2fr 3fr; gap: 12px; }
textarea { display: block; width: 100%; padding: 9px 11px; resize: vertical; min-height: 78px; font: inherit; font-size: 12px; line-height: 1.6; border: 1px solid #e2e2eb; color: #4a4d5c; border-radius: 7px; }
:is(.ideas, .plan, .notes) :is(input, textarea):focus-visible { outline-color: var(--accent); }
:is(.ideas, .plan, .notes) :deep(.modal-actions .primary) { border-color: var(--accent); background: var(--accent); }
.structure ~ #save-location { background: #f7f8fb; color: #71778d; }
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
