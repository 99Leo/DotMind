<template>
  <svg :viewBox="viewBox" width="100%" height="100%" aria-hidden="true" text-anchor="middle" :style="{ background: theme.paper }">
    <path v-for="link in map.links" :key="link.id" :d="link.path" :fill="link.ribbon ? 'currentColor' : 'none'"
      :color="project.layout === 'tree' && link.depth === 1 ? '#a1abc2' : branchColor(theme, link.branch)"
      stroke="currentColor" :stroke-width="link.ribbon ? 1 : 3" stroke-linecap="round" opacity=".85" />
    <g v-for="item in map.nodes" :key="item.node.id" :transform="`translate(${item.x} ${item.y})`" :color="branchColor(theme, item.branch)">
      <rect v-if="!item.depth" :width="item.width" :height="item.height" rx="18" :fill="theme.root" />
      <rect v-else-if="!item.underlined" :width="item.width" :height="item.height" rx="13"
        fill="currentColor" :fill-opacity="item.depth === 1 ? .2 : .03" stroke="currentColor" :stroke-width="item.depth === 1 ? 0 : 2" stroke-opacity=".6" />
      <text :x="item.width / 2" :y="item.height / 2" dy=".35em" :fill="item.depth ? '#2b3348' : 'white'"
        :font-size="item.depth === 0 ? 23 : item.depth === 1 ? 19 : 16" font-weight="600">{{ item.node.content }}</text>
    </g>
  </svg>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { layoutMap } from '../utils/mapLayout'
import { branchColor, themes, type MindMap, type MindNode } from '../utils/mindmap'

const props = defineProps<{ project: MindMap }>()
const theme = computed(() => themes[props.project.theme || 'iris'])

// Limit the input before layout so even a large project stays legible on a card.
function sample(node: MindNode, depth = 0): MindNode {
  const tree = props.project.layout === 'tree'
  const count = depth === 0 ? (tree ? 4 : 6) : depth === 1 ? (tree ? (props.project.template === 'plan' ? 3 : 1) : 2) : 0
  const limit = depth === 0 ? 7 : depth === 1 ? 5 : 4
  const text = [...node.content.replace(/\s+/g, ' ')]
  const content = text.length > limit ? text.slice(0, limit - 1).join('') + '…' : text.join('')
  const children = node.collapsed ? [] : node.children.slice(0, count).map(child => sample(child, depth + 1))
  return { id: node.id, role: node.role, content, children }
}

const map = computed(() => layoutMap(sample(props.project.root), props.project.layout, {
  underline: theme.value.line, columns: props.project.template === 'plan', reading: props.project.template === 'notes',
}))
const viewBox = computed(() => {
  const { width, height } = map.value
  const frame = Math.max(width, 440)
  return `${(width - frame) / 2} 0 ${frame} ${height}`
})
</script>
