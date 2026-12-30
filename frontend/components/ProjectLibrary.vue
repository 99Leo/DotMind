<template>
  <main class="library">
    <section aria-labelledby="quick-title">
      <h2 id="quick-title">快速开始</h2>
      <div class="templates">
        <button v-for="item in projectTemplates" :key="item.id" :class="item.id" @click="$emit('create', item.id)">
          <span><strong>{{ item.title }}</strong><small>{{ item.subtitle }}</small></span>
          <svg v-if="item.id === 'blank'" viewBox="0 0 102 80" fill="none" aria-hidden="true">
            <g stroke="#fff" stroke-opacity=".22">
              <circle cx="56" cy="40" r="36"/><circle cx="56" cy="40" r="50"/><circle cx="56" cy="40" r="65"/>
            </g>
            <circle cx="56" cy="40" r="22" fill="white" />
            <path d="M56 30v20M46 40h20" stroke="#7154df" stroke-linecap="round" stroke-width="2.7"/>
          </svg>
          <svg v-else-if="item.id === 'ideas'" viewBox="0 0 102 80" aria-hidden="true">
            <g stroke="#9981e6" stroke-width="2" fill="none">
              <path d="M19 19c14 0 9 21 30 21s15-21 33-21M18 61c19 0 10-21 31-21s17 21 35 21"/>
              <path d="M50 13v54" stroke-dasharray="4 3"/>
            </g>
            <g fill="#b8a8f4"><rect x="3" y="13" width="24" height="12" rx="5"/><rect x="72" y="55" width="26" height="12" rx="5"/></g>
            <g fill="#8e73e8"><circle cx="51" cy="11" r="5"/><circle cx="51" cy="68" r="5"/><rect x="74" y="13" width="22" height="12" rx="5"/><rect x="5" y="55" width="22" height="12" rx="5"/></g>
            <rect x="32" y="29" width="38" height="22" rx="8" fill="#7253d3" stroke="white" stroke-width="2"/>
          </svg>
          <svg v-else-if="item.id === 'plan'" viewBox="0 0 102 80" aria-hidden="true">
            <g fill="none" stroke="#80aafa" stroke-width="2"><path d="M52 23v14m-36 9v-4q0-6 6-6h58q6 0 6 6v4M52 36v10"/><path d="M16 55v12m36-12v12m34-12v12" stroke-dasharray="3 3"/></g>
            <rect x="32" y="9" width="40" height="17" rx="6" fill="#4c83e7" stroke="white" stroke-width="2"/>
            <g fill="#8eb6ff"><rect x="3" y="45" width="26" height="13" rx="4"/><rect x="73" y="45" width="26" height="13" rx="4"/></g>
            <rect x="39" y="45" width="26" height="13" rx="4" fill="#5f94f5"/>
            <path d="M9 68h14m22 0h14m20 0h14" stroke="#8eb6ff" stroke-width="4" stroke-linecap="round"/>
          </svg>
          <svg v-else viewBox="0 0 102 80" aria-hidden="true">
            <path d="M24 40h28m0-24h-5q-9 0-9 10v28q0 10 9 10h5" stroke="#59b29d" stroke-width="2" fill="none"/>
            <rect x="2" y="30" width="27" height="20" rx="6" fill="#259e88" stroke="white" stroke-width="2"/>
            <g v-for="n in 3" :key="n" :transform="'translate(52 ' + (24*n-8) + ')'">
              <rect y="-6" width="14" height="12" rx="4" fill="#51bba3"/>
              <path d="M20 -3h21m-21 6h14" stroke="#80cbba" stroke-width="3.5" stroke-linecap="round"/>
            </g>
          </svg>
        </button>
      </div>
    </section>

    <section aria-labelledby="library-title">
      <div class="library-toolbar">
        <h1 id="library-title">我的项目 <span>{{ projects.length }}</span></h1>
        <div v-if="projects.length" class="filters">
          <label class="search"><AppIcon name="search"/><input v-model="query" aria-label="搜索项目" placeholder="搜索项目" type="search"></label>
          <label class="sort"><AppIcon name="sort"/><select v-model="sort" aria-label="项目排序"><option value="time">最近修改</option><option value="title">项目名称</option></select><AppIcon name="down"/></label>
          <div class="display" role="group" aria-label="项目显示方式">
            <button aria-label="网格视图" title="网格视图" :aria-pressed="!list" @click="list = false"><AppIcon name="grid" /></button>
            <button aria-label="列表视图" title="列表视图" :aria-pressed="list" @click="list = true"><AppIcon name="list" /></button>
          </div>
        </div>
      </div>
      <div v-if="visible.length" class="projects" :class="{ list }">
        <article v-for="project in visible" :key="project.id" @contextmenu.prevent="$emit('context', $event, project.id)" @keydown="$emit('itemKey', $event, project.id)">
          <button class="map-select" :aria-label="'打开项目 ' + project.title" @click="$emit('open', project.id)">
            <span v-if="!list" class="thumbnail"><ProjectPreview :project="project" /></span>
            <span class="details">
              <span class="file-icon"><AppIcon name="map" /></span>
              <span class="summary">
                <strong :title="project.title">{{ project.title }}</strong>
                <small :title="folders[project.id] ? 'draft/' + folders[project.id] + '/project.json' : undefined">{{ countNodes(project.root) }} 个节点<span>·</span>{{ modified(project.updatedAt) }}</small>
              </span>
            </span>
          </button>
          <button class="map-more" :aria-label="project.title + ' 的操作'" aria-haspopup="menu" :aria-expanded="contextId === project.id" @click.stop="$emit('context', $event, project.id)">⋯</button>
        </article>
      </div>
      <div v-else class="empty">
        <AppIcon :name="projects.length ? 'search' : 'folder'" />
        <strong>{{ projects.length ? '没有匹配的项目' : '还没有项目' }}</strong>
        <button v-if="projects.length" @click="query = ''">清除搜索</button>
        <p v-else>从上方选择空白导图或模板，也可以导入已有文件。</p>
      </div>
      <p class="storage"><AppIcon name="folder" />本地保存位置 <code>draft/项目名/project.json</code></p>
    </section>
  </main>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { countNodes, projectTemplates, type MindMap, type ProjectTemplate } from '../utils/mindmap'
import AppIcon from './AppIcon.vue'
import ProjectPreview from './ProjectPreview.vue'

const props = defineProps<{ projects: MindMap[], folders: Record<string, string>, contextId: string }>()
defineEmits<{
  create: [template: ProjectTemplate]
  open: [id: string]
  context: [event: MouseEvent, id: string]
  itemKey: [event: KeyboardEvent, id: string]
}>()
const list = ref(false)
const query = ref('')
const sort = ref<'time' | 'title'>('time')
const visible = computed(() => {
  const term = query.value.trim().toLowerCase()
  return props.projects.filter(p => p.title.toLowerCase().includes(term)).sort((a, b) =>
    sort.value === 'time' ? b.updatedAt - a.updatedAt : a.title.localeCompare(b.title, 'zh-CN', { numeric: true }))
})
const date = new Intl.DateTimeFormat('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
function modified(timestamp: number) {
  return timestamp <= 8640000000000000 ? date.format(timestamp) : '未知时间'
}
</script>

<style scoped>
.library { width: min(1160px, 88%); margin: 0 auto; padding: 44px 0 60px; color: #22273c; }
section + section { margin-top: 44px; }
h1, h2 { font-size: 21px; letter-spacing: -.5px; }
button { border: 0; background: none; color: inherit; }
.templates, .projects { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 18px; margin-top: 20px; }
.templates button { position: relative; display: flex; align-items: center; justify-content: space-between; min-height: 120px; overflow: hidden; padding: 0 16px 0 22px; border-radius: 15px; text-align: left; transition: transform .18s, box-shadow .18s; }
.templates .blank { color: #fff; background: linear-gradient(115deg,#755cea,#6948d5); box-shadow: 0 6px 14px #724fd023; }
.ideas { background: #eee9ff; color: #493584; }
.plan { background: #e4efff; color: #285191; }
.notes { background: #def5ef; color: #206856; }
.templates span { z-index: 1; flex: none; }
.templates strong { font-size: 16px; }
.templates small { display: block; margin-top: 7px; font-size: 12px; opacity: .77; }
.templates svg { width: 43%; overflow: visible; }
.templates button:hover, .projects article:hover { transform: translateY(-2px); box-shadow: 0 6px 22px #32246812; }
.library-toolbar, h1, .filters, .search, .sort, .display, .details, .storage { display: flex; align-items: center; }
.library-toolbar { justify-content: space-between; gap: 12px; min-height: 38px; }
h1 span { margin-left: 9px; padding: 2px 8px; border-radius: 7px; background: #ebe9f6; color: #6e5eba; font-size: 13px; font-weight: 600; }
.filters { gap: 12px; color: #62697c; }
.search, .sort, .display { height: 37px; border-radius: 9px; background: #fff; border: 1px solid #e3e5ee; }
.search { gap: 8px; padding: 0 11px; color: #858ba0; }
.search:focus-within, .sort:focus-within { border-color: #9884ed; box-shadow: 0 0 0 2px #856dff17; }
.search input { min-width: 0; width: 165px; color: #272b3d; }
input, select { height: 100%; border: none; outline: none; background: transparent; }
input::placeholder { color: #9398aa; }
.sort { position: relative; }
.sort svg { position: absolute; width: 16px; pointer-events: none; }
.sort svg:first-child { left: 10px; }
.sort svg:last-child { right: 9px; width: 13px; }
.sort select { padding: 0 29px 0 32px; color: inherit; appearance: none; cursor: pointer; }
.display { padding: 3px; gap: 2px; }
.display button, .file-icon { display: grid; place-items: center; border-radius: 6px; }
.display button { width: 32px; height: 29px; color: #858aa1; }
.display button[aria-pressed="true"], .file-icon, .map-more:hover, .map-more[aria-expanded="true"] { background: #f0edff; color: #7054d9; }
.projects article { position: relative; min-width: 0; border: 1px solid #e3e5ee; background: white; border-radius: 14px; box-shadow: 0 2px 5px #2d285205; transition: transform .18s, box-shadow .18s; }
.projects article:hover { border-color: #c6bef0; }
.map-select { display: block; overflow: hidden; width: 100%; border-radius: inherit; text-align: left; }
.thumbnail { display: block; aspect-ratio: 1.75; padding: 10px; border-bottom: 1px solid #eeeef4; background: radial-gradient(#e7e8f2 .8px, transparent 1px) center / 13px 13px, #fefeff; }
.details { gap: 10px; padding: 16px 42px 16px 15px; }
.file-icon { width: 33px; height: 33px; flex: none; border-radius: 9px; }
.summary { flex: 1; min-width: 0; }
.summary strong, .summary small { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.summary strong { font-size: 14px; }
.summary small { font-size: 11px; margin-top: 5px; color: #797f93; font-variant-numeric: tabular-nums; }
.summary small span { margin: 0 6px; }
.map-more { position: absolute; right: 10px; bottom: 21px; height: 29px; width: 28px; color: #767d93; font-size: 19px; border-radius: 6px; }
.projects.list { grid-template-columns: 1fr; gap: 8px; }
.list .summary { display: flex; align-items: center; gap: 28px; margin-right: 24px; }
.list .summary small { flex: none; margin: 0 0 0 auto; }
.list .map-more { bottom: 18px; }
.empty { display: grid; justify-items: center; align-content: center; gap: 10px; min-height: 240px; margin-top: 20px; border: 1px dashed #d8d9ea; border-radius: 14px; background: #ffffffa6; color: #7e8599; text-align: center; }
.empty strong { color: #424960; font-size: 16px; }
.empty button { color: #7054d9; }
.empty svg { width: 44px; height: 44px; padding: 10px; border-radius: 13px; background: #efecff; color: #7e68d1; }
.storage { gap: 6px; margin-top: 24px; color: #777f95; font-size: 12px; }
.storage svg { width: 16px; }
.storage code { font: inherit; }
@media(max-width: 1180px) {
  .library { width: 92%; }
  .templates, .projects { gap: 12px; }
  .templates button { padding: 0 12px 0 15px; min-height: 104px; }
  .projects { grid-template-columns: repeat(3, minmax(0,1fr)); }
}
@media(max-width: 900px) {
  .templates, .projects { grid-template-columns: repeat(2, minmax(0,1fr)); }
  .templates svg { width: 100px; max-width: 40%; }
  .search input { width: 120px; }
}
@media(max-width: 680px) {
  .library { padding-top: 26px; }
  section + section { margin-top: 30px; }
  .library-toolbar { flex-wrap: wrap; }
  .filters { width: 100%; gap: 6px; }
  .search { flex: 1; min-width: 0; padding: 0 6px; gap: 2px; }
  .search input { width: 100%; }
  .templates button { min-height: 92px; padding: 0 10px; }
  .templates strong { font-size: 14px; }
  .templates small { font-size: 10px; }
  .templates, .projects { gap: 9px; margin-top: 14px; }
  .list .summary { display: block; margin: 0; }
  .list .summary small { margin-top: 5px; }
  .list .map-more { bottom: 21px; }
  .details { padding-left: 10px; gap: 6px; }
}
@media(max-width: 560px) {
  .projects { grid-template-columns: 1fr; }
  .thumbnail { height: 170px; width: 100%; }
}
@media(max-width: 380px) { .templates svg { width: 34%; } }
</style>
