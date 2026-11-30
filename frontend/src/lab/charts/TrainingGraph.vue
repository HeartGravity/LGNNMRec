<script setup lang="ts">
import { Graph, NodeEvent, type GraphData } from '@antv/g6'
import { Maximize2, Minus, Plus } from 'lucide-vue-next'
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { TrainingEdge } from '../types'

const props = defineProps<{ edges: TrainingEdge[]; active: number | null }>()
const emit = defineEmits<{ select: [movieId: number] }>()
const container = ref<HTMLDivElement>()
const error = ref('')
let graph: Graph | undefined
let watcher: ResizeObserver | undefined
let frame = 0

function makeData(width: number, height: number): GraphData {
  const nodes: NonNullable<GraphData['nodes']> = [{
    id: 'user',
    style: { x: width / 2, y: height / 2, size: 30, fill: '#60e4bb', stroke: '#92f0d4', lineWidth: 2, labelText: '用户' },
  }]
  const edges: NonNullable<GraphData['edges']> = []
  const twoRings = props.edges.length > 17
  const nInner = twoRings ? Math.ceil(props.edges.length / 3) : 0
  const maximum = Math.max(0.000001, ...props.edges.map((edge) => Math.max(Math.abs(edge.movie_to_user_weight), Math.abs(edge.user_to_movie_weight))))
  props.edges.forEach((edge, index) => {
    const id = String(edge.movie.movie_id)
    const inner = index < nInner
    const order = inner ? index : index - nInner
    const count = inner ? nInner : props.edges.length - nInner
    const angle = 2 * Math.PI * order / count - Math.PI / 2 + (inner ? 0.17 : 0)
    const factor = inner ? .62 : 1
    const selected = props.active === edge.movie.movie_id
    const strength = Math.max(Math.abs(edge.movie_to_user_weight), Math.abs(edge.user_to_movie_weight))
    const color = edge.retained ? '#54bd9f' : '#809098'
    nodes.push({
      id,
      style: {
        x: width / 2 + Math.cos(angle) * Math.max(0, width / 2 - 31) * factor,
        y: height / 2 + Math.sin(angle) * Math.max(0, height / 2 - 29) * factor,
        size: selected ? 21 : 13, fill: selected ? '#f5f7f3' : color, stroke: selected ? '#60e4bb' : '#192124',
        lineWidth: 2, cursor: 'pointer',
      },
    })
    edges.push({
      id: `edge-${id}`, source: 'user', target: id,
      style: {
        stroke: selected ? '#d9ffee' : color, opacity: selected ? 1 : edge.retained ? .76 : .5,
        lineWidth: selected ? 2.75 : edge.retained ? 1 + 2 * strength / maximum : 1,
        lineDash: edge.retained ? undefined : [4, 4],
      },
    })
  })
  return { nodes, edges }
}

function queueDraw() {
  if (frame) cancelAnimationFrame(frame)
  frame = requestAnimationFrame(async () => {
    const element = container.value
    if (!element?.clientWidth || !element.clientHeight) return
    const width = element.clientWidth
    const height = element.clientHeight
    const data = makeData(width, height)
    error.value = ''
    try {
      if (!graph) {
        graph = new Graph({
          container: element, width, height, data, animation: false, zoomRange: [0.45, 4],
          node: { style: { labelFill: '#d7eee8', labelFontSize: 12, labelPlacement: 'bottom' } },
          behaviors: ['drag-canvas', 'zoom-canvas'],
        })
        graph.on(NodeEvent.CLICK, (event) => {
          const target = 'target' in event ? event.target : null
          if (!target || !('id' in target)) return
          const id = Number(target.id)
          if (Number.isInteger(id) && id > 0) emit('select', id)
        })
      } else {
        graph.setSize(width, height)
        graph.setData(data)
      }
      await graph.render()
    } catch {
      if (container.value) error.value = '图形暂时无法渲染。可通过下方选择器查看同一批训练边。'
    }
  })
}

watch(() => [props.edges, props.active], queueDraw, { flush: 'post' })
onMounted(() => {
  if (container.value) {
    watcher = new ResizeObserver(queueDraw)
    watcher.observe(container.value)
  }
})
onBeforeUnmount(() => {
  cancelAnimationFrame(frame)
  watcher?.disconnect()
  graph?.destroy()
  graph = undefined
})
</script>

<template>
  <div class="training-graph">
    <div ref="container" class="training-graph__canvas" role="img" aria-label="电影与用户的训练边图，实线为保留边，虚线为剪除边"></div>
    <div v-if="!error" class="training-graph__tools" aria-label="图形视图控制">
      <button type="button" title="放大图形" aria-label="放大图形" @click="graph?.zoomBy(1.2)"><Plus :size="16" /></button>
      <button type="button" title="缩小图形" aria-label="缩小图形" @click="graph?.zoomBy(1 / 1.2)"><Minus :size="16" /></button>
      <button type="button" title="图形居中" aria-label="图形居中" @click="graph?.fitView()"><Maximize2 :size="15" /></button>
    </div>
    <p v-if="error" class="lab-error" role="alert">{{ error }}</p>
  </div>
</template>
