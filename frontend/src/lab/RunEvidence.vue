<script setup lang="ts">
import { computed } from 'vue'
import type { RunAnalysis } from './runTypes'

const props = defineProps<{ analysis: RunAnalysis; movieId: number | null }>()
const movie = computed(() => props.analysis.result.items.find(item => item.movie.movie_id === props.movieId))
const candidate = computed(() => props.analysis.candidates.find(item => item.movie_id === props.movieId))
const score = computed(() => props.movieId == null ? undefined : props.analysis.scores[props.movieId])
const adjustments = computed(() => score.value ? [
  { label: '题材', value: score.value.genre_bonus }, { label: '年代', value: score.value.era_bonus },
  { label: '片长', value: score.value.runtime_bonus }, { label: '探索度', value: score.value.exploration_adjustment },
  { label: '锚点相似度', value: score.value.anchor_bonus },
].filter(item => item.value !== 0) : [])
</script>

<template>
  <div v-if="movie && score" class="lab-run-evidence">
    <div class="lab-run-evidence__head">
      <strong>{{ movie.movie.title }}</strong>
      <span v-if="score.popular_reserve">热门补位</span>
      <span v-else-if="movie.baseline_fill">偏好条件外补位</span>
    </div>
    <dl class="lab-run-facts">
      <div><dt>候选位次 → 片单名次</dt><dd>#{{ score.candidate_rank }} → #{{ movie.rank }}</dd></div>
      <div><dt>{{ analysis.fallback || score.popular_reserve ? '热度候选分' : '模型候选分' }}</dt><dd>{{ movie.score.toFixed(4) }}</dd></div>
      <div><dt>候选名次基分</dt><dd>{{ score.rank_prior.toFixed(3) }}</dd></div>
      <div><dt>偏好重排分</dt><dd>{{ score.rerank_score.toFixed(3) }}</dd></div>
    </dl>
    <div v-if="adjustments.length" class="lab-run-tags" aria-label="偏好重排调整">
      <span v-for="item in adjustments" :key="item.label">{{ item.label }} {{ item.value > 0 ? '+' : '' }}{{ item.value.toFixed(3) }}</span>
    </div>
    <p v-if="movie.related">最相似{{ movie.related.source === 'anchor' ? '锚点' : '历史影片' }}《{{ movie.related.title }}》 · 余弦相似度 {{ movie.related.similarity.toFixed(3) }}</p>
  </div>
  <div v-else class="lab-run-evidence lab-run-evidence--empty">
    <p v-if="candidate">这部影片进入本次候选池，候选分为 {{ candidate.score.toFixed(4) }}，最终排在 Top 20 之外。</p>
    <p v-else>{{ movieId == null ? '选择一部影片以查看排序证据。' : '这部影片未进入本次候选池。' }}</p>
  </div>
</template>
