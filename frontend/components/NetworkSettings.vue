<template>
  <WorkspaceDialog heading-id="network-settings-heading" title="网络设置" description="为本地模型和运行环境的下载配置代理。"
    @close="$emit('close')" @save="save">
    <label class="proxy-toggle"><input v-model="draft.enabled" type="checkbox">启用下载代理</label>
    <div v-if="draft.enabled" class="proxy-fields">
      <label for="http-proxy">HTTP 网址代理</label>
      <input id="http-proxy" v-model.trim="draft.httpProxy" type="text" maxlength="512" placeholder="例如 7890 或 127.0.0.1:7890" autocomplete="off" spellcheck="false">
      <label for="https-proxy">HTTPS 网址代理</label>
      <input id="https-proxy" v-model.trim="draft.httpsProxy" type="text" maxlength="512" placeholder="留空则与 HTTP 代理相同" autocomplete="off" spellcheck="false">
      <p>只填一项时，HTTP 和 HTTPS 下载共用该代理。可填写端口、地址:端口，或以 http://、https:// 开头的完整地址。</p>
      <p>通常 HTTPS 下载也使用 http:// 开头的本地 HTTP 代理地址。不支持 SOCKS 代理端口。</p>
    </div>
    <p v-else class="note">未启用时，下载沿用应用启动时的网络环境设置。</p>
    <p class="note">设置保存在项目库中，不支持填写代理账号或密码。代理仅用于之后的本地模型部署，联网搜索和模型 API 不受影响。</p>
    <div v-if="error" role="alert">{{ error }}</div>
  </WorkspaceDialog>
</template>

<script setup lang="ts">
import { reactive, ref } from 'vue'
import WorkspaceDialog from './WorkspaceDialog.vue'
import { validateDownloadProxy, type DownloadProxyConfig } from '../utils/downloadProxy'

const props = defineProps<{ config: DownloadProxyConfig }>()
const emit = defineEmits<{ close: [], save: [config: DownloadProxyConfig] }>()
const draft = reactive({ ...props.config })
const error = ref('')
function save() {
  try {
    emit('save', validateDownloadProxy(draft.enabled ? draft : { ...props.config, enabled: false }))
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '代理设置无效，请检查后重试。'
  }
}
</script>

<style scoped>
.proxy-fields p, .note { margin: 6px 0 0; color: #9293a1; font-size: 11px; line-height: 1.6; }
.proxy-toggle { display: flex; align-items: center; gap: 8px; color: #555766; font-weight: 600; font-size: 12px; }
.proxy-toggle input { margin: 0; accent-color: #7461cd; }
.proxy-fields p { margin-top: 9px; }
.note { margin-top: 15px; padding: 10px; border-radius: 8px; background: #f7f7fa; }
</style>
