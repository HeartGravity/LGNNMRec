import type { EChartsOption } from 'echarts'
import { use } from 'echarts/core'
import { BarChart, LineChart, PieChart } from 'echarts/charts'
import { DataZoomComponent, GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import type { GenreTaste, TasteProfile } from '../api/archive'
import { genreLabel } from '../catalog'

use([BarChart, LineChart, PieChart, DataZoomComponent, GridComponent, LegendComponent, TooltipComponent])

const ink = '#d0ced2'
const faded = '#aaa9b4'
const line = '#373a46'
const amber = '#ffb578'
const cyan = '#8be0f1'
const violet = '#bca9ff'
export const genreColors = [amber, violet, cyan, '#ed9b89', '#aa9be9', '#e7c995', '#97cdad', '#98acd9']
const tooltip = {
  renderMode: 'richText' as const,
  backgroundColor: '#1c1f29',
  borderColor: '#51416e',
  textStyle: { color: '#f4f3f2' },
  confine: true,
}
const axisLabel = { color: faded, fontSize: 11 }
const axisLine = { lineStyle: { color: line } }
const yAxis = { type: 'value' as const, minInterval: 1, axisLabel, splitLine: { lineStyle: { color: line, type: 'dashed' as const } } }
const grid = { left: 36, right: 12, top: 27, bottom: 34 }

export function genreRose(genres: GenreTaste[]): EChartsOption {
  return {
    animationDuration: 350,
    color: genreColors,
    tooltip: { ...tooltip, trigger: 'item', valueFormatter: value => `${value} 部` },
    series: [{
      type: 'pie', roseType: 'radius', radius: ['25%', '87%'], center: ['50%', '50%'],
      data: genres.slice(0, 8).map(entry => ({ name: genreLabel(entry.genre), value: entry.movie_count })),
      label: { show: false },
      labelLine: { show: false },
      itemStyle: { borderRadius: 3, borderWidth: 1, borderColor: '#14161D' },
    }],
  }
}

export function distribution(entries: [string, number][], color: string): EChartsOption {
  return {
    animationDuration: 300,
    animationDelay: index => Math.min(index, 6) * 12,
    grid,
    tooltip: { ...tooltip, trigger: 'axis', valueFormatter: value => `${value} 部` },
    xAxis: {
      type: 'category', data: entries.map(([label]) => label), axisLine,
      axisLabel: { ...axisLabel, rotate: entries.length > 7 ? 30 : 0, hideOverlap: true }, axisTick: { show: false },
    },
    yAxis: { ...yAxis, max: range => Math.ceil(range.max * 1.18) },
    series: [{
      type: 'bar', data: entries.map(([, value]) => value), barMaxWidth: 35,
      itemStyle: { color, borderRadius: [5, 5, 0, 0] },
      label: { show: true, position: 'top', color: ink, fontSize: 11, formatter: params => params.value ? String(params.value) : '' },
      labelLayout: { hideOverlap: true },
    }],
  }
}

export function activityChart(activity: TasteProfile['activity_timeline']): EChartsOption {
  const monthIndex = (value: string) => Number(value.slice(0, 4)) * 12 + Number(value.slice(5, 7)) - 1
  const byMonth = new Map(activity.map(entry => [monthIndex(entry.month), entry]))
  const first = monthIndex(activity[0].month)
  const last = monthIndex(activity[activity.length - 1].month)
  const months = Array.from({ length: last - first + 1 }, (_, index) => first + index)
  const labels = months.map(index => `${Math.floor(index / 12)}-${String(index % 12 + 1).padStart(2, '0')}`)
  const scroll = months.length > 12
  const sparse = activity.length <= 3
  return {
    animationDuration: 350,
    color: [amber, cyan],
    grid: { ...grid, top: 38, bottom: scroll ? 43 : 26 },
    tooltip: { ...tooltip, trigger: 'axis', valueFormatter: value => `${value} 次` },
    legend: { top: 0, textStyle: { color: faded }, itemWidth: 14, itemHeight: 7 },
    xAxis: { type: 'category', data: labels, boundaryGap: sparse, axisTick: { show: false }, axisLabel: { ...axisLabel, hideOverlap: true }, axisLine },
    yAxis: { ...yAxis, splitNumber: 3 },
    dataZoom: scroll ? [{
      type: 'slider', height: 15, bottom: 5,
      startValue: labels[labels.length - 12], endValue: labels.at(-1),
      borderColor: line, backgroundColor: '#181a22', fillerColor: '#574a79', textStyle: { color: ink },
    }] : undefined,
    series: [
      { name: '评分及观影反馈', type: 'line', data: months.map(month => byMonth.get(month)?.preference_count ?? 0),
        smooth: .24, showSymbol: true, showAllSymbol: sparse, symbol: 'emptyCircle', symbolSize: sparse ? 12 : 8,
        lineStyle: { width: 2.4 }, areaStyle: { opacity: .13 } },
      { name: '浏览', type: 'line', data: months.map(month => byMonth.get(month)?.view_count ?? 0),
        smooth: .24, showSymbol: true, showAllSymbol: sparse, symbol: 'diamond', symbolSize: sparse ? 8 : 6,
        lineStyle: { width: 2.4 }, areaStyle: { opacity: .09 } },
    ],
  }
}
