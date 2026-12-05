import type { EChartsOption } from 'echarts'
import { genreLabel } from '../../catalog'
import { modelLabel } from '../format'
import { modelColor } from '../modelPresentation'
import type { Accuracy, ComparisonModel, EvaluationModel, Explanation } from '../types'

export const chartColors = ['#8be0f1', '#bca9ff', '#82d8b7', '#87aef2']
const text = '#aaa9b4'
const gridLine = '#353946'
const tooltip = {
  renderMode: 'richText' as const,
  backgroundColor: '#1c1f29',
  borderColor: '#475266',
  textStyle: { color: '#f4f3f2' },
  confine: true,
}
const axisLabel = { color: text, fontSize: 11 }
const splitLine = { lineStyle: { color: gridLine, type: 'dashed' as const } }
const axisLine = { lineStyle: { color: gridLine } }
const barStyle = { borderRadius: [4, 4, 0, 0] }
const legend = { top: 1, left: 5, icon: 'roundRect', itemWidth: 9, itemHeight: 9, textStyle: { color: text } }
const percentages = (value: number | null | undefined) => value == null ? null : +(value * 100).toFixed(3)
export const evaluationMotion = { animationDuration: 320, animationDurationUpdate: 280, animationEasingUpdate: 'cubicOut' } as const
const narrowModelLabels: EChartsOption['media'] = [
  { query: { maxWidth: 430 }, option: { xAxis: { axisLabel: { rotate: 38 } } } },
  { option: { xAxis: { axisLabel: { rotate: 0 } } } },
]

function categories(values: string[]) {
  return { type: 'category' as const, data: values, axisLabel: { ...axisLabel, interval: 0, rotate: values.length > 6 ? 20 : 0 }, axisLine, axisTick: { show: false } }
}

function scale(unit: string) {
  return { type: 'value' as const, axisLabel: { ...axisLabel, formatter: `{value}${unit}` }, splitLine }
}

function bars(labels: string[], unit = ''): EChartsOption {
  return {
    animationDuration: 400,
    color: chartColors,
    grid: { left: 12, right: 12, top: 36, bottom: 17, containLabel: true },
    xAxis: categories(labels), yAxis: scale(unit),
    tooltip: { ...tooltip, trigger: 'axis', axisPointer: { type: 'shadow' }, valueFormatter: (value) => `${value}${unit}` },
  }
}

function modelBar(row: EvaluationModel, value: number | null, secondary = false) {
  const color = modelColor(row.model)
  return {
    id: row.model.model_key,
    value: value ?? '-',
    itemStyle: { color, opacity: secondary ? .42 : 1, borderColor: color, borderWidth: secondary ? 1 : 0 },
  }
}

export function accuracyChart(rows: EvaluationModel[], metric: (row: EvaluationModel) => Accuracy | undefined): EChartsOption {
  return {
    ...bars(rows.map((row) => modelLabel(row.model)), '%'),
    ...evaluationMotion,
    media: narrowModelLabels,
    legend,
    series: [
      { id: 'recall', name: 'Recall', type: 'bar', barMaxWidth: 32, itemStyle: { ...barStyle, color: '#bac7d6' }, data: rows.map((row) => modelBar(row, percentages(metric(row)?.recall))) },
      { id: 'ndcg', name: 'NDCG', type: 'bar', barMaxWidth: 32, itemStyle: { ...barStyle, color: '#bac7d6', opacity: .42 }, data: rows.map((row) => modelBar(row, percentages(metric(row)?.ndcg), true)) },
    ],
  }
}

export function sizeAccuracyChart(rows: EvaluationModel[], metric: (row: EvaluationModel) => Accuracy | undefined, activeKey: string): EChartsOption {
  const middle = Math.max(0, ...rows.map(row => row.model.disk_fp16_mb ?? 0)) / 2
  const data = rows.flatMap((row) => {
    const size = row.model.disk_fp16_mb
    const recall = metric(row)?.recall
    if (size == null || recall == null) return []
    const key = row.model.model_key
    const active = key === activeKey
    return [{
      id: key, name: key, value: [size, +(recall * 100).toFixed(3)],
      symbolSize: active ? 13 : 9,
      itemStyle: { color: modelColor(row.model), borderWidth: active ? 1.5 : 0, borderColor: '#f4f3f2' },
      label: { show: active, formatter: modelLabel(row.model), position: size > middle ? 'left' as const : 'right' as const },
    }]
  })
  const names = new Map(rows.map(({ model }) => [model.model_key, modelLabel(model)]))
  return {
    ...evaluationMotion,
    grid: { left: 14, right: 32, top: 30, bottom: 37, containLabel: true },
    xAxis: { ...scale(''), name: 'FP16 包体 (MiB)', nameLocation: 'middle', nameGap: 29, nameTextStyle: { color: text } },
    yAxis: { ...scale('%'), scale: true },
    tooltip: { ...tooltip, trigger: 'item', formatter: params => {
      const item = Array.isArray(params) ? params[0] : params
      const [size, recall] = item.value as [number, number]
      return `${names.get(item.name) ?? item.name}\nFP16 ${size.toFixed(2)} MiB\nRecall ${recall.toFixed(2)}%`
    } },
    series: [{
      id: 'size-recall', type: 'scatter', data,
      label: { distance: 8, color: '#e2e6ee', fontSize: 11, fontWeight: 650 },
      emphasis: { scale: 1.3 },
    }],
  }
}

export function retentionChart(rows: EvaluationModel[]): EChartsOption {
  return {
    ...bars(rows.map(({ model }) => modelLabel(model)), '%'),
    ...evaluationMotion,
    media: narrowModelLabels,
    yAxis: { ...scale('%'), max: 100 },
    legend,
    series: [
      { id: 'edges', name: '边保留率', type: 'bar', barMaxWidth: 35, itemStyle: { ...barStyle, color: '#bac7d6' }, data: rows.map(row => modelBar(row, percentages(row.model.edge_preserve_ratio))) },
      { id: 'embeddings', name: '嵌入保留率', type: 'bar', barMaxWidth: 35, itemStyle: { ...barStyle, color: '#bac7d6', opacity: .42 }, data: rows.map(row => modelBar(row, percentages(row.model.emb_preserve_ratio), true)) },
    ],
  }
}

export function resourceChart(rows: EvaluationModel[], metric: (row: EvaluationModel) => number | null | undefined, unit: string): EChartsOption {
  return {
    ...bars(rows.map(({ model }) => modelLabel(model)), unit ? ` ${unit}` : ''),
    ...evaluationMotion,
    media: narrowModelLabels,
    grid: { left: 10, right: 12, top: 20, bottom: 16, containLabel: true },
    series: [{
      id: 'resource', type: 'bar', barMaxWidth: 45, itemStyle: barStyle,
      data: rows.map((row) => {
        const value = metric(row)
        return modelBar(row, value == null ? null : +value.toFixed(3))
      }),
    }],
  }
}

export function heatmap(data: Explanation): EChartsOption {
  const cells = data.initial_embeddings.flatMap((row, y) => row.values.map((value, x) => [x, y, value]))
  const bound = Math.max(0.000001, ...cells.map((cell) => Math.abs(cell[2])))
  return {
    animation: false,
    grid: { left: 10, right: 19, top: 12, bottom: 56, containLabel: true },
    xAxis: {
      type: 'category', data: Array.from({ length: data.embedding_dim }, (_, index) => index), name: '嵌入维度', nameLocation: 'middle', nameGap: 28, nameTextStyle: { color: text },
      axisLabel: { ...axisLabel, interval: Math.max(0, Math.floor(data.embedding_dim / 8) - 1) }, axisTick: { show: false }, axisLine,
    },
    yAxis: {
      type: 'category', inverse: true, axisLine, axisTick: { show: false },
      axisLabel: { ...axisLabel, width: 105, overflow: 'truncate' },
      data: data.initial_embeddings.map((row) => row.kind === 'user' ? `用户 ${row.index}` : row.title || String(row.movie_id)),
    },
    tooltip: { ...tooltip, position: 'top' },
    visualMap: {
      min: -bound, max: bound, calculable: false, orient: 'horizontal', bottom: 0, left: 'center',
      text: ['正值', '负值'], textStyle: { color: text }, precision: 3,
      inRange: { color: ['#9278ef', '#242a3a', '#8be0f1'] },
    },
    series: [{ name: '初始嵌入值', type: 'heatmap', data: cells, emphasis: { itemStyle: { borderColor: '#fff', borderWidth: 1 } } }],
  }
}

export function genreChart(models: ComparisonModel[], labels: string[]): EChartsOption {
  const counts = new Map<string, number>()
  for (const model of models) {
    for (const [genre, count] of Object.entries(model.genre_counts)) counts.set(genre, (counts.get(genre) || 0) + count)
  }
  const genres = [...counts].sort((a, b) => b[1] - a[1]).slice(0, 8).map(([genre]) => genre)
  return {
    ...bars(genres.map(genreLabel)),
    legend,
    yAxis: { ...scale(''), minInterval: 1 },
    series: models.map((model, index) => ({
      name: labels[index], type: 'bar', itemStyle: barStyle, barMaxWidth: 30,
      data: genres.map((genre) => model.genre_counts[genre] ?? 0),
    })),
  }
}
