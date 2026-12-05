<script setup lang="ts">
import { Pause, Play } from 'lucide-vue-next'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import type { DailyMovie } from '../api/daily'
import RecommendationStillsLane from './RecommendationStillsLane.vue'

const props = defineProps<{ items: DailyMovie[]; showHits: boolean; loading: boolean }>()
defineEmits<{ dismiss: [number] }>()
const motion = matchMedia('(prefers-reduced-motion: reduce)')
const reduced = ref(motion.matches)
const paused = ref(false)
const rows = computed(() => [
  { start: 11, items: props.items.filter(item => item.rank <= 15) },
  { start: 16, items: props.items.filter(item => item.rank > 15) },
].filter(row => row.items.length))

function syncMotion() { reduced.value = motion.matches }
onMounted(() => motion.addEventListener('change', syncMotion))
onBeforeUnmount(() => motion.removeEventListener('change', syncMotion))
</script>

<template>
  <section class="daily-stills" aria-labelledby="daily-stills-title" :aria-busy="loading">
    <header class="recommendation-results-head daily-stills__head">
      <h2 id="daily-stills-title">其他推荐</h2>
      <div class="daily-stills__controls">
        <span>Top {{ items[0]?.rank }}–{{ items.at(-1)?.rank }}</span>
        <button v-if="!reduced && rows.some(row => row.items.length > 1)" type="button" class="daily-icon-button"
          :aria-label="paused ? '播放剧照轮播' : '暂停剧照轮播'"
          :aria-controls="rows.map(row => `daily-stills-${row.start}`).join(' ')" @click="paused = !paused">
          <Play v-if="paused" :size="16" aria-hidden="true" /><Pause v-else :size="16" aria-hidden="true" />
        </button>
      </div>
    </header>
    <div class="daily-stills__lanes">
      <RecommendationStillsLane v-for="row in rows" :id="`daily-stills-${row.start}`" :key="row.start"
        :items="row.items" :show-hits="showHits" :reduced="reduced" :paused="paused" :staggered="row.start === 16"
        @dismiss="$emit('dismiss', $event)" />
    </div>
  </section>
</template>
