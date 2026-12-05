<script setup lang="ts">
import { init, use, type EChartsType } from 'echarts/core'
import { BarChart, HeatmapChart, ScatterChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent, VisualMapComponent } from 'echarts/components'
import { LabelLayout } from 'echarts/features'
import { CanvasRenderer } from 'echarts/renderers'
import type { EChartsOption } from 'echarts'
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'

use([BarChart, HeatmapChart, ScatterChart, GridComponent, LegendComponent, TooltipComponent, VisualMapComponent, LabelLayout, CanvasRenderer])

const props = defineProps<{
  option: EChartsOption; label: string; height?: number; defer?: boolean; animateUpdates?: boolean; previewPoints?: boolean
}>()
const emit = defineEmits<{ point: [string]; 'point-preview': [string | null] }>()
const container = ref<HTMLDivElement>()
let chart: EChartsType | undefined
let resize: ResizeObserver | undefined
let intersection: IntersectionObserver | undefined
let inView = !props.defer
const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)')

function render() {
  const option = { ...props.option, animation: !reducedMotion.matches && (props.option.animation ?? true) }
  chart?.setOption(option, { notMerge: !props.animateUpdates })
}

onMounted(() => {
  const element = container.value
  if (!element) return
  const draw = () => {
    if (!inView || !element.clientWidth || !element.clientHeight) return
    if (chart) chart.resize()
    else {
      chart = init(element)
      chart.on('click', event => { if (event.name) emit('point', event.name) })
      if (props.previewPoints) {
        chart.on('mouseover', 'series', event => { if (event.name) emit('point-preview', event.name) })
        chart.on('mouseout', 'series', () => emit('point-preview', null))
        chart.on('globalout', () => emit('point-preview', null))
      }
      render()
    }
  }
  if (props.defer) {
    intersection = new IntersectionObserver(([entry]) => {
      if (!entry?.isIntersecting) return
      inView = true
      intersection?.disconnect()
      draw()
    })
    intersection.observe(element)
  }
  resize = new ResizeObserver(draw)
  resize.observe(element)
  reducedMotion.addEventListener('change', render)
})
watch(() => props.option, render)
onBeforeUnmount(() => {
  reducedMotion.removeEventListener('change', render)
  resize?.disconnect()
  intersection?.disconnect()
  chart?.dispose()
})
</script>

<template>
  <div ref="container" class="lab-chart" :style="{ height: `${height ?? 280}px` }" role="img" :aria-label="label"></div>
</template>
