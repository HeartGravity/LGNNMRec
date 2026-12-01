<script setup lang="ts">
import { ChartNoAxesCombined, Clapperboard, Database, FlaskConical, Network, Split, Smartphone } from 'lucide-vue-next'
import { defineAsyncComponent, onBeforeUnmount, ref } from 'vue'
import BrandMark from '../components/BrandMark.vue'

const CurvePanel = defineAsyncComponent(() => import('./CurvePanel.vue'))
const BenchmarkPanel = defineAsyncComponent(() => import('./BenchmarkPanel.vue'))
const InferencePanel = defineAsyncComponent(() => import('./InferencePanel.vue'))
const GraphPanel = defineAsyncComponent(() => import('./GraphPanel.vue'))
const DevicePanel = defineAsyncComponent(() => import('./DevicePanel.vue'))
const panels = [
  { id: 'evaluation', title: '压缩曲线', icon: ChartNoAxesCombined },
  { id: 'inference', title: '在线 A/B', icon: Split },
  { id: 'explanation', title: '图与嵌入', icon: Network },
  { id: 'devices', title: '云端与端侧', icon: Smartphone },
] as const
type Panel = typeof panels[number]['id']
const query = new URLSearchParams(location.search)
if (location.hash === '#inference' && query.get('view') === 'graph') {
  query.delete('view')
  history.replaceState(history.state, '', location.pathname + (query.size ? '?' + query : '') + '#explanation')
}
function current(): Panel {
  return panels.find(item => location.hash === '#' + item.id)?.id ?? 'evaluation'
}
const active = ref(current())
const visited = ref(new Set<Panel>([active.value]))
const reportOpened = ref(false)
const portal = import.meta.env.BASE_URL
function showSection() {
  active.value = current()
  visited.value = new Set([...visited.value, active.value])
  window.scrollTo({ top: 0 })
}
function showReport(event: Event) {
  if ((event.target as HTMLDetailsElement).open) reportOpened.value = true
}
window.addEventListener('hashchange', showSection)
onBeforeUnmount(() => window.removeEventListener('hashchange', showSection))
</script>

<template>
  <header class="lab-header glass-header">
    <div class="lab-frame lab-header__inner">
      <a class="wordmark" :href="portal" aria-label="LGNNMRec 电影门户">
        <BrandMark /><span>LGNN<span class="wordmark-accent">MRec</span></span>
      </a>
      <nav class="lab-nav" aria-label="实验室导航">
        <a v-for="item in panels" :key="item.id" :href="'#' + item.id" :aria-current="active === item.id ? 'page' : undefined">
          <component :is="item.icon" :size="16" aria-hidden="true" /> {{ item.title }}
        </a>
      </nav>
      <a class="lab-portal-link button-subtle" :href="portal"><Clapperboard :size="16" aria-hidden="true" /> 电影门户</a>
    </div>
  </header>

  <main class="lab-frame lab-main">
    <div class="lab-heading">
      <div class="lab-heading__copy">
        <span class="lab-heading__mark"><FlaskConical :size="25" :stroke-width="1.8" aria-hidden="true" /></span>
        <div><h1>算法实验室</h1><p>查看剪枝收益、推荐差异和实测记录。</p></div>
      </div>
      <span class="lab-dataset"><Database :size="15" aria-hidden="true" /> MovieLens-20M</span>
    </div>
    <div v-if="visited.has('evaluation')" v-show="active === 'evaluation'">
      <CurvePanel />
      <details class="lab-card lab-full-report" @toggle="showReport">
        <summary>展开完整模型测评</summary>
        <BenchmarkPanel v-if="reportOpened" />
      </details>
    </div>
    <InferencePanel v-if="visited.has('inference')" v-show="active === 'inference'" />
    <GraphPanel v-if="visited.has('explanation')" v-show="active === 'explanation'" />
    <DevicePanel v-if="visited.has('devices')" v-show="active === 'devices'" />
  </main>
</template>
