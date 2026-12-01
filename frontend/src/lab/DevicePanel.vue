<script setup lang="ts">
import { Cloud, Database, Smartphone } from 'lucide-vue-next'
import { computed, ref, shallowRef, watch } from 'vue'
import { api } from '../api/client'
import { useRequest } from '../composables/useRequest'
import BenchmarkRecords from './BenchmarkRecords.vue'
import { modelLabel, numberWithUnit } from './format'
import type { BenchmarkLog, BenchmarkLogs, BenchmarkSource, RuntimeModel } from './types'

const modelFilter = ref('')
const serverSource = ref<Exclude<BenchmarkSource, 'mobile_edge'>>('server_offline')
const device = ref('')
const protocol = ref('')
const serverPage = ref(1)
const mobilePage = ref(1)
const models = useRequest(() => 'benchmark-models', signal => api<RuntimeModel[]>('/models', { signal }))
function fetchLogs(source: () => BenchmarkSource, page: () => number) {
  return useRequest(() => [source(), modelFilter.value, device.value, protocol.value, page()], signal =>
    api<BenchmarkLogs>('/evaluation/benchmarks', { signal, params: {
      source: source(), model_key: modelFilter.value, device: device.value, protocol: protocol.value, page: page(), page_size: 8,
    } }))
}
const server = fetchLogs(() => serverSource.value, () => serverPage.value)
const mobile = fetchLogs(() => 'mobile_edge', () => mobilePage.value)
watch([modelFilter, device, protocol], () => { serverPage.value = 1; mobilePage.value = 1 }, { flush: 'sync' })
watch(serverSource, () => { serverPage.value = 1 }, { flush: 'sync' })
watch(modelFilter, () => { device.value = ''; protocol.value = '' }, { flush: 'sync' })
const devices = computed(() => [...new Set([device.value, ...(server.data.value?.devices ?? []), ...(mobile.data.value?.devices ?? [])])].filter(Boolean).sort())
const protocols = computed(() => [...new Set([protocol.value, ...(server.data.value?.protocols ?? []), ...(mobile.data.value?.protocols ?? [])])].filter(Boolean).sort())
const modelLabels = computed(() => Object.fromEntries(models.data.value?.map(row => [row.model_key, modelLabel(row)]) ?? []))
const latestServer = shallowRef<BenchmarkLog>()
const latestMobile = shallowRef<BenchmarkLog>()
watch(server.data, value => { if (value?.page === 1) latestServer.value = value.items[0] })
watch(mobile.data, value => { if (value?.page === 1) latestMobile.value = value.items[0] })
watch([modelFilter, device, protocol], () => { latestServer.value = undefined; latestMobile.value = undefined }, { flush: 'sync' })
watch(serverSource, () => { latestServer.value = undefined }, { flush: 'sync' })
const latest = computed(() => [
  { label: '云端最新日志延迟', icon: Cloud, log: latestServer.value, loading: server.loading.value },
  { label: '端侧最新日志延迟', icon: Smartphone, log: latestMobile.value, loading: mobile.loading.value },
])
</script>

<template>
  <section class="lab-section" aria-labelledby="devices-title">
    <div class="lab-section-head">
      <div><h2 id="devices-title">云端与端侧实测</h2><p>读取 benchmark_logs 中的实测记录。比较延迟时请对应模型、测量协议与 Top-K。</p></div>
      <div class="lab-settings lab-device-settings">
        <label>模型<select v-model="modelFilter" aria-label="模型"><option value="">全部模型</option><option v-for="row in models.data.value" :key="row.model_key" :value="row.model_key">{{ modelLabel(row) }}</option></select></label>
        <label>云端来源<select v-model="serverSource" aria-label="云端来源"><option value="server_offline">服务端离线</option><option value="server_realtime">服务端实时</option></select></label>
        <label>设备<select v-model="device" aria-label="设备"><option value="">全部设备</option><option v-for="name in devices" :key="name" :value="name">{{ name }}</option></select></label>
        <label>测量协议<select v-model="protocol" aria-label="测量协议"><option value="">全部协议</option><option v-for="name in protocols" :key="name" :value="name">{{ name }}</option></select></label>
      </div>
    </div>
    <p v-if="models.error.value" class="lab-error" role="alert">模型筛选加载失败。 <button class="text-button" @click="models.retry">重试</button></p>
    <div class="lab-device-overview">
      <article v-for="row in latest" :key="row.label" class="lab-kpi">
        <component :is="row.icon" :size="18" aria-hidden="true" /><span>{{ row.label }}</span>
        <template v-if="row.log">
          <strong>{{ numberWithUnit(row.log.inference_latency_ms, 'ms') }}</strong>
          <small>{{ modelLabels[row.log.model_key] || row.log.model_key }} · {{ row.log.device_name }} · {{ row.log.protocol || '协议未记录' }}</small>
        </template>
        <template v-else><strong>—</strong><small>{{ row.loading ? '正在读取实测' : '当前暂无可显示的日志延迟' }}</small></template>
      </article>
    </div>
    <div class="lab-device-grid">
      <BenchmarkRecords name="云端实测" :data="server.data.value" :loading="server.loading.value" :error="server.error.value"
        empty="当前筛选下暂无云端实测。" :model-labels="modelLabels" :page="serverPage" @page="serverPage = $event" @retry="server.retry" />
      <BenchmarkRecords name="端侧实测" :data="mobile.data.value" :loading="mobile.loading.value" :error="mobile.error.value"
        empty="当前筛选下暂无端侧实测。" :model-labels="modelLabels" :page="mobilePage" @page="mobilePage = $event" @retry="mobile.retry" />
    </div>
    <p class="lab-note lab-device-note"><Database :size="15" aria-hidden="true" /> 日志延迟来自原始记录。P50 与 P95 仅展示已保存的排序分位统计。</p>
  </section>
</template>
