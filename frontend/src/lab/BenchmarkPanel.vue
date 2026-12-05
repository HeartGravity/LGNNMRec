<script setup lang="ts">
import { ArrowDown, ArrowUp, ArrowUpDown, Boxes, ChevronDown, HardDrive, Target, UsersRound } from 'lucide-vue-next'
import { computed, ref, watch } from 'vue'
import { api } from '../api/client'
import { formatDate } from '../catalog'
import RequestState from '../components/RequestState.vue'
import { useRequest } from '../composables/useRequest'
import ChartSurface from './charts/ChartSurface.vue'
import { accuracyChart, resourceChart, retentionChart, sizeAccuracyChart } from './charts/options'
import { integer, modelLabel, number, numberWithUnit, percent } from './format'
import { compareModels, modelColor } from './modelPresentation'
import type { Cutoff, EvaluationDashboard, EvaluationModel, RunHistory, Split } from './types'

const split = ref<Split>('valid')
const runId = ref('')
const cutoff = ref<Cutoff>(20)
const reportOpened = ref(false)
watch(split, () => { runId.value = '' }, { flush: 'sync' })

const overview = useRequest(() => 'valid', signal => api<EvaluationDashboard>('/evaluation/models', { signal, params: { split: 'valid' } }))
const usesOverview = computed(() => split.value === 'valid' && !runId.value)
const runHistory = useRequest(() => reportOpened.value ? split.value : null, (signal) => (
  reportOpened.value ? api<RunHistory>('/evaluation/runs', { signal, params: { split: split.value } }) : Promise.resolve(null)
))
const report = useRequest(() => usesOverview.value ? null : `${split.value}:${runId.value}`, (signal) => (
  usesOverview.value ? Promise.resolve(null) : api<EvaluationDashboard>('/evaluation/models', { signal, params: { split: split.value, run_id: runId.value } })
))
const currentRequest = computed(() => usesOverview.value ? overview : report)
const data = computed(() => currentRequest.value.data.value)
const loading = computed(() => currentRequest.value.loading.value)
const error = computed(() => currentRequest.value.error.value)
const overviewData = overview.data
const overviewDefault = computed(() => overviewData.value?.models.find(row => row.model.is_default))
const overviewRecall = computed(() => overviewDefault.value?.offline?.quality.find(metric => metric.k === 20)?.recall)
const overviewOnline = computed(() => overviewData.value?.models.filter(row => row.model.is_online_enabled).length)

function showReport(event: Event) {
  if ((event.currentTarget as HTMLDetailsElement).open) reportOpened.value = true
}

const rows = computed(() => [...(data.value?.models ?? [])].sort((a, b) => compareModels(a.model, b.model)))
const defaultRow = computed(() => rows.value.find((row) => row.model.is_default))
const checkpointOnly = computed(() => data.value?.data_split.split === 'test' && !data.value.run)
function accuracy(row: EvaluationModel) {
  if (checkpointOnly.value) return cutoff.value === 20 ? row.checkpoint_selection_at_20 ?? undefined : undefined
  return row.offline?.quality.find((metric) => metric.k === cutoff.value)
}
const source = computed(() => {
  if (checkpointOnly.value) return 'tstMat.pkl 训练选模记录'
  if (data.value?.run) return `${data.value.data_split.source_file} · ${data.value.run.cohort.mode === 'full' ? '全量' : '抽样'}测评`
  return '等待测评报告'
})
const hasAccuracy = computed(() => rows.value.some((row) => {
  const metric = accuracy(row)
  return metric?.recall != null || metric?.ndcg != null
}))
const scatterRows = computed(() => rows.value.filter(row => row.model.disk_fp16_mb != null && accuracy(row)?.recall != null))
const scatterSelection = ref('')
const scatterKey = computed(() => {
  if (scatterRows.value.some(row => row.model.model_key === scatterSelection.value)) return scatterSelection.value
  return (scatterRows.value.find(row => row.model.is_default) ?? scatterRows.value[0])?.model.model_key ?? ''
})
const accuracyOption = computed(() => accuracyChart(rows.value, accuracy))
const scatterOption = computed(() => sizeAccuracyChart(scatterRows.value, accuracy, scatterKey.value))
const retentionOption = computed(() => retentionChart(rows.value))
const developmentRows = computed(() => rows.value.filter((row) => row.checkpoint_selection_at_20))

const resources = [
  { key: 'disk', label: 'FP16 包体', unit: 'MiB', value: (row: EvaluationModel) => row.model.disk_fp16_mb },
  { key: 'cold', label: '冷启动', unit: 'ms', value: (row: EvaluationModel) => row.offline?.cold_load_ms },
  { key: 'load', label: '文件校验与解包', unit: 'ms', value: (row: EvaluationModel) => row.offline?.artifact_load_ms },
  { key: 'propagation', label: '全图传播', unit: 'ms', value: (row: EvaluationModel) => row.offline?.propagation_ms },
  { key: 'memory', label: '进程峰值 RSS', unit: 'MiB', value: (row: EvaluationModel) => row.offline?.peak_process_rss_mib },
  { key: 'p50', label: 'Top-20 评分 P50', unit: 'ms', value: (row: EvaluationModel) => row.offline?.ranking.p50_ms },
  { key: 'p95', label: 'Top-20 评分 P95', unit: 'ms', value: (row: EvaluationModel) => row.offline?.ranking.p95_ms },
  { key: 'flops', label: '理论 SpMM FLOPs', unit: 'GFLOPs', value: (row: EvaluationModel) => row.estimated_spmm_gflops },
]
const resourceKey = ref('disk')
const selectedResource = computed(() => resources.find((resource) => resource.key === resourceKey.value) || resources[0])
const hasResource = computed(() => rows.value.some((row) => selectedResource.value.value(row) != null))
const resourceOption = computed(() => resourceChart(rows.value, selectedResource.value.value, selectedResource.value.unit))

const asInteger = (value: number | null | undefined) => value == null ? '—' : integer.format(value)
const columns = computed(() => [
  { key: 'layer', label: '层数', value: (row: EvaluationModel) => row.model.gnn_layer, format: asInteger },
  { key: 'recall', label: `Recall@${cutoff.value}`, value: (row: EvaluationModel) => accuracy(row)?.recall, format: percent },
  { key: 'ndcg', label: `NDCG@${cutoff.value}`, value: (row: EvaluationModel) => accuracy(row)?.ndcg, format: percent },
  { key: 'size', label: 'FP16 (MiB)', value: (row: EvaluationModel) => row.model.disk_fp16_mb, format: number },
  { key: 'embeddings', label: '保留嵌入项', value: (row: EvaluationModel) => row.retained_embedding_entries, format: asInteger },
  { key: 'edges', label: '保留边', value: (row: EvaluationModel) => row.retained_edge_entries, format: asInteger },
  { key: 'flops', label: '理论 GFLOPs', value: (row: EvaluationModel) => row.estimated_spmm_gflops, format: (value: number | null | undefined) => number(value, 3) },
  { key: 'cold', label: '冷启动 (ms)', value: (row: EvaluationModel) => row.offline?.cold_load_ms, format: number },
  { key: 'propagation', label: '传播 (ms)', value: (row: EvaluationModel) => row.offline?.propagation_ms, format: number },
  { key: 'rss', label: 'RSS (MiB)', value: (row: EvaluationModel) => row.offline?.peak_process_rss_mib, format: number },
  { key: 'p50', label: 'P50 (ms)', value: (row: EvaluationModel) => row.offline?.ranking.p50_ms, format: number },
  { key: 'p95', label: 'P95 (ms)', value: (row: EvaluationModel) => row.offline?.ranking.p95_ms, format: number },
])
const sorting = ref<{ key: string; direction: 'ascending' | 'descending' }>({ key: 'model', direction: 'ascending' })
const sortedRows = computed(() => {
  const { key, direction } = sorting.value
  if (key === 'model') return direction === 'ascending' ? rows.value : [...rows.value].reverse()
  const column = columns.value.find(column => column.key === key)
  if (!column) return rows.value
  return [...rows.value].sort((a, b) => {
    const left = column.value(a)
    const right = column.value(b)
    if (left == null || right == null) return Number(left == null) - Number(right == null)
    return direction === 'ascending' ? left - right : right - left
  })
})

function sortBy(key: string) {
  sorting.value = { key, direction: sorting.value.key === key && sorting.value.direction === 'descending' ? 'ascending' : 'descending' }
}

function sortIcon(key: string) {
  if (sorting.value.key !== key) return ArrowUpDown
  return sorting.value.direction === 'ascending' ? ArrowUp : ArrowDown
}
</script>

<template>
  <section class="lab-kpis lab-kpis--overview" aria-label="valMat 留出评测概览" :aria-busy="overview.loading.value">
    <article class="lab-kpi">
      <Boxes :size="17" aria-hidden="true" /><span>已登记模型</span>
      <strong>{{ overviewData?.models.length ?? '—' }}</strong>
      <small>{{ overviewData ? `${overviewOnline} 个支持在线推理` : '模型登记' }}</small>
    </article>
    <article class="lab-kpi">
      <UsersRound :size="17" aria-hidden="true" /><span>报告覆盖用户</span>
      <strong>{{ asInteger(overviewData?.run?.cohort.users) }}</strong>
      <small>{{ overviewData?.run ? `valMat · 符合条件 ${integer.format(overviewData.run.cohort.eligible_users)} 人` : 'valMat · 暂无覆盖数据' }}</small>
    </article>
    <article class="lab-kpi">
      <Target :size="17" aria-hidden="true" /><span>默认模型 Recall@20</span>
      <strong>{{ percent(overviewRecall) }}</strong>
      <small>{{ overviewDefault ? `${modelLabel(overviewDefault.model)} · valMat` : 'valMat · 暂无默认模型数据' }}</small>
    </article>
    <article class="lab-kpi">
      <HardDrive :size="17" aria-hidden="true" /><span>默认模型 FP16 包体缩减</span>
      <strong>{{ percent(overviewDefault?.fp16_reduction_vs_teacher) }}</strong>
      <small>{{ overviewData?.teacher_model_key ? '相对 Teacher' : '暂无 Teacher 对照' }}</small>
    </article>
  </section>
  <p v-if="overview.error.value" class="lab-error" role="alert">评测概览加载失败。<button class="text-button" type="button" @click="overview.retry">重试</button></p>

  <slot />

  <details class="lab-card lab-full-report" @toggle="showReport">
    <summary>
      <span><span class="lab-full-report__open">展开</span><span class="lab-full-report__close">收起</span>完整模型测评</span>
      <ChevronDown :size="17" aria-hidden="true" />
    </summary>
    <section v-if="reportOpened" aria-labelledby="benchmark-title" class="lab-section">
      <div class="lab-section-head">
        <div>
          <h2 id="benchmark-title">模型测评</h2>
          <p v-if="data?.run">{{ source }} · {{ data.run.device_name }} · {{ formatDate(data.run.created_at) }}</p>
          <p v-else-if="checkpointOnly">{{ source }} · 训练阶段 Recall/NDCG@20</p>
        </div>
        <div class="lab-settings lab-settings--benchmark">
          <label for="benchmark-split">评测切分
            <select id="benchmark-split" v-model="split">
              <option value="valid">valMat · 留出</option><option value="test">tstMat · 选模</option>
            </select>
          </label>
          <label for="benchmark-run">测评报告
            <select id="benchmark-run" v-model="runId" :disabled="runHistory.loading.value || !runHistory.data.value?.runs.length">
              <option value="">自动选择</option>
              <option v-for="run in runHistory.data.value?.runs" :key="run.run_id" :value="run.run_id">
                {{ formatDate(run.created_at) }} · {{ run.cohort.mode === 'full' ? '全量' : '抽样' }} · {{ run.device_name }}
              </option>
            </select>
          </label>
          <label for="benchmark-cutoff">精度截断
            <select id="benchmark-cutoff" v-model.number="cutoff"><option :value="20">Top-20</option><option :value="40">Top-40</option></select>
          </label>
        </div>
      </div>
      <p v-if="runHistory.error.value" class="lab-error" role="alert">
        运行记录加载失败。<button class="text-button" type="button" @click="runHistory.retry">重试</button>
      </p>

      <RequestState v-if="!rows.length" :loading="loading" :error="error" empty="暂无登记的模型。" @retry="currentRequest.retry" />
      <template v-else>
        <div class="lab-chart-grid">
          <article class="lab-card">
            <h3>排序精度</h3>
            <p>Recall 与 NDCG · Top-{{ cutoff }} · {{ source }}</p>
            <ChartSurface v-if="hasAccuracy" :option="accuracyOption" label="各模型 Recall 和 NDCG 对比柱状图" animate-updates />
            <p v-else class="lab-chart-empty">当前来源暂无 Top-{{ cutoff }} 精度记录。</p>
          </article>
          <article class="lab-card">
            <h3>包体与召回</h3>
            <p>悬停查看数值，点击散点或下方模型名可标出对应点。</p>
            <template v-if="scatterRows.length">
              <ChartSurface :option="scatterOption" label="FP16 包体大小和召回率散点图" animate-updates @point="scatterSelection = $event" />
              <div class="lab-model-legend" role="group" aria-label="标记散点模型">
                <button v-for="{ model } in scatterRows" :key="model.model_key" type="button" :aria-pressed="scatterKey === model.model_key" @click="scatterSelection = model.model_key">
                  <i class="lab-model-dot" :style="{ backgroundColor: modelColor(model) }" aria-hidden="true"></i>{{ modelLabel(model) }}
                </button>
              </div>
            </template>
            <p v-else class="lab-chart-empty">暂无可同时对照的包体和召回记录。</p>
          </article>
          <article class="lab-card">
            <h3>剪枝保留率</h3>
            <p>各模型 CSR 中保留的边与嵌入项比例。</p>
            <ChartSurface :option="retentionOption" label="边和嵌入保留率对比柱状图" animate-updates />
          </article>
          <article class="lab-card">
            <div class="lab-card__header">
              <div><h3>资源开销</h3><p>切换指标，查看各模型的开销。</p></div>
              <select v-model="resourceKey" class="lab-select" aria-label="资源指标">
                <option v-for="metric in resources" :key="metric.key" :value="metric.key">{{ metric.label }}</option>
              </select>
            </div>
            <ChartSurface v-if="hasResource" :option="resourceOption" :label="`各模型${selectedResource.label}对比柱状图`" animate-updates />
            <p v-else class="lab-chart-empty">当前报告暂无该资源指标。</p>
          </article>
        </div>

        <article class="lab-card lab-metrics">
          <div class="lab-card__header">
            <div>
              <h3>完整指标</h3>
              <p>冷启动包含文件准备和全图传播，P50 / P95 为预热后单用户 Top-20 评分耗时。</p>
            </div>
          </div>
          <div class="lab-table-scroll" tabindex="0" role="region" aria-label="完整模型指标表">
            <table class="lab-table lab-table--sortable">
              <thead><tr>
                <th v-for="column in [{ key: 'model', label: '模型' }, ...columns]" :key="column.key" scope="col" :aria-sort="sorting.key === column.key ? sorting.direction : undefined">
                  <button type="button" @click="sortBy(column.key)">{{ column.label }}<component :is="sortIcon(column.key)" :size="13" aria-hidden="true" /></button>
                </th>
              </tr></thead>
              <tbody>
                <tr v-for="row in sortedRows" :key="row.model.model_key">
                  <th scope="row" :title="row.model.model_key"><i class="lab-model-dot" :style="{ backgroundColor: modelColor(row.model) }" aria-hidden="true"></i>{{ modelLabel(row.model) }}<small v-if="row.model.is_default" class="lab-badge">默认</small><small v-else-if="!row.model.is_online_enabled" class="lab-badge lab-badge--neutral">离线</small></th>
                  <td v-for="column in columns" :key="column.key">{{ column.format(column.value(row)) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <p v-if="data?.run && defaultRow?.offline" class="lab-note">
            {{ modelLabel(defaultRow.model) }} 文件校验与解包 {{ numberWithUnit(defaultRow.offline.artifact_load_ms, 'ms') }} · 评分样本 {{ defaultRow.offline.ranking.samples }} 个。
          </p>
        </article>

        <details v-if="developmentRows.length && !checkpointOnly" class="lab-card lab-development">
          <summary>训练选模记录 · tstMat.pkl</summary>
          <p>训练阶段记录的 Top-20 精度。</p>
          <div class="lab-table-scroll" tabindex="0" role="region" aria-label="训练选模指标表">
            <table class="lab-table">
              <thead><tr><th scope="col">模型</th><th scope="col">Recall@20</th><th scope="col">NDCG@20</th></tr></thead>
              <tbody><tr v-for="row in developmentRows" :key="row.model.model_key"><th scope="row">{{ modelLabel(row.model) }}</th><td>{{ percent(row.checkpoint_selection_at_20?.recall) }}</td><td>{{ percent(row.checkpoint_selection_at_20?.ndcg) }}</td></tr></tbody>
            </table>
          </div>
        </details>
      </template>
    </section>
  </details>
</template>
