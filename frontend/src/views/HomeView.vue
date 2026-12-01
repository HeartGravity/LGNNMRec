<script setup lang="ts">
import { ChevronLeft, ChevronRight, Star, Ticket } from 'lucide-vue-next'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { api } from '../api/client'
import { session } from '../api/session'
import type { Movie } from '../api/types'
import MovieSearch from '../components/MovieSearch.vue'
import PosterImage from '../components/PosterImage.vue'
import RequestState from '../components/RequestState.vue'
import { useRequest } from '../composables/useRequest'
import './home.css'

const { data: movies, loading, error, retry } = useRequest(
  () => 'trending', signal => api<Movie[]>('/movies/trending', { signal }),
)
const trending = computed(() => (movies.value || []).slice(0, 10)
  .sort((a, b) => b.ml_rating_count - a.ml_rating_count || a.movie_id - b.movie_id))
const rail = ref<HTMLOListElement>()
const atStart = ref(true)
const atEnd = ref(false)
let observer: ResizeObserver | undefined

function measureRail() {
  if (!rail.value) return
  const { scrollLeft, clientWidth, scrollWidth } = rail.value
  atStart.value = scrollLeft < 2
  atEnd.value = scrollLeft + clientWidth >= scrollWidth - 2
}
watch(rail, element => {
  observer?.disconnect()
  if (!element) return
  observer = new ResizeObserver(measureRail)
  observer.observe(element)
  measureRail()
}, { flush: 'post' })
onBeforeUnmount(() => observer?.disconnect())

function moveRail(direction: number) {
  const el = rail.value
  if (!el) return
  el.scrollBy({
    left: direction * el.clientWidth,
    behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth',
  })
}
</script>

<template>
  <section class="marquee" aria-labelledby="marquee-title">
    <div v-if="movies?.length" class="poster-wall" aria-hidden="true">
      <PosterImage v-for="movie in movies" :key="movie.movie_id" :title="movie.title"
        :src="movie.poster_url" :alternate="movie.alternate_poster_url" eager />
    </div>
    <div class="marquee__shade" aria-hidden="true"></div>
    <div class="marquee__content">
      <p class="marquee__name" lang="en">Light GNN Movie Recommendation</p>
      <h1 id="marquee-title">下一部，<span>看什么？</span></h1>
      <MovieSearch prominent />
      <RouterLink v-if="session.me" class="marquee__account" :to="{ name: 'recommendations' }">
        <Ticket :size="17" aria-hidden="true" /> 查看为你推荐的电影
      </RouterLink>
      <RouterLink v-else-if="!session.restoring" class="marquee__account" :to="{ name: 'account', query: { next: '/' } }">
        <Ticket :size="17" aria-hidden="true" /> 登录，获取个性化推荐
      </RouterLink>
    </div>
  </section>

  <section class="app-frame trending" aria-labelledby="trending-title">
    <header class="trending__head">
      <div>
        <h2 id="trending-title"><em lang="en">Trending</em><span>热门电影</span></h2>
        <p>从 MovieLens 评分人数前 100 的电影中随机精选，按本组评分人数排序。</p>
      </div>
      <div v-if="trending.length && !(atStart && atEnd)" class="rail-controls">
        <button type="button" :disabled="atStart" aria-label="上一屏热门电影" aria-controls="trending-list" @click="moveRail(-1)">
          <ChevronLeft :size="19" />
        </button>
        <button type="button" :disabled="atEnd" aria-label="下一屏热门电影" aria-controls="trending-list" @click="moveRail(1)">
          <ChevronRight :size="19" />
        </button>
      </div>
    </header>
    <ol v-if="trending.length" id="trending-list" ref="rail" class="trending-rail" @scroll.passive="measureRail">
      <li v-for="(movie, index) in trending" :key="movie.movie_id">
        <RouterLink class="trend-film" :to="{ name: 'movie', params: { movieId: movie.movie_id } }"
          :aria-label="`第 ${index + 1} 部，${movie.title}，${movie.ml_rating_count.toLocaleString('zh-CN')} 人评分`">
          <div class="trend-film__art">
            <PosterImage :title="movie.title" :src="movie.poster_url" :alternate="movie.alternate_poster_url" />
            <span class="trend-film__rank" aria-hidden="true">{{ index + 1 }}</span>
            <span v-if="movie.ml_avg_rating !== null" class="trend-film__score" title="MovieLens 平均分（满分 5 分）">
              <Star :size="12" fill="currentColor" /> {{ movie.ml_avg_rating.toFixed(1) }}
            </span>
          </div>
          <strong :title="movie.title">{{ movie.title }}</strong>
          <small>{{ movie.release_year ? movie.release_year + ' · ' : '' }}{{ movie.ml_rating_count.toLocaleString('zh-CN') }} 人评分</small>
        </RouterLink>
      </li>
    </ol>
    <RequestState v-else :loading="loading" :error="error" empty="暂无有海报的热门电影。" @retry="retry" />
  </section>
</template>
