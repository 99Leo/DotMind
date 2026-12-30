<template>
  <div class="modal-backdrop" @click.self="$emit('close')">
    <form class="modal" :class="size" role="dialog" aria-modal="true" :aria-labelledby="headingId" @submit.prevent="$emit('save')">
      <div class="modal-heading">
        <div><h2 :id="headingId">{{ title }}</h2><p>{{ description }}</p></div>
        <button type="button" class="modal-close" aria-label="关闭" @click="$emit('close')">×</button>
      </div>
      <slot />
      <div class="modal-actions">
        <button type="button" @click="$emit('close')">取消</button>
        <button type="submit" class="primary" :disabled="disabled">{{ submitLabel || '保存设置' }}</button>
      </div>
    </form>
  </div>
</template>

<script setup lang="ts">
defineProps<{
  headingId: string
  title: string
  description: string
  size?: 'compact' | 'wide'
  submitLabel?: string
  disabled?: boolean
}>()
defineEmits<{ close: [], save: [] }>()
</script>

<style scoped>
.modal-backdrop { position: fixed; z-index: 10; inset: 0; display: grid; place-items: center; padding: 20px; background: #28253b70; }
.modal { width: min(100%, 510px); max-height: 90vh; padding: 24px; overflow-y: auto; border-radius: 14px; background: #fff; box-shadow: 0 20px 70px #18162638; }
.modal.compact { width: min(100%, 420px); }
.modal.wide { width: min(100%, 660px); max-height: min(90vh, 900px); }
.modal-heading, .modal-actions { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.modal-heading { margin-bottom: 22px; }
.modal-heading h2 { font-size: 18px; color: #343547; }
.modal-heading p { margin-top: 6px; color: #777989; font-size: 11px; line-height: 1.5; overflow-wrap: anywhere; }
.modal-close { align-self: flex-start; border: 0; background: none; color: #a4a4b0; font-size: 22px; line-height: 1; }
.modal-actions { justify-content: flex-end; margin-top: 20px; }
.modal-actions button { min-width: 70px; height: 36px; padding: 0 16px; border: 1px solid #e4e4eb; border-radius: 7px; background: white; color: #626477; }
.modal-actions .primary { border-color: #7461cd; background: #7461cd; color: white; }
.modal.wide .modal-actions { position: sticky; bottom: -24px; padding: 14px 24px; margin: 16px -24px -24px; background: white; border-top: 1px solid #efedf6; }
.modal-actions .primary:disabled { opacity: .56; cursor: not-allowed; }
.modal :deep(label[for]) { display: block; margin: 15px 0 7px; color: #555766; font-size: 11px; font-weight: 700; }
.modal :deep(input:not([type="checkbox"], [type="radio"])), .modal :deep(select) { width: 100%; height: 39px; padding: 0 11px; border: 1px solid #e2e2eb; border-radius: 7px; color: #4a4d5c; background: #fff; font-size: 12px; }
.modal :deep(.privacy-note) { margin-top: 16px; padding: 10px; border-radius: 8px; background: #f7f7fa; color: #9293a1; font-size: 10px; line-height: 1.6; }
.modal :deep([role="alert"]) { margin-top: 12px; padding: 10px; border-radius: 7px; background: #fff5f2; color: #b55e52; font-size: 11px; line-height: 1.5; }
@media (max-width: 600px) { .modal.wide { padding: 18px; } }
</style>
