<script setup lang="ts">
import { Check, CircleAlert, Clock3, Fingerprint, ListOrdered, Play } from 'lucide-vue-next'
import { computed, watch } from 'vue'
import { api } from '../api/client'
import RequestState from '../components/RequestState.vue'
import { useRequest } from '../composables/useRequest'
import RankingPanel from './RankingPanel.vue'
import { modelLabel, numberWithUnit } from './format'
import type { RuntimeModel } from './types'
import { useInference } from './useInference'

const query = new URLSearchParams(location.search)
const { data: models, loading, error: loadError, retry } = useRequest(() => 'online-models', signal =>
  api<RuntimeModel[]>('/models', { signal }))
const { input, running, error, steps, result, analyze } = useInference()
const online = computed(() => models.value?.filter(model => model.is_online_enabled) ?? [])
const comparisonOptions = computed(() => online.value.filter(model => model.model_key !== input.modelKey))
watch(online, (items) => {
  if (!items.length || input.modelKey) return
  const primary = items.find(model => model.model_key === query.get('model_key'))
    ?? items.find(model => model.is_default) ?? items[0]
  input.modelKey = primary.model_key
  const comparator = items.find(model => model.stage === 'teacher' && model !== primary)
    ?? items.find(model => model.is_default && model !== primary) ?? items.find(model => model !== primary)
  input.comparisonKeys = comparator ? [comparator.model_key] : []
  const value = query.get('user_idx')
  if (value !== null && /^\d+$/.test(value) && Number(value) <= 2_147_483_647) input.userNumber = Number(value)
})
watch(() => input.modelKey, key => { input.comparisonKeys = input.comparisonKeys.filter(item => item !== key) })
function toggle(key: string) {
  if (input.comparisonKeys.includes(key)) input.comparisonKeys = input.comparisonKeys.filter(item => item !== key)
  else if (input.comparisonKeys.length < 3) input.comparisonKeys = [...input.comparisonKeys, key]
}
const icons = [Fingerprint, ListOrdered]
</script>

<template>
  <section class="lab-section" aria-labelledby="inference-title">
    <div class="lab-section-head">
      <div><h2 id="inference-title">多模型在线 A/B</h2><p>同一 MovieLens 用户和测试口径，对照 Top-K、推理耗时及推荐重合度。</p></div>
    </div>
    <RequestState v-if="!online.length" :loading="loading" :error="loadError" empty="暂无可用于在线对照的模型。" @retry="retry" />
    <template v-else>
      <form class="lab-card lab-ab-form" aria-label="配置在线 A/B" @submit.prevent="analyze">
        <fieldset class="lab-settings" :disabled="running">
          <label for="inference-user-field">用户字段
            <select id="inference-user-field" v-model="input.userField"><option value="user_idx">模型用户索引</option><option value="user_id">MovieLens 用户 ID</option></select>
          </label>
          <label for="inference-user-number">{{ input.userField === 'user_idx' ? '模型索引' : '用户 ID' }}
            <input id="inference-user-number" v-model.number="input.userNumber" type="number"
              :min="input.userField === 'user_idx' ? 0 : 1" max="2147483647" step="1" required />
          </label>
          <label for="inference-primary">主模型
            <select id="inference-primary" v-model="input.modelKey"><option v-for="model in online" :key="model.model_key" :value="model.model_key">{{ modelLabel(model) }}</option></select>
          </label>
          <label for="inference-split">命中依据
            <select id="inference-split" v-model="input.split"><option value="valid">valMat · 留出</option><option value="test">tstMat · 选模</option></select>
          </label>
          <label for="inference-top-k">列表长度
            <select id="inference-top-k" v-model.number="input.topK"><option :value="20">Top-20</option><option :value="40">Top-40</option></select>
          </label>
        </fieldset>
        <fieldset class="lab-ab-models" :disabled="running">
          <legend>对照模型 <span>已选 {{ input.comparisonKeys.length + 1 }} / 4</span></legend>
          <div class="lab-pills">
            <button v-for="model in comparisonOptions" :key="model.model_key" type="button"
              :aria-pressed="input.comparisonKeys.includes(model.model_key)"
              :disabled="!input.comparisonKeys.includes(model.model_key) && input.comparisonKeys.length >= 3"
              @click="toggle(model.model_key)">{{ modelLabel(model) }}</button>
          </div>
        </fieldset>
        <button class="button-primary" type="submit" :disabled="running || !input.modelKey">
          <Play :size="15" aria-hidden="true" /> {{ running ? '正在分析…' : '运行对照' }}
        </button>
      </form>
      <p v-if="error" class="lab-error" role="alert">{{ error }}</p>
      <article v-if="running || result || error" class="lab-card lab-pipeline" aria-labelledby="pipeline-title">
        <div class="lab-card__header"><div><h3 id="pipeline-title">请求进度</h3><p>下方为页面请求耗时，模型排名耗时见对照结果。</p></div></div>
        <ol class="lab-steps lab-steps--comparison" aria-live="polite" :aria-busy="running">
          <li v-for="(step, index) in steps" :key="step.title" :class="`lab-step--${step.state}`">
            <span class="lab-step-icon"><component :is="icons[index]" :size="19" aria-hidden="true" /></span>
            <span class="lab-step-title">{{ step.title }}</span>
            <span v-if="step.state === 'complete'" class="lab-step-state"><Check :size="14" /> {{ numberWithUnit(step.elapsed, 'ms') }}</span>
            <span v-else-if="step.state === 'error'" class="lab-step-state"><CircleAlert :size="14" /> 失败</span>
            <span v-else-if="step.state === 'running'" class="lab-step-state"><span class="loading-indicator" aria-hidden="true"></span> 进行中</span>
            <span v-else class="lab-step-state"><Clock3 :size="14" /> 待运行</span>
            <small v-if="step.detail">{{ step.detail }}</small>
          </li>
        </ol>
      </article>
      <RankingPanel v-if="result" :result="result" :models="online" />
    </template>
  </section>
</template>
