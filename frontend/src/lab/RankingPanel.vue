<script setup lang="ts">
import { computed } from 'vue'
import PosterImage from '../components/PosterImage.vue'
import ChartSurface from './charts/ChartSurface.vue'
import { genreChart } from './charts/options'
import { modelLabel, number, numberWithUnit, percent } from './format'
import type { Comparison, RuntimeModel } from './types'

const props = defineProps<{ result: Comparison; models: RuntimeModel[] }>()
const knownModels = computed(() => new Map(props.models.map((model) => [model.model_key, modelLabel(model)])))
const label = (key: string) => knownModels.value.get(key) || key
const shared = computed(() => new Set(props.result.overlaps.flatMap((overlap) => overlap.shared_movie_ids)))
const overlap = computed(() => props.result.overlaps[0])
const hasGenres = computed(() => props.result.models.some((model) => Object.keys(model.genre_counts).length > 0))
const genreOption = computed(() => genreChart(props.result.models, props.result.models.map((model) => label(model.model_key))))
const portal = import.meta.env.BASE_URL
</script>

<template>
  <section class="lab-analysis-section" aria-labelledby="ranking-title">
    <div class="lab-section-head">
      <div>
        <h2 id="ranking-title">Top-{{ result.top_k }} 推荐结果</h2>
        <p>MovieLens 用户 {{ result.user_id }} · 模型索引 {{ result.user_idx }} · {{ result.data_split.source_file }} 有 {{ result.relevant_count }} 条目标交互</p>
      </div>
      <div v-if="overlap" class="lab-overlap">
        <span>Jaccard</span><strong>{{ percent(overlap.jaccard) }}</strong><small>重合 {{ overlap.intersection_count }} / 并集 {{ overlap.union_count }}</small>
      </div>
    </div>
    <div class="lab-results-grid" :class="{ 'lab-results-grid--single': result.models.length < 2 }">
      <article class="lab-card lab-ranking" v-for="model in result.models" :key="model.model_key">
        <div class="lab-card__header">
          <div><h3>{{ label(model.model_key) }}</h3><p>打分与排序 {{ numberWithUnit(model.inference_ms, 'ms') }}</p></div>
          <span v-if="result.relevant_count > 0" class="lab-badge">{{ model.items.filter((item) => item.hit).length }} 个命中</span>
          <span v-else class="lab-badge lab-badge--neutral">无命中标签</span>
        </div>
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
                <PosterImage :title="item.movie.title" :src="item.movie.poster_url" :alternate="item.movie.alternate_poster_url" />
                <span class="lab-rank-movie"><strong :title="item.movie.title">{{ item.movie.title }}</strong><small v-if="item.movie.release_year">{{ item.movie.release_year }}</small></span>
                <span class="lab-rank-labels">
                  <small v-if="item.hit" class="lab-badge">命中</small><small v-if="shared.has(item.movie.movie_id)" class="lab-badge lab-badge--shared">重合</small>
                </span>
                <span class="lab-rank-score" title="原始内积分数">{{ number(item.score, 4) }}</span>
              </a>
            </li>
          </ol>
        </div>
        <p v-else class="lab-note">过滤训练已交互电影后，当前模型暂无推荐条目。</p>
      </article>
    </div>
    <article v-if="hasGenres" class="lab-card lab-genre-card">
      <h3>推荐题材</h3><p>按推荐出现次数展示前八个题材。多题材电影分别计入各题材。</p>
      <ChartSurface :option="genreOption" label="各模型推荐电影题材分布" :height="245" />
    </article>
  </section>
</template>
