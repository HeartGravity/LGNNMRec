import { computed, ref, shallowRef } from 'vue'
import { api, errorMessage } from './client'
import type { ModelSummary } from './types'

const storageKey = 'lightgnn-recommendation-model'
function savedModel() {
  try {
    return sessionStorage.getItem(storageKey) || ''
  } catch {
    return ''
  }
}

const catalog = shallowRef<ModelSummary[] | null>(null)
const requestedKey = ref(savedModel())
export const modelsLoading = ref(false)
export const modelsError = ref('')
export const onlineModels = computed(() => catalog.value?.filter(model => model.is_online_enabled) ?? [])
export const modelChoice = computed(() =>
  onlineModels.value.some(model => model.model_key === requestedKey.value) ? requestedKey.value : '',
)
export const activeModel = computed(() =>
  onlineModels.value.find(model => modelChoice.value ? model.model_key === modelChoice.value : model.is_default),
)
export const modelChoiceReady = computed(() => !requestedKey.value || catalog.value !== null || Boolean(modelsError.value))

export function selectModel(key: string) {
  if (key && !onlineModels.value.some(model => model.model_key === key)) return
  requestedKey.value = key
  try {
    if (key) sessionStorage.setItem(storageKey, key)
    else sessionStorage.removeItem(storageKey)
  } catch {
    // The selection still works in this page when browser storage is unavailable.
  }
}

export async function loadModels() {
  if (modelsLoading.value || catalog.value !== null) return
  modelsLoading.value = true
  modelsError.value = ''
  try {
    catalog.value = await api<ModelSummary[]>('/models')
    if (requestedKey.value && !modelChoice.value) selectModel('')
  } catch (cause) {
    modelsError.value = errorMessage(cause, '推理引擎列表暂时无法加载。')
  } finally {
    modelsLoading.value = false
  }
}

export function engineLabel(model: ModelSummary) {
  if (model.display_name !== model.model_key) return model.display_name
  if (model.stage === 'teacher') return 'Teacher'
  if (model.prn_step == null) return model.display_name
  const line = model.version_line === 'v1_no_ureg' ? ' v1' : ''
  return `LightGNN${line} PRN-${String(model.prn_step).padStart(2, '0')}`
}
