<script setup lang="ts">
import { Activity, ArrowDownRight, ArrowUpRight, Layers3 } from 'lucide-vue-next'
import type { EChartsOption } from 'echarts'
import { LineChart } from 'echarts/charts'
import { use } from 'echarts/core'
import { computed, ref, watch } from 'vue'
import { api } from '../api/client'
import RequestState from '../components/RequestState.vue'
import { useRequest } from '../composables/useRequest'
import ChartSurface from './charts/ChartSurface.vue'
import { evaluationMotion } from './charts/options'
import { numberWithUnit, percent } from './format'
import type { CurvePoint, EvaluationCurves } from './types'

use([LineChart])
const request = useRequest(() => 'curves', signal => api<EvaluationCurves>('/evaluation/curves', { signal }))
const axes = {
  edges: { label: '目标边保留率', unit: '%', cost: (point: CurvePoint) => point.target_edge_ratio == null ? null : 100 * point.target_edge_ratio },
  embeddings: { label: '目标嵌入保留率', unit: '%', cost: (point: CurvePoint) => point.target_emb_ratio == null ? null : 100 * point.target_emb_ratio },
  actualEdges: { label: '实测边保留率', unit: '%', cost: (point: CurvePoint) => point.edge_preserve_ratio == null ? null : 100 * point.edge_preserve_ratio },
  actualEmbeddings: { label: '实测嵌入保留率', unit: '%', cost: (point: CurvePoint) => point.emb_preserve_ratio == null ? null : 100 * point.emb_preserve_ratio },
  disk: { label: 'FP16 资产包体', unit: ' MiB', cost: (point: CurvePoint) => point.disk_fp16_mib },
} as const
const versions = [
  { key: 'v1_no_ureg', label: 'v1 · 无均匀性正则', color: '#bca9ff' },
  { key: 'v2_full_lightgnn', label: 'v2 · 完整 LightGNN', color: '#8be0f1' },
] as const
const sources = { pareto_json: '导出测评报告', training_csv: '训练汇总与模型登记', registry_fallback: '模型登记' }
const axisKey = ref<keyof typeof axes>('edges')
const metric = ref<'recall20' | 'ndcg20'>('recall20')
const showFrontier = ref(true)
const checkpointKey = ref('')
const previewKey = ref<string | null>(null)
const selectedAxis = computed(() => axes[axisKey.value])
const metricLabel = computed(() => metric.value === 'recall20' ? 'Recall@20' : 'NDCG@20')
const groups = computed(() => versions.map(version => ({
  ...version, points: request.data.value?.series[version.key] ?? [],
})))
watch(request.data, value => {
  if (value && !groups.value.some(group => group.points.some(point => point.target_edge_ratio != null))
    && groups.value.some(group => group.points.some(point => point.edge_preserve_ratio != null))) axisKey.value = 'actualEdges'
})
const baselines = computed(() => [
  { label: 'Teacher', point: request.data.value?.baselines.teacher },
  { label: 'Mid-Teacher', point: request.data.value?.baselines.mid_teacher },
].flatMap(entry => entry.point ? [{ label: entry.label, point: entry.point }] : []))
const checkpoints = computed(() => [...groups.value.flatMap(group => group.points.map(point => ({
  point, label: `${group.label.split(' · ')[0]} · PRN ${point.prn_step ?? '—'}`,
}))), ...baselines.value])
watch(checkpoints, (available) => {
  if (!available.some(entry => entry.point.model_key === checkpointKey.value)) {
    checkpointKey.value = available.find(entry => entry.point.is_online_enabled && entry.point.prn_step === 11)?.point.model_key
      ?? available.find(entry => entry.point.is_online_enabled)?.point.model_key ?? available[0]?.point.model_key ?? ''
  }
})
const checkpoint = computed(() => checkpoints.value.find(entry => entry.point.model_key === (previewKey.value ?? checkpointKey.value))?.point)
const teacher = computed(() => request.data.value?.baselines.teacher)
const isTeacher = computed(() => checkpoint.value?.model_key === teacher.value?.model_key && !!teacher.value)
const isBaseline = computed(() => baselines.value.some(entry => entry.point.model_key === checkpoint.value?.model_key))
const sizeChange = computed(() => {
  const size = checkpoint.value?.disk_fp16_mib
  const baseline = teacher.value?.disk_fp16_mib
  return size != null && baseline != null && baseline > 0 ? 1 - size / baseline : null
})
const relativeRecall = computed(() => {
  const point = checkpoint.value
  if (point?.recall_vs_teacher_pct != null) return point.recall_vs_teacher_pct / 100
  const baseline = teacher.value?.recall20
  return point?.recall20 != null && baseline != null && baseline > 0 ? point.recall20 / baseline : null
})
const measuredPercent = (value: number | null, digits = 2) => value == null ? '未记录' : percent(value, digits)
const measuredSize = (value: number | null) => value == null ? '未记录' : numberWithUnit(value, 'MiB')
function pairedValues(left: number | null, right: number | null, format: (value: number | null) => string, empty = '未记录') {
  return left == null && right == null ? empty : `${format(left)} / ${format(right)}`
}
const targets = (point: CurvePoint) => {
  return pairedValues(point.target_edge_ratio, point.target_emb_ratio, value => measuredPercent(value, 1), isBaseline.value ? '不适用' : '未记录')
}
const facts = computed(() => {
  const point = checkpoint.value
  if (!point) return []
  return [
    { label: '剪枝目标 · 边 / 嵌入', value: targets(point) },
    { label: '实际保留 · 边 / 嵌入', value: pairedValues(point.edge_preserve_ratio, point.emb_preserve_ratio, value => measuredPercent(value, 1)) },
    { label: 'FP16 / FP32 包体', value: pairedValues(point.disk_fp16_mib, point.disk_fp32_mib, measuredSize) },
    { label: '端侧稀疏物品表', value: measuredSize(point.mobile_sparse_mib) },
  ]
})

watch([axisKey, metric, showFrontier, request.data], () => { previewKey.value = null })

function selectCheckpoint(key: string) {
  if (!checkpoints.value.some(entry => entry.point.model_key === key)) return
  checkpointKey.value = key
  previewKey.value = null
}
function plotted(points: CurvePoint[]) {
  return points.flatMap(point => {
    const cost = selectedAxis.value.cost(point)
    const score = point[metric.value]
    return cost == null || score == null ? [] : [{ id: point.model_key, name: point.model_key, value: [cost, score * 100] as [number, number] }]
  }).sort((a, b) => a.value[0] - b.value[0])
}
const plottedGroups = computed(() => groups.value.map(group => ({ ...group, plotted: plotted(group.points) })))
const baselinePlot = computed(() => plotted(baselines.value.map(entry => entry.point)))
const frontier = computed(() => {
  let best = -Infinity
  return plottedGroups.value.flatMap(group => group.plotted).sort((a, b) =>
    a.value[0] - b.value[0] || b.value[1] - a.value[1]).filter(point => {
    if (point.value[1] <= best) return false
    best = point.value[1]
    return true
  })
})
const hasPlot = computed(() => plottedGroups.value.some(group => group.plotted.length) || baselinePlot.value.length > 0)
const frontierName = '帕累托前沿'
const baselineName = '教师基线'
const chart = computed<EChartsOption>(() => ({
  ...evaluationMotion,
  grid: { left: 49, right: 17, top: 31, bottom: 46 },
  tooltip: {
    trigger: 'item', renderMode: 'richText', confine: true, backgroundColor: '#1c1f29', borderColor: '#475266',
    textStyle: { color: '#f4f3f2' }, formatter: params => {
      const item = Array.isArray(params) ? params[0] : params
      const [cost, score] = item.value as [number, number]
      return `${item.name}\n${selectedAxis.value.label} ${cost.toFixed(2)}${selectedAxis.value.unit}\n${metricLabel.value} ${score.toFixed(2)}%`
    },
  },
  legend: {
    top: 1, itemWidth: 15, itemHeight: 8, formatter: name => name.split(' · ')[0], textStyle: { color: '#aaa9b4', fontSize: 11 },
    data: [
      ...plottedGroups.value.filter(group => group.plotted.length).map(group => group.label),
      ...(showFrontier.value && frontier.value.length ? [frontierName] : []),
      ...(baselinePlot.value.length ? [baselineName] : []),
    ],
  },
  xAxis: {
    type: 'value', name: selectedAxis.value.label, nameLocation: 'middle', nameGap: 29,
    axisLabel: { color: '#aaa9b4', formatter: `{value}${selectedAxis.value.unit}` }, nameTextStyle: { color: '#aaa9b4' },
    splitLine: { lineStyle: { color: '#303442' } }, min: 0,
  },
  yAxis: {
    type: 'value', scale: true, axisLabel: { color: '#aaa9b4', formatter: '{value}%' },
    splitLine: { lineStyle: { color: '#303442', type: 'dashed' } },
  },
  series: [
    ...plottedGroups.value.map(group => ({
      id: group.key, name: group.label, type: 'line' as const, symbol: 'circle',
      symbolSize: (_: unknown, item: { name?: string }) => item.name === checkpointKey.value ? 11 : 8,
      data: group.plotted,
      emphasis: { scale: 1.45 },
      color: group.color, lineStyle: { opacity: .76, width: 2 },
    })),
    {
      id: 'frontier', name: frontierName, type: 'line', data: showFrontier.value ? frontier.value : [],
      color: '#f6c786', lineStyle: { type: 'dashed', width: 1.5 }, symbol: 'none', silent: true, z: 4,
    },
    {
      id: 'baselines', name: baselineName, type: 'scatter', data: baselinePlot.value, symbol: 'diamond', symbolSize: 12, color: '#f6c786',
    },
  ],
}))
</script>

<template>
  <section class="lab-section lab-curves" aria-labelledby="curves-title">
    <div class="lab-section-head">
      <div><h2 id="curves-title">全局压缩帕累托曲线</h2>
        <p v-if="request.data.value">{{ request.data.value.metric_split.source_file }} · 训练选模 · {{ sources[request.data.value.source] }}</p>
      </div>
      <div class="lab-settings lab-curves__settings">
        <label>压缩维度<select v-model="axisKey"><option v-for="(axis, key) in axes" :key="key" :value="key">{{ axis.label }}</option></select></label>
        <label>排序精度<select v-model="metric"><option value="recall20">Recall@20</option><option value="ndcg20">NDCG@20</option></select></label>
      </div>
    </div>
    <RequestState v-if="!request.data.value" :loading="request.loading.value" :error="request.error.value" empty="暂无剪枝报告。" @retry="request.retry" />
    <template v-else>
      <div class="lab-curve-grid">
        <article class="lab-card lab-curve-plot">
          <div class="lab-card__header">
            <div><h3><Activity :size="17" aria-hidden="true" /> 压缩与精度</h3><p>悬停预览检查点，点击锁定。</p></div>
            <label class="lab-curve-frontier"><input v-model="showFrontier" type="checkbox" /> 显示前沿</label>
          </div>
          <ChartSurface v-if="hasPlot" :option="chart" :label="`v1 和 v2 的${selectedAxis.label}与${metricLabel}曲线`" :height="267" animate-updates preview-points @point="selectCheckpoint" @point-preview="previewKey = $event" />
          <p v-else class="lab-chart-empty">当前维度暂无成对记录。</p>
          <div class="lab-curve-counts"><span v-for="group in plottedGroups" :key="group.key">{{ group.label }} <strong>{{ group.plotted.length }} 个可绘制点</strong></span></div>
        </article>
        <article class="lab-card lab-curve-point">
          <div class="lab-curve-point__head">
            <h3><Layers3 :size="17" aria-hidden="true" /> 检查点详情</h3>
            <span v-if="checkpoint" :class="{ 'is-preview': previewKey && previewKey !== checkpointKey }">{{ previewKey && previewKey !== checkpointKey ? '预览' : '已选定' }}</span>
          </div>
          <label class="lab-settings">训练检查点
            <select v-model="checkpointKey" :disabled="!checkpoints.length" @change="previewKey = null">
              <option v-for="entry in checkpoints" :key="entry.point.model_key" :value="entry.point.model_key">{{ entry.label }}</option>
            </select>
          </label>
          <template v-if="checkpoint">
            <div class="lab-curve-point__identity"><strong>{{ checkpoint.model_key }}</strong><span>{{ checkpoint.is_online_enabled ? '可在线对照' : '离线记录' }}</span></div>
            <div class="lab-curve-gains">
              <div>
                <span>FP16 包体{{ sizeChange != null && sizeChange < 0 ? '增幅' : '缩减' }}</span>
                <strong :class="{ 'is-gain': sizeChange != null && sizeChange > 0, 'is-cost': sizeChange != null && sizeChange < 0, 'is-unavailable': isTeacher || sizeChange == null }">
                  <ArrowDownRight v-if="sizeChange != null && sizeChange > 0" :size="15" aria-hidden="true" />
                  <ArrowUpRight v-else-if="sizeChange != null && sizeChange < 0" :size="15" aria-hidden="true" />
                  {{ isTeacher ? '基线自身' : sizeChange == null ? '暂无对照' : percent(Math.abs(sizeChange), 1) }}
                </strong>
              </div>
              <div>
                <span>Recall@20 保留</span>
                <strong :class="{ 'is-unavailable': isTeacher || relativeRecall == null }">{{ isTeacher ? '基线自身' : relativeRecall == null ? '暂无对照' : percent(relativeRecall, 1) }}</strong>
              </div>
              <small>相对 Teacher</small>
            </div>
            <dl class="lab-curve-quality">
              <div :class="{ 'is-current': metric === 'recall20' }"><dt>Recall@20</dt><dd>{{ measuredPercent(checkpoint.recall20) }}</dd></div>
              <div :class="{ 'is-current': metric === 'ndcg20' }"><dt>NDCG@20</dt><dd>{{ measuredPercent(checkpoint.ndcg20) }}</dd></div>
            </dl>
            <dl class="lab-curve-facts">
              <template v-for="fact in facts" :key="fact.label"><dt>{{ fact.label }}</dt><dd>{{ fact.value }}</dd></template>
            </dl>
            <div class="lab-curve-point__footer">
              <a v-if="checkpoint.is_online_enabled" :href="`?model_key=${encodeURIComponent(checkpoint.model_key)}#inference`" class="button-subtle">用于在线对比</a>
            </div>
          </template>
          <p v-else>当前报告没有可查看的检查点。</p>
        </article>
      </div>
    </template>
  </section>
</template>
