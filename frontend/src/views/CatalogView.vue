<script setup lang="ts">
import { ElButton, ElInputNumber, ElOption, ElPagination, ElPopover, ElSelect, ElSwitch } from 'element-plus'
import { SlidersHorizontal } from 'lucide-vue-next'
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter, type LocationQueryRaw } from 'vue-router'
import { api } from '../api/client'
import type { Movie, Page } from '../api/types'
import { genreLabel } from '../catalog'
import MovieCard from '../components/MovieCard.vue'
import RequestState from '../components/RequestState.vue'
import { useRequest } from '../composables/useRequest'

const route = useRoute()
const router = useRouter()
const size = 24
const primaryGenres = ['Action', 'Comedy', 'Drama', 'Sci-Fi', 'Mystery', 'Romance', 'Animation']
const sorts = [
  { value: 'popular', label: '按热度排序' },
  { value: 'newest', label: '按年份排序' },
  { value: 'title', label: '按片名排序' },
  { value: 'movie_id', label: '按目录编号排序' },
]
const q = computed(() => typeof route.query.q === 'string' ? route.query.q.trim().slice(0, 120) : '')
const genre = computed(() => typeof route.query.genre === 'string' ? route.query.genre.slice(0, 40) : '')
const sort = computed(() => sorts.find((item) => item.value === route.query.sort)?.value || 'popular')
const page = computed(() => Math.max(1, Math.min(1_000_000, Number.parseInt(String(route.query.page), 10) || 1)))
const year = computed(() => {
  const value = Number(route.query.year)
  return Number.isInteger(value) && value >= 1870 && value <= 2100 ? value : undefined
})
const modelOnly = computed(() => route.query.model_only === 'true')
const filterOpen = ref(false)
const yearDraft = ref<number>()
const modelOnlyDraft = ref(false)
watch(filterOpen, (open) => {
  if (open) {
    yearDraft.value = year.value
    modelOnlyDraft.value = modelOnly.value
  }
})

const { data: result, loading, error, retry } = useRequest(
  () => [q.value, genre.value, sort.value, page.value, year.value, modelOnly.value],
  (signal) => api<Page<Movie>>('/movies', {
    signal, params: {
      q: q.value, genre: genre.value, sort: sort.value, page: page.value,
      page_size: size, year: year.value, model_only: modelOnly.value || undefined,
    },
  }),
)

function changeQuery(patch: LocationQueryRaw) {
  const query: LocationQueryRaw = { ...route.query, page: undefined, ...patch }
  router.push({ name: 'catalog', query })
}

function applyFilters(clear = false) {
  changeQuery({ year: clear ? undefined : yearDraft.value, model_only: !clear && modelOnlyDraft.value ? 'true' : undefined })
  filterOpen.value = false
}
</script>

<template>
  <section id="catalog" class="catalog-section" aria-labelledby="catalog-title">
    <div class="section-heading">
      <div>
        <h1 id="catalog-title">{{ q ? '搜索结果' : '浏览电影库' }}</h1>
        <p v-if="q" class="muted"><span class="search-term">“{{ q }}”</span><span v-if="result"> · {{ result.total.toLocaleString('zh-CN') }} 部电影</span></p>
        <p v-else-if="result" class="muted">{{ result.total.toLocaleString('zh-CN') }} 部电影</p>
      </div>
      <div class="catalog-sort">
        <ElSelect :model-value="sort" aria-label="排序方式" @change="changeQuery({ sort: $event === 'popular' ? undefined : $event })">
          <ElOption v-for="item in sorts" :key="item.value" :value="item.value" :label="item.label" />
        </ElSelect>
        <ElPopover v-model:visible="filterOpen" placement="bottom-end" :width="255" trigger="click">
          <template #reference>
            <ElButton :class="{ 'has-filter': year || modelOnly }"><SlidersHorizontal :size="15" /> 筛选</ElButton>
          </template>
          <div class="catalog-filter">
            <label>上映年份<ElInputNumber v-model="yearDraft" :controls="false" :min="1870" :max="2100" placeholder="不限" aria-label="上映年份" /></label>
            <label>仅模型目录<ElSwitch v-model="modelOnlyDraft" aria-label="仅模型目录" /></label>
            <div><ElButton text @click="applyFilters(true)">清除</ElButton><ElButton type="primary" @click="applyFilters()">应用</ElButton></div>
          </div>
        </ElPopover>
      </div>
    </div>

    <div class="filter-pills catalog-genres" aria-label="按题材筛选">
      <button type="button" class="filter-pill" :class="{ active: !genre }" :aria-pressed="!genre" @click="changeQuery({ genre: undefined })">全部</button>
      <button
        v-for="item in primaryGenres" :key="item" type="button" class="filter-pill" :class="{ active: genre === item }"
        :aria-pressed="genre === item" @click="changeQuery({ genre: item })"
      >{{ genreLabel(item) }}</button>
    </div>

    <template v-if="result?.items.length">
      <div class="movie-grid">
        <MovieCard v-for="(movie, index) in result.items" :key="movie.movie_id" :movie="movie" :eager="index < 6" />
      </div>
      <div v-if="result.total > size" class="pagination-wrap">
        <ElPagination
          layout="prev, pager, next" :pager-count="5" :page-size="size" :total="result.total" :current-page="page"
          @current-change="changeQuery({ page: $event === 1 ? undefined : $event })"
        />
      </div>
    </template>
    <RequestState v-else grid :loading="loading" :error="error" empty="没有找到符合条件的电影。" @retry="retry">
      <ElButton v-if="!error && !loading && (q || genre || year || modelOnly || page > 1)" @click="router.push({ name: 'catalog' })">
        查看全部电影
      </ElButton>
    </RequestState>
  </section>
</template>
