export type ModelProvider = 'local' | 'ollama' | 'openai'
export type ModelDialog = 'settings' | 'local' | 'api'
export interface ServiceConfig { baseUrl: string, model: string, apiKey: string }
export interface ModelConfig {
  provider: ModelProvider
  localModel: string
  ollama: ServiceConfig
  openai: ServiceConfig
}

export function defaultModelConfig(): ModelConfig {
  return {
    provider: 'local',
    localModel: 'minicpm5-1b',
    ollama: { baseUrl: 'http://127.0.0.1:11434/v1', model: 'gemma4:e2b', apiKey: '' },
    openai: { baseUrl: 'https://api.openai.com/v1', model: 'gpt-4o-mini', apiKey: '' },
  }
}

export function cloneModelConfig(config: ModelConfig): ModelConfig {
  return { ...config, ollama: { ...config.ollama }, openai: { ...config.openai } }
}

/** An unfinished edit on the other tab must neither block this choice nor overwrite its settings. */
export function selectedModelConfig(current: ModelConfig, draft: ModelConfig, invoking: boolean): ModelConfig {
  const next = cloneModelConfig(current)
  next.provider = draft.provider
  if (draft.provider === 'local') {
    next.localModel = draft.localModel
    return next
  }
  const { model, baseUrl, apiKey } = draft[draft.provider]
  if (!model.trim() || model.length > 200 || baseUrl.length > 2048) throw new Error('请检查 API 地址和模型名称。')
  let url: URL
  try { url = new URL(baseUrl) } catch { throw new Error('请输入有效的 API 地址。') }
  const loopback = url.hostname === 'localhost' || url.hostname === '[::1]' || /^127(?:\.\d{1,3}){3}$/.test(url.hostname)
  if (url.username || url.password || url.search || url.hash || (url.protocol !== 'https:' && !(url.protocol === 'http:' && loopback))) {
    throw new Error('远程服务必须使用 HTTPS。地址中不能包含凭据或参数。')
  }
  if (apiKey.length > 4096 || /[\r\n]/.test(apiKey)) throw new Error('API Key 格式无效。')
  if (invoking && url.hostname === 'api.openai.com' && !apiKey.trim()) throw new Error('调用 OpenAI 前请填写 API Key。')
  next[draft.provider] = { baseUrl: baseUrl.trim(), model: model.trim(), apiKey: apiKey.trim() }
  return next
}

export function restoreModelConfig(value: any): ModelConfig {
  const config = defaultModelConfig()
  if (['local', 'ollama', 'openai'].includes(value?.provider)) config.provider = value.provider
  if (typeof value?.localModel === 'string' && value.localModel) config.localModel = value.localModel
  for (const provider of ['ollama', 'openai'] as const) {
    const saved = value?.[provider]
    if (typeof saved?.baseUrl === 'string' && typeof saved?.model === 'string') {
      config[provider].baseUrl = saved.baseUrl
      config[provider].model = saved.model
    }
  }
  return config
}

export function storedModelConfig(config: ModelConfig) {
  const ollama = { baseUrl: config.ollama.baseUrl, model: config.ollama.model }
  const openai = { baseUrl: config.openai.baseUrl, model: config.openai.model }
  const primary = config.provider === 'openai' ? openai : ollama
  return { ...primary, provider: config.provider, localModel: config.localModel, ollama, openai }
}

export function requestModelConfig(config: ModelConfig) {
  if (config.provider === 'local') return { provider: 'local', localModel: config.localModel }
  return { provider: config.provider, ...config[config.provider] }
}
