<template>
  <textarea ref="field" v-model="value" class="topic-input" aria-label="主题内容" maxlength="160" rows="1"
    @keydown="keyDown" @blur="finish('blur')" @pointerdown.stop @click.stop @dblclick.stop @contextmenu.stop />
</template>

<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'

const props = defineProps<{ text: string, selectAll: boolean }>()
const emit = defineEmits<{
  finish: [value: string, action: 'confirm' | 'cancel' | 'child' | 'blur']
  resize: [height: number]
}>()
const value = ref(props.text)
const field = ref<HTMLTextAreaElement>()
let finished = false

function finish(action: 'confirm' | 'cancel' | 'child' | 'blur') {
  if (finished) return
  finished = true
  emit('finish', (field.value?.value ?? value.value).trim(), action)
}

// A desktop window can be inactive at close, in which case blur may never fire.
defineExpose({ commit: () => finish('blur') })

function keyDown(event: KeyboardEvent) {
  if (event.isComposing || event.keyCode === 229) return
  if (event.key === 'Escape' || event.key === 'Tab' || (event.key === 'Enter' && !event.shiftKey)) {
    event.preventDefault()
    event.stopPropagation()
    finish(event.key === 'Escape' ? 'cancel' : event.key === 'Tab' ? 'child' : 'confirm')
  }
}

function resize() {
  const el = field.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = el.scrollHeight + 4 + 'px'
  emit('resize', el.offsetHeight)
}
onMounted(() => {
  resize()
  field.value?.focus({ preventScroll: true })
  if (props.selectAll) field.value?.select()
  else field.value?.setSelectionRange(value.value.length, value.value.length)
})
watch(value, resize, { flush: 'post' })
</script>

<style scoped>
.topic-input { display: block; position: relative; z-index: 4; min-width: 175px; width: 100%; max-height: 192px; resize: none; border-radius: 9px; background: white; color: #26263b; border: 2px solid #7758de; box-shadow: 0 3px 18px #3c278221; outline: 3px solid #7554dd20; padding: 9px 12px; overflow-wrap: anywhere; line-height: 1.45; text-align: inherit; user-select: text; }
</style>
