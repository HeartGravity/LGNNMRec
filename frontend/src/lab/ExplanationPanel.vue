<script setup lang="ts">
import { computed, defineAsyncComponent, ref, watch } from 'vue'
import { api } from '../api/client'
import { formatDate, genreLabel } from '../catalog'
import PosterImage from '../components/PosterImage.vue'
import RequestState from '../components/RequestState.vue'
import { useRequest } from '../composables/useRequest'
import ChartSurface from './charts/ChartSurface.vue'
import { heatmap } from './charts/options'
import { integer, number, percent } from './format'
import type { Explanation } from './types'

const TrainingGraph = defineAsyncComponent(() => import('./charts/TrainingGraph.vue'))
const props = defineProps<{ explanation: Explanation; modelName: string }>()
const mode = ref<'all' | 'retained' | 'pruned'>('all')
const activeMovie = ref<number | null>(null)
const offset = ref(props.explanation.history_offset)
watch(() => props.explanation, value => { offset.value = value.history_offset; mode.value = 'all' })
const later = useRequest(() => [props.explanation, offset.value], signal => {
  const { user_idx, model_key, history_limit, history_offset } = props.explanation
  return offset.value === history_offset ? Promise.resolve(null) : api<Explanation>('/evaluation/explanation', {
    signal, params: { user_idx, model_key, history_limit, history_offset: offset.value, include_embeddings: false },
  })
})
const page = computed(() => offset.value === props.explanation.history_offset ? props.explanation : later.data.value)
const edges = computed(() => page.value?.edges ?? [])
const retainedCount = computed(() => edges.value.filter(edge => edge.retained).length)
const shown = computed(() => mode.value === 'all' ? edges.value : edges.value.filter(edge => edge.retained === (mode.value === 'retained')))
const selected = computed(() => shown.value.find((edge) => edge.movie.movie_id === activeMovie.value))
const heatOption = computed(() => heatmap(props.explanation))
const portal = import.meta.env.BASE_URL

watch(shown, (edges) => {
  if (!edges.some((edge) => edge.movie.movie_id === activeMovie.value)) activeMovie.value = edges[0]?.movie.movie_id ?? null
}, { immediate: true })
</script>

<template>
  <section class="lab-analysis-section" aria-labelledby="explanation-title">
    <div class="lab-section-head">
      <div><h2 id="explanation-title">{{ explanation.initial_embeddings.length ? '图与嵌入解释' : '图剪枝解释' }}</h2><p>{{ modelName }} · 用户索引 {{ explanation.user_idx }}</p></div>
    </div>
    <article class="lab-card lab-graph-card">
      <div class="lab-card__header">
        <div>
          <h3>训练交互子图</h3>
          <p v-if="edges.length">第 {{ integer.format(offset + 1) }}–{{ integer.format(offset + edges.length) }} 条，共 {{ integer.format(explanation.train_interaction_count) }} 条训练交互。点击电影节点查看权重。</p>
          <p v-else>共 {{ integer.format(explanation.train_interaction_count) }} 条训练交互。</p>
        </div>
        <div class="lab-pills" aria-label="图边筛选">
          <button type="button" :aria-pressed="mode === 'all'" @click="mode = 'all'">全部 {{ edges.length }}</button>
          <button type="button" :aria-pressed="mode === 'retained'" @click="mode = 'retained'">保留 {{ retainedCount }}</button>
          <button type="button" :aria-pressed="mode === 'pruned'" @click="mode = 'pruned'">剪除 {{ edges.length - retainedCount }}</button>
        </div>
      </div>
      <div v-if="explanation.train_interaction_count > explanation.history_limit" class="lab-pills lab-graph-pages" aria-label="训练子图分页">
        <button type="button" :disabled="offset === 0 || (!page && later.loading.value)"
          @click="offset = Math.max(0, offset - explanation.history_limit)">上一组训练边</button>
        <button type="button" :disabled="offset + explanation.history_limit >= explanation.train_interaction_count || (!page && later.loading.value)"
          @click="offset += explanation.history_limit">下一组训练边</button>
      </div>
      <RequestState v-if="!page" :loading="later.loading.value" :error="later.error.value" @retry="later.retry" />
      <div v-else class="lab-graph-layout" :class="{ 'lab-graph-layout--empty': !shown.length }">
        <div>
          <TrainingGraph v-if="shown.length" :edges="shown" :active="activeMovie" @select="activeMovie = $event" />
          <p v-else class="lab-chart-empty">当前筛选下没有训练边。</p>
          <div class="lab-graph-legend"><span><i></i> 实线保留</span><span><i></i> 虚线剪除</span></div>
        </div>
        <div v-if="shown.length" class="lab-edge-detail">
          <label for="graph-movie">查看训练电影
            <select id="graph-movie" v-model.number="activeMovie">
              <option v-for="edge in shown" :key="edge.movie.movie_id" :value="edge.movie.movie_id">{{ edge.movie.title }}</option>
            </select>
          </label>
          <template v-if="selected">
            <a class="lab-edge-movie" :href="`${portal}movies/${selected.movie.movie_id}`">
              <PosterImage :title="selected.movie.title" :src="selected.movie.poster_url" :alternate="selected.movie.alternate_poster_url" />
              <span><strong>{{ selected.movie.title }}</strong><small>{{ selected.movie.genres.map(genreLabel).join(' · ') }}</small></span>
            </a>
            <dl class="lab-edge-facts">
              <dt>状态</dt><dd><span class="lab-badge" :class="{ 'lab-badge--neutral': !selected.retained }">{{ selected.retained ? '保留' : '剪除' }}</span></dd>
              <dt>MovieLens 评分</dt><dd>{{ number(selected.rating, 1) }} / 5</dd>
              <dt>评分时间</dt><dd>{{ formatDate(selected.rated_at) }}</dd>
              <dt>电影传向用户</dt><dd>{{ number(selected.movie_to_user_weight, 6) }}</dd>
              <dt>用户传向电影</dt><dd>{{ number(selected.user_to_movie_weight, 6) }}</dd>
            </dl>
          </template>
        </div>
      </div>
    </article>
    <article v-if="explanation.initial_embeddings.length" class="lab-card lab-embedding-card">
      <h3>初始嵌入热力图</h3>
      <p>FP16 导出值 · 每列对应一个维度 · 各行分别显示用户和推荐电影的初始嵌入。</p>
      <div class="lab-heat-scroll" role="region" tabindex="0" aria-label="可横向滚动的嵌入热力图">
        <ChartSurface :option="heatOption" label="用户和推荐电影的 FP16 初始嵌入热力图" :height="285" />
      </div>
      <div class="lab-embedding-details" aria-label="各向量非零维度">
        <span v-for="row in explanation.initial_embeddings" :key="`${row.kind}-${row.index}`">
          {{ row.kind === 'user' ? '用户' : row.title }}
          <strong>{{ row.nonzero }} / {{ explanation.embedding_dim }}</strong>
          <small>非零 {{ percent(row.nonzero / explanation.embedding_dim, 1) }}</small>
        </span>
      </div>
    </article>
  </section>
</template>
