<script setup lang="ts">
import { Clapperboard, Database, FlaskConical } from 'lucide-vue-next'
import { defineAsyncComponent, onBeforeUnmount, onMounted, ref } from 'vue'
import { accountContext, restoreSession, sessionApi } from '../api/session'
import SiteHeader from '../components/SiteHeader.vue'
import { useRequest } from '../composables/useRequest'
import type { RunDetail } from './runTypes'

const CurvePanel = defineAsyncComponent(() => import('./CurvePanel.vue'))
const BenchmarkPanel = defineAsyncComponent(() => import('./BenchmarkPanel.vue'))
const RunRecordsPanel = defineAsyncComponent(() => import('./RunRecordsPanel.vue'))
const RunComparePanel = defineAsyncComponent(() => import('./RunComparePanel.vue'))
const GraphPanel = defineAsyncComponent(() => import('./GraphPanel.vue'))
const DevicePanel = defineAsyncComponent(() => import('./DevicePanel.vue'))
const panels = [
  { id: 'evaluation', title: '压缩曲线' },
  { id: 'records', title: '推理记录' },
  { id: 'inference', title: '在线对比' },
  { id: 'explanation', title: '图与嵌入' },
  { id: 'devices', title: '云端与端侧' },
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
const portal = import.meta.env.BASE_URL
const runId = ref(query.get('run') ?? '')
const run = useRequest(
  () => [accountContext.value, runId.value],
  signal => accountContext.value && runId.value
    ? sessionApi<RunDetail>(`/me/recommendation-runs/${encodeURIComponent(runId.value)}`, { signal }) : Promise.resolve(null),
)
function showSection() {
  const previous = active.value
  active.value = current()
  runId.value = new URLSearchParams(location.search).get('run') ?? ''
  visited.value = new Set([...visited.value, active.value])
  if (previous !== active.value) window.scrollTo({ top: 0 })
}

function openRun(id: string, panel: 'records' | 'inference', replace = false) {
  if (runId.value === id && active.value === panel) return
  const url = new URL(location.href)
  url.searchParams.set('run', id)
  url.hash = panel
  if (replace) history.replaceState(history.state, '', url)
  else history.pushState(history.state, '', url)
  showSection()
}

onMounted(() => {
  window.addEventListener('hashchange', showSection)
  window.addEventListener('popstate', showSection)
  void restoreSession()
})
onBeforeUnmount(() => {
  window.removeEventListener('hashchange', showSection)
  window.removeEventListener('popstate', showSection)
})
</script>

<template>
  <SiteHeader nav-label="实验室导航" :portal-href="portal">
    <a v-for="item in panels" :key="item.id" class="lab-nav-link" :href="'#' + item.id" :aria-current="active === item.id ? 'page' : undefined">
      {{ item.title }}
    </a>
    <template #actions>
      <a class="header-icon" :href="portal" aria-label="电影门户" title="电影门户">
        <Clapperboard :size="20" aria-hidden="true" />
      </a>
    </template>
  </SiteHeader>

  <main class="lab-frame lab-main" :class="{ 'lab-main--compact': active === 'evaluation' || active === 'records' || active === 'inference' }">
    <div class="lab-heading">
      <div class="lab-heading__copy">
        <span class="lab-heading__mark"><FlaskConical :size="25" :stroke-width="1.8" aria-hidden="true" /></span>
        <div><h1>算法实验室</h1><p>{{ active === 'evaluation' ? '对比剪枝收益与排序精度。' : '查看剪枝收益、推荐差异和实测记录。' }}</p></div>
      </div>
      <span class="lab-dataset"><Database :size="15" aria-hidden="true" /> MovieLens-20M</span>
    </div>
    <div v-if="visited.has('evaluation')" v-show="active === 'evaluation'">
      <BenchmarkPanel><CurvePanel /></BenchmarkPanel>
    </div>
    <RunRecordsPanel v-if="visited.has('records')" v-show="active === 'records'" :active="active === 'records'"
      :run-id="runId" :record="run.data.value" :loading="run.loading.value" :error="run.error.value"
      @select="openRun($event, 'records')" @select-default="openRun($event, 'records', true)" @compare="openRun($event, 'inference')" @retry="run.retry" />
    <RunComparePanel v-if="visited.has('inference')" v-show="active === 'inference'"
      :run-id="runId" :record="run.data.value" :loading="run.loading.value" :error="run.error.value" @retry="run.retry" />
    <GraphPanel v-if="visited.has('explanation')" v-show="active === 'explanation'" />
    <DevicePanel v-if="visited.has('devices')" v-show="active === 'devices'" />
  </main>
</template>
