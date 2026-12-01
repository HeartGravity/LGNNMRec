<script setup lang="ts">
import { Network } from 'lucide-vue-next'
import { computed } from 'vue'
import PosterImage from '../components/PosterImage.vue'
import ChartSurface from './charts/ChartSurface.vue'
import { genreChart } from './charts/options'
import { modelLabel, number, numberWithUnit, percent } from './format'
import type { Comparison, RuntimeModel } from './types'

const props = defineProps<{ result: Comparison; models: RuntimeModel[] }>()
const knownModels = computed(() => new Map(props.models.map(model => [model.model_key, modelLabel(model)])))
const label = (key: string) => knownModels.value.get(key) || key
const shared = computed(() => new Set(props.result.overlaps.flatMap(overlap => overlap.shared_movie_ids)))
const hasGenres = computed(() => props.result.models.some(model => Object.keys(model.genre_counts).length > 0))
const genreOption = computed(() => genreChart(props.result.models, props.result.models.map(model => label(model.model_key))))
const portal = import.meta.env.BASE_URL
const graph = computed(() => `?user_idx=${props.result.user_idx}&model_key=${encodeURIComponent(props.result.models[0]?.model_key || '')}#explanation`)
</script>

<template>
  <section class="lab-analysis-section" aria-labelledby="ranking-title">
    <div class="lab-section-head">
      <div>
        <h2 id="ranking-title">Top-{{ result.top_k }} 推荐结果</h2>
        <p>MovieLens 用户 {{ result.user_id }} · 索引 {{ result.user_idx }} · {{ result.data_split.source_file }} 共 {{ result.relevant_count }} 条目标交互</p>
      </div>
      <a class="button-subtle" :href="graph"><Network :size="16" aria-hidden="true" /> 查看本次图与嵌入</a>
    </div>

    <div class="lab-results-grid lab-ab-results" :data-model-count="result.models.length" :style="{ '--lab-result-columns': result.models.length }">
      <article class="lab-card lab-ranking" v-for="model in result.models" :key="model.model_key">
        <div class="lab-card__header">
          <div><h3>{{ label(model.model_key) }}</h3><p class="lab-ab-time"><strong>{{ numberWithUnit(model.inference_ms, 'ms') }}</strong> 打分与排序</p></div>
          <span v-if="result.relevant_count" class="lab-badge">{{ model.items.filter(item => item.hit).length }} 命中</span>
          <span v-else class="lab-badge lab-badge--neutral">缺少标签</span>
        </div>
        <p class="lab-ab-prepare">{{ model.was_cached ? '已驻留' : '现场准备' }} · {{ numberWithUnit(model.preparation_ms, 'ms') }}</p>
        <div class="lab-ranking-kpis">
          <div v-for="metric in model.metrics" :key="metric.k">
            <span>Recall@{{ metric.k }} <strong>{{ percent(metric.recall) }}</strong></span>
            <span>NDCG@{{ metric.k }} <strong>{{ percent(metric.ndcg) }}</strong></span>
          </div>
        </div>
        <div v-if="model.items.length" class="lab-ranking-scroll" role="region" tabindex="0" :aria-label="`${label(model.model_key)} 推荐列表`">
          <ol class="lab-ranking-list">
            <li v-for="item in model.items" :key="item.movie.movie_id">
              <a :href="`${portal}movies/${item.movie.movie_id}`">
                <span class="lab-rank-number">{{ item.rank }}</span>
                <PosterImage :title="item.movie.title" :src="item.movie.poster_url" :alternate="item.movie.alternate_poster_url" size="w185" />
                <span class="lab-rank-movie"><strong :title="item.movie.title">{{ item.movie.title }}</strong>
                  <span class="lab-rank-labels"><small v-if="item.hit" class="lab-badge">命中</small><small v-if="shared.has(item.movie.movie_id)" class="lab-badge lab-badge--shared">重合</small></span>
                </span>
                <span class="lab-rank-score" title="原始内积分数">{{ number(item.score, 4) }}</span>
              </a>
            </li>
          </ol>
        </div>
        <p v-else class="lab-note">过滤训练交互后暂无推荐条目。</p>
      </article>
    </div>

    <article v-if="result.overlaps.length" class="lab-card lab-pairwise">
      <h3>两两重合度</h3><p>以当前展示的 Top-{{ result.top_k }} 列表计算 Jaccard。每个模型计算 Top-40，供两种精度截断使用。</p>
      <div class="lab-table-scroll" tabindex="0" role="region" aria-label="模型两两重合度">
        <table class="lab-table">
          <thead><tr><th scope="col">模型组合</th><th scope="col">重合 / 并集</th><th scope="col">Jaccard</th></tr></thead>
          <tbody><tr v-for="pair in result.overlaps" :key="pair.left_model_key + ':' + pair.right_model_key">
            <th scope="row">{{ label(pair.left_model_key) }} · {{ label(pair.right_model_key) }}</th>
            <td>{{ pair.intersection_count }} / {{ pair.union_count }}</td><td>{{ percent(pair.jaccard) }}</td>
          </tr></tbody>
        </table>
      </div>
    </article>
    <article v-if="hasGenres" class="lab-card lab-genre-card">
      <h3>推荐题材</h3><p>按出现次数展示前八个题材。多题材电影分别计入各题材。</p>
      <ChartSurface :option="genreOption" label="各模型推荐电影题材分布" :height="245" />
    </article>
  </section>
</template>
