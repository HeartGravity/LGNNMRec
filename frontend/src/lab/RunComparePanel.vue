<script setup lang="ts">
import { ArrowRight, GitCompareArrows, Play } from 'lucide-vue-next'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { api, errorMessage } from '../api/client'
import { accountContext, session, sessionApi } from '../api/session'
import RequestState from '../components/RequestState.vue'
import { useRequest } from '../composables/useRequest'
import RunGraph from './charts/RunGraph.vue'
import { modelLabel, percent } from './format'
import RunContextCard from './RunContextCard.vue'
import RunEvidence from './RunEvidence.vue'
import RunLayerDetails from './RunLayerDetails.vue'
import RunTimingChart from './RunTimingChart.vue'
import { duration, formatRunTime, modelStates, runModelLabel, strategyLabels, type RunAnalysis, type RunDetail } from './runTypes'
import type { RuntimeModel } from './types'

const props = defineProps<{ record: RunDetail | null; runId: string; loading: boolean; error: string }>()
const emit = defineEmits<{ retry: [] }>()
const model = ref('')
const replay = ref<RunAnalysis | null>(null)
const film = ref<number | null>(null)
const running = ref(false)
const failure = ref('')
let pending: AbortController | undefined
const modelList = useRequest(() => Boolean(props.record?.context.comparable), signal => props.record?.context.comparable
  ? api<RuntimeModel[]>('/models', { signal }) : Promise.resolve(null))
const available = computed(() => modelList.data.value?.filter(item => item.is_online_enabled && item.model_key !== props.record?.model?.key) ?? [])

watch([() => props.runId, accountContext], () => {
  pending?.abort()
  replay.value = null
  model.value = ''
  film.value = null
  failure.value = ''
  running.value = false
})
watch(available, list => {
  if (list.some(item => item.model_key === model.value)) return
  const preferred = new URLSearchParams(location.search).get('model_key')
  model.value = list.find(item => item.model_key === preferred)?.model_key ?? list[0]?.model_key ?? ''
}, { immediate: true })
onBeforeUnmount(() => pending?.abort())

async function compare() {
  if (running.value || !props.record || !model.value) return
  const controller = new AbortController()
  pending = controller
  running.value = true
  failure.value = ''
  try {
    const result = await sessionApi<RunAnalysis>(`/me/recommendation-runs/${props.runId}/compare`, {
      method: 'POST', body: { model_key: model.value }, signal: controller.signal,
    })
    if (controller.signal.aborted) return
    const original = new Set(props.record.result.items.map(item => item.movie.movie_id))
    film.value = result.result.items.find(item => original.has(item.movie.movie_id))?.movie.movie_id
      ?? props.record.result.items[0]?.movie.movie_id ?? result.result.items[0]?.movie.movie_id ?? null
    replay.value = result
  } catch (error) {
    if (!controller.signal.aborted) failure.value = errorMessage(error)
  } finally {
    if (pending === controller) {
      pending = undefined
      running.value = false
    }
  }
}

const results = computed(() => {
  const left = props.record?.result.items ?? []
  const right = replay.value?.result.items ?? []
  const rightRanks = new Map(right.map(item => [item.movie.movie_id, item.rank]))
  const leftIds = new Set(left.map(item => item.movie.movie_id))
  return [
    ...left.map(item => ({ movie: item.movie, before: item.rank, after: rightRanks.get(item.movie.movie_id) ?? null })),
    ...right.filter(item => !leftIds.has(item.movie.movie_id)).map(item => ({ movie: item.movie, before: null, after: item.rank })),
  ]
})
const common = computed(() => results.value.filter(item => item.before != null && item.after != null).length)
const newCount = computed(() => results.value.filter(item => item.before == null).length)
const exitCount = computed(() => results.value.filter(item => item.after == null).length)
const metrics = [
  { label: '推荐执行', value: (run: RunAnalysis) => duration(run.timings.execution_ms) },
  { label: '模型状态', value: (run: RunAnalysis) => run.model_state ? modelStates[run.model_state] : '未使用模型' },
  { label: '传播层数', value: (run: RunAnalysis) => run.model?.layers ?? '不适用' },
  { label: '模型推理', value: (run: RunAnalysis) => duration(run.timings.inference_ms) },
  { label: '全图传播', value: (run: RunAnalysis) => duration(run.timings.propagation_ms) },
  { label: '候选数', value: (run: RunAnalysis) => run.result.candidate_count },
  { label: '偏好重排', value: (run: RunAnalysis) => duration(run.timings.rerank_ms) },
  { label: 'tstMat 命中@20', value: (run: RunAnalysis) => run.result.test_evaluation?.relevant_count ? run.result.test_evaluation.hits : '暂无对照' },
]

function rankChange(before: number | null, after: number | null) {
  if (before == null) return '新进入'
  if (after == null) return '移出'
  if (before === after) return '持平'
  return before > after ? `↑ ${before - after}` : `↓ ${after - before}`
}
</script>

<template>
  <section class="lab-section lab-runs" aria-labelledby="run-compare-title">
    <div class="lab-section-head lab-run-heading">
      <div><h2 id="run-compare-title">在线对比</h2><p>以一条真实推荐为原始记录，固定当次交互和偏好，再用另一模型生成片单。</p></div>
      <a class="button-subtle" href="#records">查看推理记录 <ArrowRight :size="15" aria-hidden="true" /></a>
    </div>
    <RequestState v-if="session.restoring || (loading && Boolean(runId))" loading />
    <RequestState v-else-if="!accountContext" empty="请从电影门户的当前会话进入，以查看该账号的推理记录。" />
    <RequestState v-else-if="!record" :error="error" empty="在「推理记录」中打开一条运行，并加入在线对比。" @retry="emit('retry')" />
    <template v-else>
      <article class="lab-card lab-run-identity lab-run-compare-form">
        <div><span class="lab-run-kicker"><GitCompareArrows :size="14" aria-hidden="true" /> 原始记录</span><h3>{{ runModelLabel(record) }}</h3><p>{{ formatRunTime(record.created_at) }} · {{ record.run_id.slice(0, 8) }} · {{ strategyLabels[record.result.strategy] }}</p></div>
        <form v-if="record.context.comparable" class="lab-settings" @submit.prevent="compare">
          <label>对比模型
            <select v-model="model" :disabled="running || !available.length">
              <option v-if="!available.length" value="">{{ modelList.loading.value ? '正在加载模型…' : '暂无其他在线模型' }}</option>
              <option v-for="item in available" :key="item.model_key" :value="item.model_key">{{ modelLabel(item) }}</option>
            </select>
          </label>
          <button class="button-primary" type="submit" :disabled="running || !model"><Play :size="15" aria-hidden="true" /> {{ running ? '正在重跑…' : '运行对比' }}</button>
        </form>
        <p v-else>这条记录没有可用于模型推理的用户索引或种子影片。</p>
      </article>
      <p v-if="modelList.error.value" class="lab-error" role="alert">在线模型加载失败。 <button type="button" class="text-button" @click="modelList.retry">重试</button></p>
      <p v-if="failure" class="lab-error" role="alert">{{ failure }}</p>
      <div v-if="!replay" class="lab-run-pending"><RunContextCard :context="record.context" /><RequestState v-if="running" loading /></div>
      <div v-else class="lab-run-main" :aria-busy="running">
        <div class="lab-run-kpis lab-run-kpis--compare">
          <div><span>Top-20 共同影片</span><strong>{{ common }} 部</strong></div>
          <div><span>片单 Jaccard</span><strong>{{ results.length ? percent(common / results.length, 1) : '无结果' }}</strong></div>
          <div><span>对比模型新增 / 移出</span><strong>{{ newCount }} / {{ exitCount }} 部</strong></div>
        </div>
        <div class="lab-run-dual">
          <article class="lab-card">
            <h3>实测指标对照</h3>
            <div class="lab-table-scroll" role="region" aria-label="原始和对比模型的指标表" tabindex="0">
              <table class="lab-table lab-run-metrics-table">
                <thead><tr><th scope="col">指标</th><th scope="col">{{ runModelLabel(record) }}</th><th scope="col">{{ runModelLabel(replay) }}</th></tr></thead>
                <tbody><tr v-for="metric in metrics" :key="metric.label"><th scope="row">{{ metric.label }}</th><td>{{ metric.value(record) }}</td><td>{{ metric.value(replay) }}</td></tr></tbody>
              </table>
            </div>
          </article>
          <article class="lab-card"><h3>阶段耗时</h3><p>模型冷加载和缓存复用按各次实际状态计量。</p><RunTimingChart :baseline="record" :replay="replay" /></article>
        </div>
        <section class="lab-run-visual-comparison" aria-label="双模型推理图">
          <div class="lab-section-head"><div><h2>推理图对照</h2><p>选择一部影片，两侧同步显示其排序证据。</p></div>
            <label v-if="results.length" class="lab-run-select">对照影片<select v-model="film" class="lab-select"><option v-for="row in results" :key="row.movie.movie_id" :value="row.movie.movie_id">{{ row.movie.title }}</option></select></label>
          </div>
          <div class="lab-run-dual">
            <article v-for="(value, index) in [record, replay]" :key="index" class="lab-card lab-run-graph-card">
              <span class="lab-run-kicker">{{ index ? '对比模型' : '原始模型' }}</span>
              <h3>{{ runModelLabel(value) }}</h3>
              <p>{{ strategyLabels[value.result.strategy] }}<template v-if="value.model"> · {{ value.model.layers }} 层 · {{ value.model.embedding_dim }} 维</template></p>
              <RunGraph :analysis="value" :active="film" @select="film = $event" />
              <RunEvidence :analysis="value" :movie-id="film" />
              <RunLayerDetails :analysis="value" />
            </article>
          </div>
        </section>
        <article class="lab-card">
          <h3>Top-20 名次变化</h3>
          <div class="lab-table-scroll" role="region" aria-label="Top-20 名次变化表" tabindex="0">
            <table class="lab-table lab-run-ranks">
              <thead><tr><th scope="col">影片</th><th scope="col">原始名次</th><th scope="col">对比名次</th><th scope="col">变化</th></tr></thead>
              <tbody><tr v-for="row in results" :key="row.movie.movie_id" :class="{ 'is-selected': film === row.movie.movie_id }">
                <th scope="row"><button type="button" :aria-pressed="film === row.movie.movie_id" @click="film = row.movie.movie_id">{{ row.movie.title }}</button></th>
                <td>{{ row.before ?? '未入榜' }}</td><td>{{ row.after ?? '未入榜' }}</td><td>{{ rankChange(row.before, row.after) }}</td>
              </tr></tbody>
            </table>
          </div>
        </article>
        <RunContextCard :context="record.context" />
      </div>
    </template>
  </section>
</template>
