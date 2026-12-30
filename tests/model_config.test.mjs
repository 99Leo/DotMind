import test from 'node:test'
import assert from 'node:assert/strict'
import { cloneModelConfig, defaultModelConfig, requestModelConfig, restoreModelConfig, selectedModelConfig, storedModelConfig } from '../frontend/utils/modelConfig.ts'

test('empty model configuration uses local defaults without credentials', () => {
  assert.deepEqual(restoreModelConfig({}), defaultModelConfig())
})

test('provider settings survive switching without storing API keys', () => {
  const config = defaultModelConfig()
  config.provider = 'openai'
  config.openai.apiKey = 'secret-api-key'
  config.ollama.model = 'another-local-model'
  const saved = storedModelConfig(config)
  assert.equal(JSON.stringify(saved).includes('secret-api-key'), false)
  const restored = restoreModelConfig(saved)
  assert.equal(restored.provider, 'openai')
  assert.equal(restored.openai.apiKey, '')
  assert.equal(restored.ollama.model, 'another-local-model')
  assert.equal(requestModelConfig(config).apiKey, 'secret-api-key')
  config.provider = 'local'
  assert.deepEqual(requestModelConfig(config), { provider: 'local', localModel: 'minicpm5-1b' })
  const cloned = cloneModelConfig(config)
  cloned.openai.model = 'changed'
  assert.notEqual(config.openai.model, 'changed')
})

test('only the chosen provider is validated, changed and sent on this call', () => {
  const original = defaultModelConfig()
  const edit = cloneModelConfig(original)
  edit.openai.baseUrl = 'unfinished'
  edit.openai.apiKey = 'discarded'
  edit.localModel = 'lfm2.5-350m'
  const local = selectedModelConfig(original, edit, true)
  assert.deepEqual(local.openai, original.openai)
  assert.deepEqual(requestModelConfig(local), { provider: 'local', localModel: 'lfm2.5-350m' })
  edit.provider = 'openai'
  edit.openai = { baseUrl: 'https://api.example.org/v1', model: ' service ', apiKey: ' token ' }
  const api = selectedModelConfig(original, edit, true)
  assert.equal(api.localModel, original.localModel)
  assert.deepEqual(requestModelConfig(api), { provider: 'openai', baseUrl: 'https://api.example.org/v1', model: 'service', apiKey: 'token' })
  assert.equal(JSON.stringify(storedModelConfig(api)).includes('token'), false)
})

test('an official OpenAI request needs a key while a local API can omit it', () => {
  const edit = defaultModelConfig()
  edit.provider = 'openai'
  assert.throws(() => selectedModelConfig(edit, edit, true), /API Key/)
  assert.doesNotThrow(() => selectedModelConfig(edit, edit, false))
  edit.openai.baseUrl = 'http://127.0.0.1:4567/v1'
  assert.doesNotThrow(() => selectedModelConfig(edit, edit, true))
  for (const url of ['http://example.org/v1', 'https://user:pass@example.org', 'https://example.org?key=test']) {
    edit.openai.baseUrl = url
    assert.throws(() => selectedModelConfig(edit, edit, true), /HTTPS/)
  }
})
