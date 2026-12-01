<script setup lang="ts">
import { Network } from 'lucide-vue-next'
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api/client'
import { activeModel, engineLabel, loadModels, modelsError, modelsLoading, onlineModels } from '../api/models'
import type { Persona } from '../api/types'
import { useRequest } from '../composables/useRequest'
import type { Explanation, TrainingEdge } from '../lab/types'
import { movieLocation } from '../movieLocation'
import { labUrl } from '../router'
import PosterImage from './PosterImage.vue'
import RequestState from './RequestState.vue'

const props = defineProps<{ persona: Persona }>()
const route = useRoute()
const model = computed(() => {
  const selected = activeModel.value
  if (selected?.stage === 'student') return selected
  return onlineModels.value.find(item => item.is_default && item.stage === 'student')
    ?? onlineModels.value.find(item => item.stage === 'student')
})
const summary = useRequest(() => [props.persona.user_idx, model.value?.model_key], signal => model.value
  ? api<Explanation>('/evaluation/explanation', { signal, params: {
      user_idx: props.persona.user_idx, model_key: model.value.model_key, history_limit: 100, include_embeddings: false,
    } })
  : Promise.resolve(null))
const lab = computed(() => model.value
  ? `${labUrl}?user_idx=${props.persona.user_idx}&model_key=${encodeURIComponent(model.value.model_key)}#explanation`
  : '')
function weight(edge: TrainingEdge) {
  return Math.max(Math.abs(edge.movie_to_user_weight), Math.abs(edge.user_to_movie_weight))
}
function edgeStats(edges: TrainingEdge[]) {
  const count = edges.length
  const average = count ? edges.reduce((total, edge) => total + edge.rating, 0) / count : null
  return { count, average, lowScores: edges.filter(edge => edge.rating <= 2).length, edges: edges.slice(0, 3) }
}
const groups = computed(() => {
  const edges = summary.data.value?.edges ?? []
  const retained = edges.filter(edge => edge.retained).sort((a, b) => weight(b) - weight(a))
  const removed = edges.filter(edge => !edge.retained)
  return [
    { title: '保留的高权重交互', style: 'retained', ...edgeStats(retained) },
    { title: '被剪除的交互', style: 'pruned', ...edgeStats(removed) },
  ]
})
</script>

<template>
  <section class="archive-pruning surface" aria-labelledby="archive-pruning-title">
    <header class="archive-section-header">
      <div>
        <h3 id="archive-pruning-title"><Network :size="19" aria-hidden="true" /> LightGNN 剪枝视角</h3>
        <p v-if="summary.data.value && model" class="muted">
          {{ engineLabel(model) }} · 最近 {{ summary.data.value.edges.length }} / {{ summary.data.value.train_interaction_count }} 条 MovieLens 训练交互
        </p>
      </div>
      <a v-if="lab" :href="lab" class="button-subtle">查看交互子图</a>
    </header>
    <p v-if="summary.data.value?.edges.length" class="archive-pruning__note">以剪枝模型的双向图权重标记保留状态。保留示例按最大绝对边权排序，剪除示例按评分时间选取。</p>
    <div v-if="summary.data.value?.edges.length" class="archive-pruning__grid">
      <article v-for="group in groups" :key="group.style" :class="`archive-edges archive-edges--${group.style}`">
        <h4>{{ group.title }} <span>{{ group.count }}</span></h4>
        <p v-if="group.average != null" class="archive-edges__stats">MovieLens 均分 {{ group.average.toFixed(2) }} · ≤ 2 星 {{ group.lowScores }} 部</p>
        <ul v-if="group.edges.length">
          <li v-for="edge in group.edges" :key="edge.movie.movie_id">
            <RouterLink :to="movieLocation(route, edge.movie.movie_id)">
              <PosterImage :title="edge.movie.title" :src="edge.movie.poster_url" :alternate="edge.movie.alternate_poster_url" size="w185" />
              <span><strong>{{ edge.movie.title }}</strong><small>MovieLens {{ edge.rating.toFixed(1) }} / 5 · 最大边权 {{ weight(edge).toFixed(6) }}</small></span>
            </RouterLink>
          </li>
        </ul>
        <p v-else class="archive-empty">样本中暂无这类交互。</p>
      </article>
    </div>
    <RequestState v-else :loading="summary.loading.value || modelsLoading" :error="summary.error.value || modelsError"
      :empty="model ? '当前档案没有可展示的训练交互。' : '暂无可用的在线 LightGNN 学生模型。'"
      @retry="modelsError ? loadModels() : summary.retry()" />
  </section>
</template>
