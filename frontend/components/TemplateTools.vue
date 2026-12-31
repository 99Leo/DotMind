<template>
  <div class="workflow" :class="project.template" :aria-label="title" role="group">
    <template v-if="project.template === 'ideas'">
      <span class="summary"><AppIcon name="spark"/>灵感池 <b>{{ poolSize }}</b></span>
      <form class="capture" @submit.prevent="capture">
        <input ref="ideaField" v-model="idea" aria-label="快速记录想法" placeholder="写下想法，按 Enter 连续添加" maxlength="160" autocomplete="off">
        <button type="submit" :disabled="!idea.trim()" aria-label="记录想法" title="记录想法"><AppIcon name="plus"/></button>
      </form>
      <button class="action" :disabled="!candidate" title="选中灵感池或入选方案下的想法，连同子主题一起移动"
        @click="transferIdea">
        <AppIcon :name="chosen ? 'back' : 'star'"/>{{ chosen ? '放回灵感池' : '选入方案' }}
      </button>
      <span class="count" aria-live="polite">已选 {{ shortlistSize }}</span>
    </template>

    <template v-else-if="project.template === 'plan' && plan">
      <span class="summary" aria-live="polite">
        <span class="ring" :style="{ '--percent': plan.percent + '%' }"/>{{ plan.percent }}%
        <span class="count">完成 {{ plan.completed }}/{{ plan.tasks.size }}</span>
      </span>
      <div v-if="stage" class="stages" aria-label="任务状态">
        <button v-for="key in stages" :key="key" :class="key" :aria-pressed="stage === key"
          @click="stage !== key && apply(() => placeIn(project.root, key, selected.id))">{{ columnName(key) }}</button>
      </div>
      <span v-else class="tip">选中任务切换状态，或拖到对应栏</span>
      <button class="primary" @click="open('task')"><AppIcon name="plus"/>添加任务</button>
    </template>

    <template v-else>
      <span class="summary"><AppIcon name="book"/>章节</span>
      <select v-if="chapter" :value="chapter.id" aria-label="定位章节"
        @change="$emit('locate', ($event.target as HTMLSelectElement).value)">
        <option v-for="item in chapters" :value="item.id" :key="item.id">{{ item.content }}</option>
      </select>
      <button @click="open('chapter')"><AppIcon name="plus"/>新增章节</button>
      <button :disabled="!chapter" @click="open('thought')"><AppIcon name="edit"/>写感想</button>
      <button class="primary" :disabled="!chapter" @click="open('quote')"><AppIcon name="quote"/>记摘录</button>
    </template>
  </div>

  <dialog v-if="mode" ref="dialog" class="entry" :class="project.template" aria-labelledby="entry-title" @close="mode = null">
    <form @submit.prevent="submit">
      <h2 id="entry-title">{{ forms[mode].title }}</h2>
      <p v-if="mode === 'task'">新任务会加入「{{ columnName('todo') }}」，可拖动任务调整状态。</p>
      <p v-else-if="mode === 'chapter'">新章节将排在现有章节之后。</p>
      <p v-else>记在「{{ parentNote?.content }}」下</p>
      <label v-if="mode === 'task' || mode === 'chapter'">{{ forms[mode].label }}
        <input v-model="text" autofocus required :maxlength="mode === 'chapter' ? 80 : 160"
          :placeholder="mode === 'chapter' ? '例如，第二章 观察与记录' : '例如，邀请首批用户试用'">
      </label>
      <div v-if="mode === 'task'" class="pair">
        <label>负责人 <small>选填</small><input v-model.trim="owner" maxlength="40" placeholder="姓名"></label>
        <label>截止日期 <small>选填</small><input type="date" v-model="due"></label>
      </div>
      <template v-if="mode === 'quote' || mode === 'thought'">
        <label>{{ forms[mode].label }}
          <textarea v-model="text" autofocus required :maxlength="mode === 'quote' ? 148 : 160"
            :placeholder="mode === 'quote' ? '摘录书中的一句话' : '这段内容让我想到什么？'"/>
        </label>
        <template v-if="mode === 'quote'">
          <label>页码 <small>选填</small><input v-model="page" inputmode="numeric" pattern="[0-9]{1,6}" maxlength="6" placeholder="例如，32"></label>
          <label>我的感想 <small>选填</small><textarea v-model.trim="thought" maxlength="160" placeholder="与这段原文一起保存"/></label>
        </template>
      </template>
      <p v-if="error" role="alert">{{ error }}</p>
      <footer>
        <button type="button" @click="dialog?.close()">取消</button>
        <button class="primary" type="submit" :disabled="!text.trim()">{{ forms[mode].save }}</button>
      </footer>
    </form>
  </dialog>
</template>

<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { makeNode, sections, type MindMap, type MindNode } from '../utils/mindmap'
import { addChapter, addReadingNote, newTask, placeIn, stages, type Change, type Stage, type planState } from '../utils/templateActions'
import AppIcon from './AppIcon.vue'

const props = defineProps<{ project: MindMap, path: MindNode[], plan?: ReturnType<typeof planState> }>()
const emit = defineEmits<{
  apply: [change: Change, focus: boolean], locate: [id: string], notify: [text: string]
}>()
const title = computed(() => ({ ideas: '头脑风暴', plan: '任务进度', notes: '读书笔记' })[props.project.template!])
const selected = computed(() => props.path.at(-1) ?? props.project.root)
const stage = computed(() => props.plan?.tasks.get(selected.value.id))
const columnName = (key: Stage) => props.project.root.children.find(node => node.role === key)?.content ?? sections[key]
const chapters = computed(() => props.project.root.children.filter(node => node.role === 'chapter'))
const chapter = computed(() => props.path[1]?.role === 'chapter' ? props.path[1] : chapters.value[0])
const idea = ref('')
const ideaField = ref<HTMLInputElement>()
const chosen = computed(() => props.path[1]?.role === 'shortlist')
const candidate = computed(() => props.path.length === 3 && (chosen.value || props.path[1].role === 'pool'))
const size = (role: string) => props.project.root.children.reduce((sum, node) => sum + (node.role === role ? node.children.length : 0), 0)
const poolSize = computed(() => size('pool'))
const shortlistSize = computed(() => size('shortlist'))

const forms = {
  task: { title: '添加任务', label: '任务名称', save: '加入待办' },
  chapter: { title: '新增章节', label: '章节名称', save: '创建章节' },
  quote: { title: '记摘录', label: '原文', save: '保存摘录' },
  thought: { title: '写感想', label: '感想', save: '保存感想' },
}
const mode = ref<keyof typeof forms | null>(null)
const parentNote = computed(() => mode.value === 'thought' && selected.value.role === 'quote' ? selected.value : chapter.value)
const dialog = ref<HTMLDialogElement>()
const error = ref('')
const text = ref('')
const owner = ref('')
const due = ref('')
const thought = ref('')
const page = ref('')

function apply(change: () => Change, focus = true) {
  try {
    emit('apply', change(), focus)
    return true
  } catch (err) {
    const message = (err as Error).message
    if (mode.value) error.value = message
    else emit('notify', message)
    return false
  }
}

function capture() {
  const label = idea.value.trim()
  if (label && apply(() => placeIn(props.project.root, 'pool', makeNode(label)), false)) {
    idea.value = ''
    ideaField.value?.focus()
  }
}
function transferIdea() {
  if (candidate.value) apply(() => placeIn(props.project.root, chosen.value ? 'pool' : 'shortlist', selected.value.id))
}
async function open(kind: keyof typeof forms) {
  mode.value = kind
  text.value = owner.value = due.value = thought.value = page.value = error.value = ''
  await nextTick()
  dialog.value?.showModal()
}
function submit() {
  const label = text.value.trim()
  if (!label) return
  const root = props.project.root
  if (apply(() => {
    if (mode.value === 'task') return placeIn(root, 'todo', newTask(label, owner.value, due.value))
    if (mode.value === 'chapter') return addChapter(root, label)
    if (!parentNote.value) throw new Error('请先创建一个章节。')
    return mode.value === 'quote' ? addReadingNote(root, parentNote.value.id, thought.value, label, page.value)
      : addReadingNote(root, parentNote.value.id, label)
  })) dialog.value?.close()
}
</script>

<style scoped>
.ideas { --accent: #6945cc; }
.plan { --accent: #2666bd; }
.notes { --accent: #137a65; }
.workflow, .summary, button, .capture, .stages, footer { display: flex; align-items: center; }
.workflow {
  position: absolute; z-index: 3; left: 50%; bottom: 14px; transform: translateX(-50%);
  padding: 7px; gap: 6px; background: white; border: 1px solid #e0e4ee;
  box-shadow: 0 4px 16px #2739530d; border-radius: 14px; font-size: 13px; white-space: nowrap;
}
.summary { gap: 6px; color: var(--accent); font-weight: 600; padding: 0 8px; font-variant-numeric: tabular-nums; }
.summary b { font-size: 12px; }
.count, .tip { color: #656f86; font-size: 12px; font-weight: 400; padding: 0 7px; }
.ring { width: 19px; height: 19px; border-radius: 50%; background: radial-gradient(white 48%, transparent 51%), conic-gradient(var(--accent) var(--percent), #e3eaf6 0); }
button { justify-content: center; border: none; background: transparent; font: inherit; gap: 5px; padding: 0 11px; height: 34px; border-radius: 8px; color: #454f63; }
button:hover:enabled, .stages [aria-pressed=true] { color: var(--accent); background: color-mix(in srgb, var(--accent) 9%, white); }
button.primary, .capture button { background: var(--accent); color: white; }
button.primary:hover:enabled, .capture button:hover:enabled { background: color-mix(in srgb, var(--accent) 88%, black); color: white; }
button svg { width: 16px; height: 16px; }
.capture, select { background: #f7f8fc; height: 35px; border: 1px solid #e4e6f0; border-radius: 8px; color: #31394b; }
.capture { width: 245px; padding: 3px; }
.capture input { width: 0; flex: 1; background: transparent; padding: 0 7px; border: none; font-size: 12px; outline: none; }
.capture:focus-within { border-color: var(--accent); }
.capture button { width: 27px; height: 27px; border-radius: 6px; padding: 0; }
select { width: 145px; padding: 0 8px; text-overflow: ellipsis; }
.stages { gap: 2px; }
.stages button { display: block; max-width: 88px; overflow: hidden; text-overflow: ellipsis; }
.stages .done { --accent: #11775e; }
.entry { position: fixed; margin: auto; width: min(424px, 94%); padding: 24px; border: none; border-radius: 16px; color: #30364e; box-shadow: 0 20px 70px #20263e40; }
.entry::backdrop { background: #27294163; }
h2 { font-size: 18px; }
p { font-size: 12px; line-height: 1.6; color: #666e84; margin-top: 7px; overflow-wrap: anywhere; }
p[role=alert] { color: #ae334d; }
label { display: block; font-size: 12px; font-weight: 600; margin-top: 17px; }
small { font-size: 11px; font-weight: 400; color: #838da1; }
.entry input, textarea { display: block; width: 100%; border: 1px solid #dcdfea; border-radius: 8px; margin-top: 7px; font: inherit; font-weight: 400; font-size: 13px; color: inherit; padding: 9px; }
.entry :is(input,textarea):focus-visible { outline-color: var(--accent); }
.entry input { height: 38px; }
textarea { height: 86px; line-height: 1.55; resize: vertical; }
.pair { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
footer { justify-content: flex-end; gap: 10px; margin-top: 22px; }
@container editor (max-width: 1000px) { .workflow { bottom: 68px; } }
@container editor (max-width: 560px) {
  .workflow { max-width: 96%; overflow: auto; }
  .summary svg, .tip, .count { display: none; }
  button { padding: 0 6px; }
  .capture { min-width: 150px; width: auto; }
  select { width: 90px; }
}
</style>
