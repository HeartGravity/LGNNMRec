<script setup lang="ts">
import { AlertCircle, Film } from 'lucide-vue-next'
import { ElButton } from 'element-plus'

withDefaults(defineProps<{ loading?: boolean; error?: string; empty?: string; grid?: boolean }>(), {
  loading: false,
  error: '',
  empty: '暂无内容',
  grid: false,
})
defineEmits<{ retry: [] }>()
</script>

<template>
  <div v-if="loading && grid" class="movie-grid" aria-busy="true" aria-label="正在加载">
    <div v-for="index in 6" :key="index" class="skeleton-card"><div></div><span></span></div>
  </div>
  <div v-else class="request-state" :role="error ? 'alert' : 'status'">
    <span v-if="loading" class="loading-indicator" aria-hidden="true"></span>
    <AlertCircle v-else-if="error" :size="24" />
    <Film v-else :size="26" :stroke-width="1.5" />
    <p>{{ loading ? '正在加载…' : error || empty }}</p>
    <ElButton v-if="error" @click="$emit('retry')">重新加载</ElButton>
    <slot />
  </div>
</template>
