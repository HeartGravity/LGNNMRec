<script setup lang="ts">
import { ElButton } from 'element-plus'
import { Check, CircleAlert, Clock3, Fingerprint, Layers3, ListOrdered, Network, Play } from 'lucide-vue-next'
import { computed, watch } from 'vue'
import { api } from '../api/client'
import RequestState from '../components/RequestState.vue'
import { useRequest } from '../composables/useRequest'
import ExplanationPanel from './ExplanationPanel.vue'
import RankingPanel from './RankingPanel.vue'
import { modelLabel, numberWithUnit } from './format'
import type { RuntimeModel } from './types'
import { useInference } from './useInference'

const { data: models, loading, error: loadError, retry } = useRequest(() => 'online-models', (signal) => (
  api<RuntimeModel[]>('/models', { signal })
))
const { input, running, error, explainError, steps, result, explanation, analyze } = useInference()
const online = computed(() => models.value?.filter((model) => model.is_online_enabled) || [])
const explanationModel = computed(() => {
  const key = explanation.value?.model_key || ''
  const model = online.value.find((item) => item.model_key === key)
  return model ? modelLabel(model) : key
})
watch(online, (items) => {
  if (!items.length || input.modelKey) return
  const primary = items.find((model) => model.is_default) || items[0]
  input.modelKey = primary.model_key
  input.comparisonKey = items.find((model) => model.stage === 'teacher' && model !== primary)?.model_key
    || items.find((model) => model !== primary)?.model_key || ''
})
watch(() => input.modelKey, (key) => {
  if (input.comparisonKey === key) input.comparisonKey = ''
})
const icons = [Fingerprint, Layers3, ListOrdered, Network]
</script>

<template>
  <section class="lab-section" aria-labelledby="inference-title">
    <div class="lab-section-head">
      <div><h2 id="inference-title">在线推理分析</h2><p>以 MovieLens 用户为输入，查看训练历史、打分、推荐和图解释。</p></div>
    </div>
    <RequestState v-if="!online.length" :loading="loading" :error="loadError" empty="暂无可用于在线分析的模型。" @retry="retry" />
    <template v-else>
      <form class="lab-card lab-inference-form" aria-label="配置在线推理" @submit.prevent="analyze">
        <fieldset class="lab-settings" :disabled="running">
          <label for="inference-user-field">用户输入方式
            <select id="inference-user-field" v-model="input.userField">
              <option value="user_idx">模型用户索引</option><option value="user_id">MovieLens 用户 ID</option>
            </select>
          </label>
          <label for="inference-user-number">{{ input.userField === 'user_idx' ? '模型索引' : '用户 ID' }}
            <input id="inference-user-number" v-model.number="input.userNumber" type="number" :min="input.userField === 'user_idx' ? 0 : 1"
              max="2147483647" step="1" required />
          </label>
          <label for="inference-primary">分析模型
            <select id="inference-primary" v-model="input.modelKey">
              <option v-for="item in online" :key="item.model_key" :value="item.model_key">{{ modelLabel(item) }}</option>
            </select>
          </label>
          <label for="inference-secondary">对照模型
            <select id="inference-secondary" v-model="input.comparisonKey">
              <option value="">单模型</option>
              <option v-for="item in online.filter((model) => model.model_key !== input.modelKey)" :key="item.model_key" :value="item.model_key">{{ modelLabel(item) }}</option>
            </select>
          </label>
          <label for="inference-split">命中依据
            <select id="inference-split" v-model="input.split">
              <option value="valid">valMat · 留出</option><option value="test">tstMat · 选模</option>
            </select>
          </label>
          <label for="inference-top-k">列表长度
            <select id="inference-top-k" v-model.number="input.topK"><option :value="20">Top-20</option><option :value="40">Top-40</option></select>
          </label>
        </fieldset>
        <ElButton type="primary" native-type="submit" :loading="running" :disabled="!input.modelKey">
          <Play v-if="!running" :size="15" fill="currentColor" />{{ running ? '分析中' : '运行分析' }}
        </ElButton>
      </form>
      <p v-if="error" class="lab-error lab-analysis-error" role="alert">{{ error }}</p>

      <article class="lab-card lab-pipeline" aria-labelledby="pipeline-title">
        <div class="lab-card__header">
          <div>
            <h3 id="pipeline-title">推理流程</h3>
            <p>模型预热时执行图传播，在线打分可复用传播结果。下方计时为页面各步骤的请求耗时。</p>
          </div>
        </div>
        <ol class="lab-steps" aria-live="polite" :aria-busy="running">
          <li v-for="(step, index) in steps" :key="step.key" :class="`lab-step--${step.state}`">
            <span class="lab-step-icon"><component :is="icons[index]" :size="20" :stroke-width="1.8" /></span>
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
      <p v-if="explainError" class="lab-error" role="alert">{{ explainError }}</p>
      <ExplanationPanel v-if="explanation" :explanation="explanation" :model-name="explanationModel" />
    </template>
  </section>
</template>
