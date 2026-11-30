<script setup lang="ts">
import { Boxes, Gauge, HardDrive, Target, UsersRound } from 'lucide-vue-next'
import { computed, ref, watch } from 'vue'
import { api } from '../api/client'
import { formatDate } from '../catalog'
import RequestState from '../components/RequestState.vue'
import { useRequest } from '../composables/useRequest'
import ChartSurface from './charts/ChartSurface.vue'
import { accuracyChart, resourceChart, retentionChart, sizeAccuracyChart } from './charts/options'
import { integer, modelLabel, number, numberWithUnit, percent } from './format'
import type { Cutoff, EvaluationDashboard, EvaluationModel, RunHistory, Split } from './types'

const split = ref<Split>('valid')
const runId = ref('')
const cutoff = ref<Cutoff>(20)
watch(split, () => { runId.value = '' }, { flush: 'sync' })

const runHistory = useRequest(() => split.value, (signal) => api<RunHistory>('/evaluation/runs', { signal, params: { split: split.value } }))
const { data, loading, error, retry } = useRequest(() => [split.value, runId.value], (signal) => (
  api<EvaluationDashboard>('/evaluation/models', { signal, params: { split: split.value, run_id: runId.value } })
))

const rows = computed(() => data.value?.models ?? [])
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
const hasSizeAccuracy = computed(() => rows.value.some((row) => row.model.disk_fp16_mb != null && accuracy(row)?.recall != null))
const accuracyOption = computed(() => accuracyChart(rows.value, accuracy))
const scatterOption = computed(() => sizeAccuracyChart(rows.value, accuracy))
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
</script>

<template>
  <section aria-labelledby="benchmark-title" class="lab-section">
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

    <RequestState v-if="!rows.length" :loading="loading" :error="error" empty="暂无登记的模型。" @retry="retry" />
    <template v-else>
      <div class="lab-kpis" aria-label="评测概览">
        <article class="lab-kpi"><Boxes :size="19" /><span>已登记模型</span><strong>{{ rows.length }}</strong><small>{{ rows.filter((row) => row.model.is_online_enabled).length }} 个支持在线推理</small></article>
        <article class="lab-kpi"><UsersRound :size="19" /><span>报告覆盖用户</span><strong>{{ data?.run ? integer.format(data.run.cohort.users) : '—' }}</strong><small>{{ data?.run ? `符合条件 ${integer.format(data.run.cohort.eligible_users)} 人` : '当前切分暂无离线报告' }}</small></article>
        <article class="lab-kpi"><Target :size="19" /><span>默认模型 Recall@{{ cutoff }}</span><strong>{{ percent(defaultRow ? accuracy(defaultRow)?.recall : null) }}</strong><small>{{ defaultRow ? modelLabel(defaultRow.model) : '无默认模型' }}</small></article>
        <article class="lab-kpi"><HardDrive :size="19" /><span>默认模型 FP16 包体缩减</span><strong>{{ percent(defaultRow?.fp16_reduction_vs_teacher) }}</strong><small>{{ data?.teacher_model_key ? '以 Teacher 为基线' : '暂无教师基线' }}</small></article>
      </div>

      <div class="lab-chart-grid">
        <article class="lab-card">
          <h3>排序精度</h3>
          <p>Recall 与 NDCG · Top-{{ cutoff }} · {{ source }}</p>
          <ChartSurface v-if="hasAccuracy" :option="accuracyOption" label="各模型 Recall 和 NDCG 对比柱状图" />
          <p v-else class="lab-chart-empty">当前来源暂无 Top-{{ cutoff }} 精度记录。</p>
        </article>
        <article class="lab-card">
          <h3>包体与召回</h3>
          <p>每个点代表同一测评口径下的一个模型。</p>
          <ChartSurface v-if="hasSizeAccuracy" :option="scatterOption" label="FP16 包体大小和召回率散点图" />
          <p v-else class="lab-chart-empty">暂无可同时对照的包体和召回记录。</p>
        </article>
        <article class="lab-card">
          <h3>剪枝保留率</h3>
          <p>各模型 CSR 中保留的边与嵌入项比例。</p>
          <ChartSurface :option="retentionOption" label="边和嵌入保留率对比柱状图" />
        </article>
        <article class="lab-card">
          <div class="lab-card__header">
            <div><h3>资源开销</h3><p>切换指标，查看各模型的开销。</p></div>
            <select v-model="resourceKey" class="lab-select" aria-label="资源指标">
              <option v-for="metric in resources" :key="metric.key" :value="metric.key">{{ metric.label }}</option>
            </select>
          </div>
          <ChartSurface v-if="hasResource" :option="resourceOption" :label="`各模型${selectedResource.label}对比柱状图`" />
          <p v-else class="lab-chart-empty">当前报告暂无该资源指标。</p>
        </article>
      </div>

      <article class="lab-card lab-metrics">
        <div class="lab-card__header">
          <div>
            <h3>完整指标</h3>
            <p>冷启动包含文件准备和全图传播，P50 / P95 为预热后单用户 Top-20 评分耗时。</p>
          </div>
          <Gauge :size="21" />
        </div>
        <div class="lab-table-scroll" tabindex="0" role="region" aria-label="完整模型指标表">
          <table class="lab-table">
            <thead><tr>
              <th scope="col">模型</th><th scope="col">层数</th><th scope="col">Recall@{{ cutoff }}</th><th scope="col">NDCG@{{ cutoff }}</th>
              <th scope="col">FP16 (MiB)</th><th scope="col">保留嵌入项</th><th scope="col">保留边</th><th scope="col">理论 GFLOPs</th>
              <th scope="col">冷启动 (ms)</th><th scope="col">传播 (ms)</th><th scope="col">RSS (MiB)</th><th scope="col">P50 (ms)</th><th scope="col">P95 (ms)</th>
            </tr></thead>
            <tbody>
              <tr v-for="row in rows" :key="row.model.model_key">
                <th scope="row" :title="row.model.model_key">{{ modelLabel(row.model) }}<small v-if="row.model.is_default" class="lab-badge">默认</small><small v-else-if="!row.model.is_online_enabled" class="lab-badge lab-badge--neutral">离线</small></th>
                <td>{{ row.model.gnn_layer }}</td><td>{{ percent(accuracy(row)?.recall) }}</td><td>{{ percent(accuracy(row)?.ndcg) }}</td>
                <td>{{ number(row.model.disk_fp16_mb) }}</td><td>{{ row.retained_embedding_entries == null ? '—' : integer.format(row.retained_embedding_entries) }}</td>
                <td>{{ row.retained_edge_entries == null ? '—' : integer.format(row.retained_edge_entries) }}</td><td>{{ number(row.estimated_spmm_gflops, 3) }}</td>
                <td>{{ number(row.offline?.cold_load_ms) }}</td><td>{{ number(row.offline?.propagation_ms) }}</td><td>{{ number(row.offline?.peak_process_rss_mib) }}</td>
                <td>{{ number(row.offline?.ranking.p50_ms) }}</td><td>{{ number(row.offline?.ranking.p95_ms) }}</td>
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
</template>
