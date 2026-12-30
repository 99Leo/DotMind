<template>
  <svg :viewBox="viewBox" width="100%" height="100%" aria-hidden="true" text-anchor="middle">
    <path v-for="link in map.links" :key="link.id" :d="link.path" fill="none"
      :stroke="theme.colors[link.branch]" :stroke-width="link.depth === 1 ? 5 : 3" stroke-opacity=".8" />
    <g v-for="item in map.nodes" :key="item.node.id" :transform="`translate(${item.x} ${item.y})`" :color="theme.colors[item.branch]">
      <rect :width="item.width" :height="item.height" rx="12" :fill="item.depth ? 'white' : theme.root" />
      <rect v-if="item.depth" :width="item.width" :height="item.height" rx="12"
        fill="currentColor" :fill-opacity="item.depth === 1 ? .16 : .04" stroke="currentColor" stroke-width="2" stroke-opacity=".6" />
      <text :x="item.width / 2" :y="item.height / 2" dy=".35em" :fill="item.depth ? '#343951' : 'white'"
        :font-size="item.depth === 0 ? 21 : item.depth === 1 ? 18 : 16" font-weight="600">{{ item.node.content }}</text>
    </g>
  </svg>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { layoutMap } from '../utils/mapLayout'
import { themes, type MindMap, type MindNode } from '../utils/mindmap'

const props = defineProps<{ project: MindMap }>()
const theme = computed(() => themes[props.project.theme || 'iris'])

// Limit the input before layout so even a large project stays legible on a card.
function sample(node: MindNode, depth = 0): MindNode {
  const tree = props.project.layout === 'tree'
  const count = depth === 0 ? (tree ? 4 : 6) : depth === 1 ? (tree ? 1 : 2) : 0
  const limit = depth === 0 ? 7 : depth === 1 ? 5 : 4
  const text = [...node.content.replace(/\s+/g, ' ')]
  const content = text.length > limit ? text.slice(0, limit - 1).join('') + '…' : text.join('')
  const children = node.collapsed ? [] : node.children.slice(0, count).map(child => sample(child, depth + 1))
  return { id: node.id, content, children }
}

const map = computed(() => layoutMap(sample(props.project.root), props.project.layout))
const viewBox = computed(() => {
  const { width, height } = map.value
  const frame = Math.max(width, 440)
  return `${(width - frame) / 2} 0 ${frame} ${height}`
})
</script>
