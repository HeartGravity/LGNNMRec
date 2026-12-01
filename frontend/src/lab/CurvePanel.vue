<script setup lang="ts">
import { Activity, Layers3 } from 'lucide-vue-next'
import type { EChartsOption } from 'echarts'
import { LineChart } from 'echarts/charts'
import { use } from 'echarts/core'
import { computed, ref, watch } from 'vue'
import { api } from '../api/client'
import RequestState from '../components/RequestState.vue'
import { useRequest } from '../composables/useRequest'
import ChartSurface from './charts/ChartSurface.vue'
import { number, numberWithUnit, percent } from './format'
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
const checkpoint = computed(() => checkpoints.value.find(entry => entry.point.model_key === checkpointKey.value)?.point)

function selectCheckpoint(key: string) {
  if (checkpoints.value.some(entry => entry.point.model_key === key)) checkpointKey.value = key
}
function plotted(points: CurvePoint[]) {
  return points.flatMap(point => {
    const cost = selectedAxis.value.cost(point)
    const score = point[metric.value]
    return cost == null || score == null ? [] : [{ name: point.model_key, value: [cost, score * 100] as [number, number] }]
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
const chart = computed<EChartsOption>(() => ({
  animationDuration: 350,
  grid: { left: 55, right: 23, top: 35, bottom: 60 },
  media: [{ query: { maxWidth: 420 }, option: { grid: { top: 66, left: 50, right: 16 } } }],
  tooltip: {
    trigger: 'item', renderMode: 'richText', confine: true, backgroundColor: '#1c1f29', borderColor: '#475266',
    textStyle: { color: '#f4f3f2' }, formatter: params => {
      const item = Array.isArray(params) ? params[0] : params
      const [cost, score] = item.value as [number, number]
      return `${item.name}\n${selectedAxis.value.label} ${cost.toFixed(2)}${selectedAxis.value.unit}\n${metricLabel.value} ${score.toFixed(2)}%`
    },
  },
  legend: { top: 0, textStyle: { color: '#aaa9b4' } },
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
      name: group.label, type: 'line' as const, symbolSize: 7, data: group.plotted,
      color: group.color, lineStyle: { opacity: .76, width: 2 },
    })),
    ...(showFrontier.value && frontier.value.length ? [{
      name: '帕累托前沿', type: 'line' as const, data: frontier.value,
      color: '#f6c786', lineStyle: { type: 'dashed' as const, width: 1.5 }, symbolSize: 4,
    }] : []),
    ...(baselinePlot.value.length ? [{
      name: '教师基线', type: 'scatter' as const, data: baselinePlot.value, symbol: 'diamond', symbolSize: 12, color: '#f6c786',
    }] : []),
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
            <div><h3><Activity :size="17" aria-hidden="true" /> 压缩与精度</h3><p>前沿标出当前维度下包体或保留率更低、排序精度更高的非支配点。</p></div>
            <label class="lab-curve-frontier"><input v-model="showFrontier" type="checkbox" /> 显示前沿</label>
          </div>
          <ChartSurface v-if="hasPlot" :option="chart" :label="`v1 和 v2 的${selectedAxis.label}与${metricLabel}曲线`" :height="365" @point="selectCheckpoint" />
          <p v-else class="lab-chart-empty">当前维度暂无成对记录。</p>
          <div class="lab-curve-counts"><span v-for="group in plottedGroups" :key="group.key">{{ group.label }} <strong>{{ group.plotted.length }} 个可绘制点</strong></span></div>
        </article>
        <article class="lab-card lab-curve-point">
          <h3><Layers3 :size="17" aria-hidden="true" /> 检查点详情</h3>
          <label class="lab-settings">训练检查点
            <select v-model="checkpointKey" :disabled="!checkpoints.length">
              <option v-for="entry in checkpoints" :key="entry.point.model_key" :value="entry.point.model_key">{{ entry.label }}</option>
            </select>
          </label>
          <template v-if="checkpoint">
            <p>{{ checkpoint.model_key }} · {{ checkpoint.is_online_enabled ? '可在线对照' : '离线记录' }}</p>
            <dl class="lab-curve-facts">
              <dt>Recall@20</dt><dd>{{ percent(checkpoint.recall20) }}</dd><dt>NDCG@20</dt><dd>{{ percent(checkpoint.ndcg20) }}</dd>
              <dt>相对 Teacher Recall</dt><dd>{{ numberWithUnit(checkpoint.recall_vs_teacher_pct, '%', 1) }}</dd>
              <dt>目标边 / 嵌入保留</dt><dd>{{ percent(checkpoint.target_edge_ratio, 1) }} / {{ percent(checkpoint.target_emb_ratio, 1) }}</dd>
              <dt>实测边 / 嵌入保留</dt><dd>{{ percent(checkpoint.edge_preserve_ratio, 1) }} / {{ percent(checkpoint.emb_preserve_ratio, 1) }}</dd>
              <dt>FP16 / FP32 包体 (MiB)</dt><dd>{{ number(checkpoint.disk_fp16_mib) }} / {{ number(checkpoint.disk_fp32_mib) }}</dd>
              <dt>端侧稀疏物品表</dt><dd>{{ numberWithUnit(checkpoint.mobile_sparse_mib, 'MiB') }}</dd>
            </dl>
            <a v-if="checkpoint.is_online_enabled" :href="`?model_key=${encodeURIComponent(checkpoint.model_key)}#inference`" class="button-subtle">在 A/B 中对照</a>
          </template>
        </article>
      </div>
    </template>
  </section>
</template>
