<script setup lang="ts">
import { computed, ref } from 'vue'
import { api } from '../api/client'
import type { Movie, Page, TrendingMovie } from '../api/types'
import FilmRail from '../components/FilmRail.vue'
import HomeSpotlight from '../components/HomeSpotlight.vue'
import TrendingCarousel from '../components/TrendingCarousel.vue'
import { useRequest } from '../composables/useRequest'
import './home.css'

const { data: trending, loading: trendingLoading, error: trendingError, retry: retryTrending } = useRequest(
  () => 'trending', signal => api<TrendingMovie[]>('/movies/trending', { signal, params: { limit: 20 } }),
)
const posterCatalog = useRequest(() => 'home-posters', signal => api<Page<Movie>>('/movies', {
  signal, params: { sort: 'rating', has_poster: true, page_size: 80 },
}))
const topFilms = computed(() => (trending.value ?? []).slice(0, 10))
const wallFilms = computed(() => {
  if (trendingLoading.value || posterCatalog.loading.value) return []
  const mostRated = trending.value ?? []
  const rankedIds = new Set(mostRated.map(movie => movie.movie_id))
  const extra = (posterCatalog.data.value?.items ?? []).filter(movie => !rankedIds.has(movie.movie_id))
    .sort((left, right) => right.ml_rating_count - left.ml_rating_count || left.movie_id - right.movie_id)
  return [...mostRated, ...extra]
})

const gems = useRequest(() => 'gems', signal => api<Page<Movie>>('/movies', {
  signal, params: { sort: 'hidden_gems', page_size: 12, has_poster: true },
}))
const shortFilms = useRequest(() => 'short', signal => api<Page<Movie>>('/movies', {
  signal, params: { sort: 'rating', page_size: 12, max_runtime: 100, has_poster: true },
}))
const decades = [{ year: 1980, name: '80s' }, { year: 1990, name: '90s' }, { year: 2000, name: '2000s' }, { year: 2010, name: '2010s' }]
const decade = ref(1990)
const classics = useRequest(() => decade.value, signal => api<Page<Movie>>('/movies', {
  signal, params: { sort: 'rating', page_size: 12, year_min: decade.value, year_max: decade.value + 9, has_poster: true },
}))
</script>

<template>
  <HomeSpotlight :films="wallFilms" />
  <TrendingCarousel :movies="topFilms" :loading="trendingLoading" :error="trendingError" @retry="retryTrending" />

  <div class="app-frame home-discovery">
    <FilmRail id="hidden-gems" title="口碑遗珠" description="MovieLens 均分至少 3.85，评分人数 100–3,000" :movies="gems.data.value?.items || []"
      :loading="gems.loading.value" :error="gems.error.value" @retry="gems.retry" />
    <FilmRail id="decade-classics" title="经典年代漫游" :movies="classics.data.value?.items || []"
      :loading="classics.loading.value" :error="classics.error.value" @retry="classics.retry">
      <div class="decade-switch" role="group" aria-label="电影发行年代">
        <button v-for="item in decades" :key="item.year" type="button" :aria-pressed="item.year === decade" @click="decade = item.year">{{ item.name }}</button>
      </div>
    </FilmRail>
    <FilmRail id="short-films" title="今晚轻观影" description="100 分钟以内的高分电影" :movies="shortFilms.data.value?.items || []"
      :loading="shortFilms.loading.value" :error="shortFilms.error.value" @retry="shortFilms.retry" />
  </div>
</template>
