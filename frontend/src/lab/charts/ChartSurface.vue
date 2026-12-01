<script setup lang="ts">
import { init, use, type EChartsType } from 'echarts/core'
import { BarChart, HeatmapChart, ScatterChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent, VisualMapComponent } from 'echarts/components'
import { LabelLayout } from 'echarts/features'
import { CanvasRenderer } from 'echarts/renderers'
import type { EChartsOption } from 'echarts'
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'

use([BarChart, HeatmapChart, ScatterChart, GridComponent, LegendComponent, TooltipComponent, VisualMapComponent, LabelLayout, CanvasRenderer])

const props = defineProps<{ option: EChartsOption; label: string; height?: number }>()
const emit = defineEmits<{ point: [string] }>()
const container = ref<HTMLDivElement>()
let chart: EChartsType | undefined
let resize: ResizeObserver | undefined
const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)')

function render() {
  const option = reducedMotion.matches ? { ...props.option, animation: false } : props.option
  chart?.setOption(option, { notMerge: true })
}

onMounted(() => {
  const element = container.value
  if (!element) return
  resize = new ResizeObserver(() => {
    if (!element.clientWidth || !element.clientHeight) return
    if (chart) chart.resize()
    else {
      chart = init(element)
      chart.on('click', event => { if (event.name) emit('point', event.name) })
      render()
    }
  })
  resize.observe(element)
  reducedMotion.addEventListener('change', render)
})
watch(() => props.option, render)
onBeforeUnmount(() => {
  reducedMotion.removeEventListener('change', render)
  resize?.disconnect()
  chart?.dispose()
})
</script>

<template>
  <div ref="container" class="lab-chart" :style="{ height: `${height ?? 280}px` }" role="img" :aria-label="label"></div>
</template>
