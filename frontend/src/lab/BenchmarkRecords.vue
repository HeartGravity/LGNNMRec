<script setup lang="ts">
import { formatDate } from '../catalog'
import RequestState from '../components/RequestState.vue'
import { number, numberWithUnit, percent } from './format'
import type { BenchmarkLogs } from './types'

defineProps<{
  name: string; data: BenchmarkLogs | null; loading: boolean; error: string; empty: string;
  page: number; modelLabels: Record<string, string>
}>()
defineEmits<{ retry: []; page: [number] }>()
</script>

<template>
  <article class="lab-card lab-device-card">
    <div class="lab-card__header"><h3>{{ name }}</h3><span v-if="data" class="lab-badge lab-badge--neutral">{{ data.total }} 条记录</span></div>
    <template v-if="data?.items.length">
      <div class="lab-table-scroll" tabindex="0" role="region" :aria-label="`${name}明细`">
        <table class="lab-table lab-device-table">
          <thead><tr><th scope="col">模型 / 设备</th><th scope="col">日志延迟</th><th scope="col">P50 / P95</th><th scope="col">冷加载</th><th scope="col">峰值 RSS</th><th scope="col">Top-20 Jaccard</th></tr></thead>
          <tbody>
            <tr v-for="entry in data.items" :key="entry.log_id">
              <th scope="row">{{ modelLabels[entry.model_key] || entry.model_key }}<small>{{ entry.device_name }} · {{ formatDate(entry.created_at) }}</small>
                <small>{{ entry.protocol || '协议未记录' }}<template v-if="entry.split"> · {{ entry.split === 'valid' ? 'valMat 留出' : 'tstMat 选模' }}</template></small>
              </th>
              <td>{{ numberWithUnit(entry.inference_latency_ms, 'ms') }}</td>
              <td>{{ entry.ranking ? `${number(entry.ranking.p50_ms)} / ${numberWithUnit(entry.ranking.p95_ms, 'ms')}` : '—' }}
                <small v-if="entry.ranking">Top-{{ entry.ranking.top_k }} · {{ entry.ranking.samples }} 样本</small>
              </td>
              <td>{{ numberWithUnit(entry.cold_load_ms, 'ms') }}</td><td>{{ numberWithUnit(entry.peak_rss_mb, 'MiB') }}</td><td>{{ percent(entry.top20_jaccard) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-if="data.total > data.page_size" class="lab-pills lab-device-pagination" :aria-label="`${name}分页`">
        <button type="button" :disabled="page <= 1" @click="$emit('page', page - 1)">上一页</button>
        <span>{{ page }} / {{ Math.ceil(data.total / data.page_size) }}</span>
        <button type="button" :disabled="page * data.page_size >= data.total" @click="$emit('page', page + 1)">下一页</button>
      </div>
    </template>
    <RequestState v-else :loading="loading" :error="error" :empty="empty" @retry="$emit('retry')" />
  </article>
</template>
