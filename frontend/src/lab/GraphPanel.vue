<script setup lang="ts">
import { Network } from 'lucide-vue-next'
import { computed, reactive, ref, shallowRef, watch } from 'vue'
import { api } from '../api/client'
import RequestState from '../components/RequestState.vue'
import { useRequest } from '../composables/useRequest'
import ExplanationPanel from './ExplanationPanel.vue'
import { modelLabel } from './format'
import type { Explanation, RuntimeModel } from './types'

const models = useRequest(() => 'graph-models', signal => api<RuntimeModel[]>('/models', { signal }))
const online = computed(() => models.data.value?.filter(model => model.is_online_enabled) ?? [])
const query = new URLSearchParams(location.search)
const input = reactive({ field: 'user_idx' as 'user_idx' | 'user_id', number: 0 as number | '', model: '' })
const validation = ref('')
const target = shallowRef<{ model_key: string; user_idx?: number; user_id?: number } | null>(null)
const result = useRequest(() => target.value, signal => target.value
  ? api<Explanation>('/evaluation/explanation', { signal, params: { ...target.value, history_limit: 30, top_k: 5 } })
  : Promise.resolve(null))
const label = computed(() => {
  const model = online.value.find(row => row.model_key === result.data.value?.model_key)
  return model ? modelLabel(model) : result.data.value?.model_key || ''
})
function load() {
  const value = input.number
  if (typeof value !== 'number' || !Number.isInteger(value) || value < (input.field === 'user_idx' ? 0 : 1) || value > 2_147_483_647) {
    validation.value = input.field === 'user_idx' ? '请输入有效的模型用户索引。' : '请输入有效的 MovieLens 用户 ID。'
    return
  }
  validation.value = ''
  if (input.model) target.value = { model_key: input.model, [input.field]: value }
}
watch(online, rows => {
  if (!rows.length || input.model) return
  const primary = rows.find(model => model.model_key === query.get('model_key'))
    ?? rows.find(model => model.is_default) ?? rows[0]
  input.model = primary.model_key
  const value = query.get('user_idx')
  if (value !== null && /^\d+$/.test(value) && Number(value) <= 2_147_483_647) input.number = Number(value)
  load()
})
</script>

<template>
  <section class="lab-section" aria-labelledby="graph-workspace-title">
    <div class="lab-section-head">
      <div><h2 id="graph-workspace-title">图剪枝与嵌入</h2><p>查看指定模型的 FP16 导出图权重，以及用户和推荐电影的初始嵌入。</p></div>
    </div>
    <RequestState v-if="!online.length" :loading="models.loading.value" :error="models.error.value" empty="暂无在线模型。" @retry="models.retry" />
    <template v-else>
      <form class="lab-card lab-graph-form" @submit.prevent="load">
        <fieldset class="lab-settings" :disabled="result.loading.value && Boolean(target)">
          <label>用户字段<select v-model="input.field"><option value="user_idx">模型用户索引</option><option value="user_id">MovieLens 用户 ID</option></select></label>
          <label>{{ input.field === 'user_idx' ? '模型索引' : '用户 ID' }}<input v-model.number="input.number" type="number" :min="input.field === 'user_idx' ? 0 : 1" max="2147483647" step="1" required /></label>
          <label>查看模型<select v-model="input.model"><option v-for="row in online" :key="row.model_key" :value="row.model_key">{{ modelLabel(row) }}</option></select></label>
        </fieldset>
        <button class="button-primary" type="submit" :disabled="result.loading.value && Boolean(target)"><Network :size="17" aria-hidden="true" /> 查看图与嵌入</button>
      </form>
      <p v-if="validation" class="lab-error" role="alert">{{ validation }}</p>
      <ExplanationPanel v-if="result.data.value" :explanation="result.data.value" :model-name="label" />
      <RequestState v-else :loading="result.loading.value" :error="result.error.value" empty="选择用户和模型后查看解释。" @retry="result.retry" />
    </template>
  </section>
</template>
