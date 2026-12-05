<script setup lang="ts">
import type { EChartsOption } from 'echarts'
import { computed } from 'vue'
import ChartSurface from './charts/ChartSurface.vue'
import type { RunAnalysis } from './runTypes'

const props = defineProps<{ baseline: RunAnalysis; replay?: RunAnalysis }>()
const stages = [
  { key: 'preparation_ms', title: '模型准备' }, { key: 'inference_ms', title: '模型推理' },
  { key: 'candidate_lookup_ms', title: '候选读取' }, { key: 'rerank_ms', title: '偏好重排' },
  { key: 'output_ms', title: '片单组装' },
] as const
const option = computed<EChartsOption>(() => ({
  animationDuration: 320, animationDurationUpdate: 260,
  grid: { left: 72, right: 37, top: props.replay ? 29 : 12, bottom: 27 },
  legend: { show: Boolean(props.replay), top: 0, textStyle: { color: '#b0b5c2' } },
  tooltip: {
    trigger: 'axis', axisPointer: { type: 'shadow' }, confine: true, renderMode: 'richText',
    backgroundColor: '#232734', textStyle: { color: '#edeef3' }, valueFormatter: value => value === '-' || value == null ? '未发生' : `${value} ms`,
  },
  xAxis: { type: 'value', name: 'ms', nameGap: 7, nameTextStyle: { color: '#b0b5c2' }, axisLabel: { color: '#b0b5c2' }, splitLine: { lineStyle: { color: '#353946', type: 'dashed' } } },
  yAxis: { type: 'category', inverse: true, data: stages.map(stage => stage.title), axisLabel: { color: '#b0b5c2' }, axisTick: { show: false } },
  series: (props.replay ? [props.baseline, props.replay] : [props.baseline]).map((run, index) => ({
    id: index ? 'replay' : 'baseline', name: index ? '对比模型' : '原始记录', type: 'bar', barMaxWidth: 13,
    itemStyle: { color: index ? '#bca9ff' : '#8be0f1', borderRadius: [0, 3, 3, 0] },
    data: stages.map(stage => run.timings[stage.key]?.toFixed(2) ?? '-'),
  })),
}))
</script>

<template>
  <ChartSurface :option="option" :height="replay ? 244 : 162" label="推荐各阶段耗时" animate-updates />
</template>
