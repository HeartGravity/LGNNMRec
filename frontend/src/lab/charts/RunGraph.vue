<script setup lang="ts">
import { Graph, NodeEvent, type GraphData } from '@antv/g6'
import { Maximize2, Minus, Plus } from 'lucide-vue-next'
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { RunAnalysis } from '../runTypes'

const props = defineProps<{ analysis: RunAnalysis; active: number | null }>()
const emit = defineEmits<{ select: [number] }>()
const container = ref<HTMLDivElement>()
const error = ref(false)
let graph: Graph | undefined
let observer: ResizeObserver | undefined
let frame = 0
let drawing = false
let pending = false
let disposed = false

function dataFor(width: number, height: number): GraphData {
  const { context, fallback, layers, model, result } = props.analysis
  const narrow = width < 485
  const nodes: NonNullable<GraphData['nodes']> = []
  const edges: NonNullable<GraphData['edges']> = []
  const center = height * .42
  const cyan = '#8be0f1', violet = '#bca9ff', green = '#86dcbb', amber = '#f2c889'
  function node(id: string, x: number, y: number, label: string, color: string, focused = false) {
    nodes.push({ id, style: {
      x: x * width, y, size: focused ? 18 : 12, fill: focused ? color : '#222937', stroke: color,
      lineWidth: focused ? 2 : 1.5, labelText: label, labelFill: focused ? '#fff' : '#d4dbea',
      labelFontSize: narrow ? 10 : 11, labelOffsetY: 7, cursor: id.startsWith('film:') ? 'pointer' : 'default',
    } })
  }
  function edge(source: string, target: string, color: string, dashed = false, focused = false) {
    edges.push({ id: `${source}.${target}`, source, target, style: {
      stroke: color, opacity: focused ? 1 : .65, lineWidth: focused ? 2 : 1,
      lineDash: dashed ? [4, 4] : undefined, endArrow: true,
    } })
  }

  node('context', .10, center, context.indexed_user ? '索引用户' : context.comparable ? '种子影片' : '观影偏好', violet, true)
  if (model) {
    node('embedding', .29, center, context.indexed_user ? '缓存嵌入' : '分层聚合', cyan, true)
    edge('context', 'embedding', violet)
  }
  node('candidates', .49, center, fallback ? '热门候选' : '模型候选', fallback ? amber : cyan, true)
  edge(model ? 'embedding' : 'context', 'candidates', fallback ? amber : cyan, Boolean(fallback && model))
  node('rerank', .68, center, '偏好重排', green, true)
  edge('candidates', 'rerank', green)

  if (model && !context.indexed_user) {
    const seeds = [...new Map([...context.anchors, ...context.history].map(film => [film.movie_id, film])).values()].slice(0, 3)
    seeds.forEach((film, index) => {
      const id = `seed:${film.movie_id}`
      node(id, .095 + index * (narrow ? .145 : .12), 33, shortTitle(film.title, narrow ? 4 : 7), violet)
      edge(id, 'context', violet)
    })
    layers.forEach((layer, index) => {
      const id = `layer:${layer.layer}`
      node(id, .14 + index * .103, height - 38, `L${layer.layer}`, cyan)
      edge(id, 'embedding', cyan, true)
    })
  }

  const shown = result.items.slice(0, 5)
  const active = result.items.find(item => item.movie.movie_id === props.active)
  if (active && active.rank > 5) shown.push(active)
  shown.forEach((item, index) => {
    const id = `film:${item.movie.movie_id}`
    const selected = item.movie.movie_id === props.active
    const label = `#${item.rank} ${shortTitle(item.movie.title, narrow ? 3 : 7)}`
    node(id, .90, 42 + index * (height - 78) / Math.max(4, shown.length - 1), label, green, selected)
    edge('rerank', id, green, false, selected)
  })
  if (active?.related) {
    const related = active.related
    node('affinity', .66, height - 38, `${related.source === 'anchor' ? '锚点' : '历史'} ${related.similarity.toFixed(2)}`, violet)
    edge('affinity', `film:${active.movie.movie_id}`, violet, true, true)
  }
  return { nodes, edges }
}

function shortTitle(title: string, length: number) {
  const characters = Array.from(title)
  return characters.length > length ? `${characters.slice(0, length).join('')}…` : title
}

function queueDraw() {
  pending = true
  if (frame || drawing || disposed) return
  frame = requestAnimationFrame(async () => {
    frame = 0
    pending = false
    const element = container.value
    if (!element?.clientWidth || !element.clientHeight) return
    const { clientWidth: width, clientHeight: height } = element
    const data = dataFor(width, height)
    drawing = true
    try {
      if (!graph) {
        graph = new Graph({
          container: element, width, height, data, animation: false, zoomRange: [.45, 3.2],
          node: { style: { labelPlacement: 'bottom' } }, behaviors: ['drag-canvas', 'zoom-canvas'],
        })
        graph.on(NodeEvent.CLICK, (event) => {
          const id = 'target' in event && event.target && 'id' in event.target ? event.target.id : null
          if (typeof id === 'string' && id.startsWith('film:')) emit('select', Number(id.slice(5)))
        })
      } else {
        graph.setSize(width, height)
        graph.setData(data)
      }
      await graph.render()
      if (!disposed) error.value = false
    } catch {
      if (!disposed) error.value = true
    } finally {
      drawing = false
      if (pending) queueDraw()
    }
  })
}

watch(() => [props.analysis, props.active], queueDraw, { flush: 'post' })
onMounted(() => {
  observer = new ResizeObserver(queueDraw)
  if (container.value) observer.observe(container.value)
})
onBeforeUnmount(() => {
  disposed = true
  cancelAnimationFrame(frame)
  observer?.disconnect()
  graph?.destroy()
})
</script>

<template>
  <div class="training-graph lab-run-graph">
    <div ref="container" class="training-graph__canvas" role="img" aria-label="从推荐输入、用户嵌入和候选重排到最终影片的推理图"></div>
    <div v-if="!error" class="training-graph__tools" aria-label="推理图控制">
      <button type="button" aria-label="放大推理图" @click="graph?.zoomBy(1.2)"><Plus :size="15" aria-hidden="true" /></button>
      <button type="button" aria-label="缩小推理图" @click="graph?.zoomBy(.83)"><Minus :size="15" aria-hidden="true" /></button>
      <button type="button" aria-label="将推理图居中" @click="graph?.fitView()"><Maximize2 :size="15" aria-hidden="true" /></button>
    </div>
    <p v-if="error" class="lab-error" role="alert">推理图暂时无法渲染，影片证据可在下方查看。</p>
  </div>
</template>
